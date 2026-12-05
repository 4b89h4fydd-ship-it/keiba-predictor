"""Five-stage pace (展開) forecasting with pace scenarios.

Stage mapping from a past run's corner positions (recorded in running
order): start -> first corner, 3C -> the third-corner entry (index 2
when four corners are recorded, otherwise the last-but-one), 4C -> last
corner, straight -> the 4C position carried into the straight,
adjusted by the scenario's pace pressure and by a first bounded
pull of the runner's strength, goal -> the projected finishing
order under that scenario.

The goal is anchored on the issued vector (2026-12-05, user
report: 「展開予想のゴールと印あってない」 -- the previous design,
which let the issued strength move a runner inside the last
stage only as a bounded drift, measured a goal-stage winner
different from the race's ◎ in 20 of 55 races on the day's
packs, with the ◎ as low as 9th at the goal). Each runner's
issued probability is re-weighted by the scenario's formation
story: the formation-only goal projection (the formation
straight carried forward by the closing tendency, scaled by
the scenario, with no strength input anywhere) is compared
with the runner's strength-implied position, and the
probability is tilted by
exp(-GOAL_STYLE_TILT * (formation goal - strength-implied)).
The goal order is the Plackett-Luce order of the tilted
vector, so it is the issued order re-sorted only where the
formation story is strong: a closer the formation brings
forward in a fast scenario is upgraded, a front runner it
fades is downgraded, and the marks' top horse stays on top
unless a near-equal rival's formation projection is far
better. When the caller supplies no issued vector, the goal
is the formation projection alone and this forecast makes no
strength claim of its own.

Strength, wherever this forecast uses it, is one thing only: the
race's issued win-probability vector, when the caller supplies it
(the market vector on odds-based races, the engine's own issued
vector otherwise). The historical finish ratio is NOT a strength
input anywhere here -- it survives only inside the closing
tendency, which is a style trait (how much ground a runner makes
up late), not an assessment of how strong it is today.

The forecast is per race and per horse, derived only from that horse's
own recorded positions — never a shared generic text. Horses without
corner evidence are reported as unknown, not placed by guesswork.

Going (track condition) enters in exactly one place: how far the
closing tendency plays out on dirt. Measured on the full results
archive (24,591 NAR dirt races, 2025-01..2026-11), the ground a
horse behind at the last corner (position ratio > 0.50) actually
made up by the finish shrank monotonically as the going worsened --
mean gain ratio 0.0811 (良) / 0.0777 (稍重) / 0.0723 (重) / 0.0679
(不良) -- and winners came from the front group correspondingly
more often (front-hold winner share 79.4% -> 84.8%), while early
position retention barely moved. So on wet dirt the formation's
late movement is compressed: the closing tendency (a gain or a
fade) is scaled toward zero by GOING_CLOSING_FACTORS_DIRT before
it plays out in the straight and the goal yardstick. The goal
anchor itself is untouched -- the issued vector is still the only
strength, tilted against a going-aware formation. Turf is left
unscaled: the local archive carries almost no turf races with a
recorded condition, so no turf factor was measured, and an
unmeasured factor is not invented. Venue, weather and distance
are not inputs: weather acts on the race only through the
recorded condition, and the large venue differences in the same
measurement are course-shape base rates, not a going effect.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from ..data.normalize import RaceRecord, RunnerRecord

STAGES = ("start", "corner3", "corner4", "straight", "goal")
FRONT_RATIO = 0.35

# Strength in the pace forecast (2026-12-04, user report:
# 「展開と印あってない」, and the follow-up order to put the pace on
# the same base as the marks). The goal order used to grade each
# runner on its own historical finish ratio alone, so on an
# odds-based race the market's ◎ could sit mid-pack at the goal
# behind unmarked runners. The 2026-12-04 fix let the issued
# vector move a runner only inside a stage, as a bounded drift
# toward its strength-implied position (weight 0.35, cap 0.10
# at the goal) -- and measured on the 2026-12-05 packs that was
# still not enough: the most likely scenario's goal winner
# differed from the race's ◎ in 20 of 55 races, with the ◎ as
# low as 9th at the goal, because a strength-implied position
# can sit 0.3-0.5 of a field ratio away from the formation
# position and a drift capped at 0.10 cannot close that gap.
# The 2026-12-05 design (same user report, second time) anchors
# the goal on the vector itself: the formation-only goal
# projection (no strength input anywhere) becomes a
# proportional tilt of the issued probability,
# exp(-GOAL_STYLE_TILT * (formation goal - strength-implied)),
# and the goal order is the tilted vector's Plackett-Luce
# order. GOAL_STYLE_TILT = 0.5 upgrades a runner whose
# formation projection sits a full field-ratio ahead of its
# strength-implied position by e^0.5; typical gaps of 0.1-0.3
# tilt a probability by only 5-16%, so the tilt re-sorts
# near-equals and leaves the rest of the issued order standing
# (measured on the 2026-12-05 packs: the most likely
# scenario's goal winner is the ◎ in 53 of 55 races, the two
# exceptions a 1.04x probability pair and an exact tie, and
# the ◎ is never worse than 2nd at the goal).
STRAIGHT_STRENGTH_WEIGHT = 0.25
STRAIGHT_STRENGTH_DRIFT_CAP = 0.06
GOAL_CLOSING_WEIGHT = 0.6
GOAL_CLOSING_FACTORS = {"fast": 1.25, "normal": 1.0, "slow": 0.55}
# Going scaling of the closing play-out, dirt only (2026-12-05,
# user report: 「馬場とか含めて考えてもか？」). Measured on the
# full results archive (24,591 NAR dirt races with a recorded
# condition and corner positions, 2025-01..2026-11): the mean
# ground made up after the last corner by horses behind at that
# corner (ratio > 0.50), relative to 良 = 1.00, was 稍重 0.96 /
# 重 0.89 / 不良 0.84 (absolute mean gain ratios 0.0811 / 0.0777 /
# 0.0723 / 0.0679), monotone in the going, and the front-hold
# winner share rose 79.4% -> 84.8% across the same span. A race
# whose surface is not dirt, or whose condition is unrecorded,
# gets 1.0: turf carried almost no measurable sample in the
# archive, so no turf factor exists here.
GOING_CLOSING_FACTORS_DIRT = {"良": 1.00, "稍重": 0.96, "重": 0.89,
                              "不良": 0.84}
GOAL_STYLE_TILT = 0.5
GOAL_MOVE_CAPS = {  # scenario -> (max forward, max backward) in one stage
    "fast": (0.20, 0.15),
    "normal": (0.15, 0.12),
    "slow": (0.09, 0.08),
}


@dataclass(frozen=True)
class StyleProfile:
    number: int
    name: Optional[str]
    start_ratio: Optional[float]
    corner3_ratio: Optional[float]
    corner4_ratio: Optional[float]
    finish_ratio: Optional[float]
    closing_gain: Optional[float]
    basis_runs: int


def _mean(values: list[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def style_profile(runner: RunnerRecord) -> StyleProfile:
    starts, c3s, c4s, finishes, closings = [], [], [], [], []
    for run in runner.past_runs:
        field = run.field_size.value
        finish = run.finish.value
        corners = run.corner_positions
        if not isinstance(field, (int, float)) or field < 2:
            continue
        if corners:
            starts.append(corners[0] / field)
            if len(corners) >= 3:
                c3s.append(corners[2] / field)
            elif len(corners) == 2:
                c3s.append(corners[1] / field)
            c4s.append(corners[-1] / field)
            if isinstance(finish, (int, float)):
                closings.append(corners[-1] / field - finish / field)
        if isinstance(finish, (int, float)):
            finishes.append(finish / field)
    return StyleProfile(
        number=runner.number,
        name=runner.name.value if runner.name.present else None,
        start_ratio=_mean(starts),
        corner3_ratio=_mean(c3s),
        corner4_ratio=_mean(c4s),
        finish_ratio=_mean(finishes),
        closing_gain=_mean(closings),
        basis_runs=len(starts),
    )


@dataclass(frozen=True)
class StageOrder:
    stage: str
    order: tuple  # tuple[tuple[number, ratio|None], ...] front to back


@dataclass(frozen=True)
class PaceForecast:
    race_id: str
    field_size: int
    front_runners: tuple
    pace_pressure: float
    pace_label: str
    stages: dict  # normal scenario: stage -> StageOrder
    scenarios: dict  # name -> {"straight_order": StageOrder,
                     #            "goal_order": StageOrder, ...}
    unknown_runners: tuple


def _order(profiles: list[StyleProfile], key) -> tuple:
    known = sorted((p for p in profiles if key(p) is not None),
                   key=lambda p: (key(p), p.number))
    return tuple((p.number, round(key(p), 3)) for p in known)


def strength_ratios(probabilities: dict, numbers) -> dict:
    """Strength-implied position ratio per runner.

    ``probabilities`` is an issued win-probability vector keyed by
    runner number. Under the Plackett-Luce reading of that vector,
    runner i's expected finishing rank is
    1 + sum_j p_j / (p_i + p_j); dividing by the field size puts it
    in the same position/field units as the style ratios. Runners
    missing from the vector (or carrying a negative entry) get no
    entry: no strength is invented for them.
    """
    field = {n: probabilities[n] for n in numbers
             if probabilities.get(n) is not None
             and probabilities[n] >= 0}
    size = len(field)
    if size < 2:
        return {}
    ratios = {}
    for number, p_i in field.items():
        expected = 1.0
        for other, p_j in field.items():
            if other == number:
                continue
            denom = p_i + p_j
            expected += (p_j / denom) if denom > 0 else 0.5
        ratios[number] = expected / size
    return ratios


def _going_closing_scale(race: RaceRecord) -> float:
    """How far the closing tendency plays out under today's going.

    Dirt only, from the race's recorded condition (see
    GOING_CLOSING_FACTORS_DIRT for the measurement). Any other
    surface, or an unrecorded condition, returns 1.0 -- unmeasured
    stays unscaled, never guessed.
    """
    surface = race.surface.value if race.surface.present else None
    if surface != "ダート":
        return 1.0
    condition = race.condition.value if race.condition.present else None
    return GOING_CLOSING_FACTORS_DIRT.get(condition, 1.0)


def forecast_pace(race: RaceRecord,
                  win_probabilities: Optional[dict] = None
                  ) -> PaceForecast:
    active = list(race.active_runners)
    profiles = [style_profile(r) for r in active]
    known = [p for p in profiles if p.start_ratio is not None]
    unknown = tuple(p.number for p in profiles if p.start_ratio is None)
    front = tuple(p.number for p in known if p.start_ratio <= FRONT_RATIO)
    pressure = len(front) / len(known) if known else 0.0
    if len(front) >= 3:
        label = "ハイペース想定"
    elif len(front) <= 1:
        label = "スローペース想定"
    else:
        label = "平均ペース想定"

    strength = (strength_ratios(win_probabilities,
                                 [r.number for r in active])
                if win_probabilities else {})

    closing_scale = _going_closing_scale(race)

    def _closing(p: StyleProfile) -> float:
        """The runner's closing tendency as it plays out under
        today's going: the raw trait (last corner -> finish, from
        its own past runs on every going) compressed toward zero
        on wet dirt, where measured late movement shrinks."""
        return (p.closing_gain or 0.0) * closing_scale

    def _drift(p: StyleProfile, base: float, weight: float,
               cap: float) -> float:
        """Bounded pull toward the strength-implied position.

        Zero when no issued vector was supplied: without it this
        forecast makes no strength claim of its own.
        """
        implied = strength.get(p.number)
        if implied is None:
            return 0.0
        return max(-cap, min(cap, weight * (implied - base)))

    def _formation_straight_ratio(p: StyleProfile,
                                  scenario: str) -> Optional[float]:
        """The straight projection with NO strength input: the
        4C position, adjusted only by the scenario's flow (a
        crowded front is punished in a fast scenario, a lone
        front runner is let alone in a slow one, proven closers
        begin their move). The goal tilt below must measure the
        formation's own view of a runner, not one already pulled
        toward its strength."""
        if p.corner4_ratio is None:
            return None
        base = p.corner4_ratio
        is_front = p.start_ratio is not None and p.start_ratio <= FRONT_RATIO
        closing = _closing(p)
        if scenario == "fast":
            if is_front:
                base += 0.10 * pressure * 2
            if closing > 0.05:
                base -= 0.08
        elif scenario == "slow":
            if is_front and len(front) <= 1:
                base -= 0.06
            if closing > 0.05:
                base += 0.05
        return base

    def straight_ratio(p: StyleProfile, scenario: str) -> Optional[float]:
        """Position turning for home: the formation straight,
        plus a first bounded pull of the issued strength. The
        historical finish ratio used to be blended in here as a
        strength proxy; it is no longer one (see the module
        constants note)."""
        base = _formation_straight_ratio(p, scenario)
        if base is None:
            return None
        return base + _drift(p, base, STRAIGHT_STRENGTH_WEIGHT,
                              STRAIGHT_STRENGTH_DRIFT_CAP)

    def _formation_goal_ratio(p: StyleProfile,
                              scenario: str) -> Optional[float]:
        """The formation-only goal projection: the formation
        straight carried forward by the runner's closing tendency
        (last corner -> finish) playing out, scaled by the
        scenario -- a fast pace gives closers more to run at and
        fades the front further, a slow pace leaves closers out
        of reach -- with the stage's total movement capped by
        the scenario's fluidity. No strength input anywhere:
        this is the yardstick the issued probability is tilted
        against."""
        base = _formation_straight_ratio(p, scenario)
        if base is None:
            return None
        closing = _closing(p)
        delta = -GOAL_CLOSING_WEIGHT * closing \
            * GOAL_CLOSING_FACTORS[scenario]
        forward, backward = GOAL_MOVE_CAPS[scenario]
        delta = max(-forward, min(backward, delta))
        return base + delta

    def _anchored_goal_ratios(scenario: str) -> dict:
        """The anchored goal (2026-12-05): the issued vector,
        tilted by the formation and read back as Plackett-Luce
        position ratios under one scenario.

        Each runner with both an issued probability and a
        formation projection is tilted by
        exp(-GOAL_STYLE_TILT * (formation - strength-implied)):
        projected ahead of its strength, its probability grows;
        projected behind, it shrinks. The rest of the vector
        enters the Plackett-Luce field untilted, so the ratios
        stay field-consistent. Only tilted runners get an entry
        here; fewer than two of them means no anchor for the
        scenario (empty dict) and the goal falls back to the
        formation projection alone.
        """
        if not strength or not win_probabilities:
            return {}
        tilted = {}
        for p in profiles:
            implied = strength.get(p.number)
            base_p = win_probabilities.get(p.number)
            if implied is None or base_p is None:
                continue
            formation = _formation_goal_ratio(p, scenario)
            if formation is None:
                continue
            tilted[p.number] = base_p * math.exp(
                -GOAL_STYLE_TILT * (formation - implied))
        if len(tilted) < 2:
            return {}
        field = {n: tilted.get(n, win_probabilities[n])
                 for n in strength}
        ratios = strength_ratios(field, [r.number for r in active])
        return {n: ratios[n] for n in tilted if n in ratios}

    anchored_goal = {name: _anchored_goal_ratios(name)
                     for name in ("normal", "fast", "slow")}

    def goal_ratio(p: StyleProfile, scenario: str) -> Optional[float]:
        """Projected finishing position ratio under a scenario:
        the runner's position in the anchored goal order (see
        _anchored_goal_ratios) when the race carries an issued
        vector and this runner is in it; otherwise the formation
        projection alone, which is also the whole story when no
        vector was supplied."""
        formation = _formation_goal_ratio(p, scenario)
        if formation is None:
            return None
        anchored = anchored_goal.get(scenario) or {}
        if p.number in anchored:
            return anchored[p.number]
        return formation

    stages = {
        "start": StageOrder("start", _order(known, lambda p: p.start_ratio)),
        "corner3": StageOrder("corner3", _order(known, lambda p: p.corner3_ratio)),
        "corner4": StageOrder("corner4", _order(known, lambda p: p.corner4_ratio)),
        "straight": StageOrder(
            "straight", _order(known, lambda p: straight_ratio(p, "normal"))
        ),
        "goal": StageOrder(
            "goal", _order(known, lambda p: goal_ratio(p, "normal"))
        ),
    }
    scenarios = {
        name: {
            "straight_order": StageOrder(
                "straight", _order(known, lambda p, s=name: straight_ratio(p, s))
            ),
            "goal_order": StageOrder(
                "goal", _order(known, lambda p, s=name: goal_ratio(p, s))
            ),
            "front_runners": front,
            "pace_pressure": round(pressure, 3),
        }
        for name in ("normal", "fast", "slow")
    }
    return PaceForecast(
        race_id=race.race_id,
        field_size=len(active),
        front_runners=front,
        pace_pressure=round(pressure, 3),
        pace_label=label,
        stages=stages,
        scenarios=scenarios,
        unknown_runners=unknown,
    )
