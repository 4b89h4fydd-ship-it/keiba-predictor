"""Adapter from rewrite engine records to the production UI payload shapes.

The existing frontend (arvexq/ui/static) consumes two payload families:

- ``GET /api/day?date=`` -> ``{ok, date, races: [...]}`` where each race
  row is camelCase (id, date, circuit, track, raceNumber, startTime,
  title, surface, distance, weather, condition, raceStatus,
  updatedAtEpoch).
- ``GET /api/race/<id>`` -> ``{ok, race_id, summary, analysis_ready,
  odds, detail}`` where ``detail`` carries the camelCase race fields,
  ``horses``, ``predictionMarks``, ``recommendedBets`` and
  ``unifiedForecast``.

Honesty rules enforced here:

- Flags are fixed truthful values: probabilities are NOT calibrated,
  output is research-only, and no human override exists.
- Expected value is never emitted: the tickets layer suppresses EV
  while calibration is unvalidated, so every EV field is null and the
  suppression reason is carried in text the UI surfaces.
- Probability *ranges* are null. The engine produces point estimates
  from a single model; a fabricated interval would claim scenario
  evidence we do not have. Point probabilities ride along in the
  ``winProbability`` / ``top3Probability`` fields instead.
- ``receiptSha256`` is the SHA-256 of the stored raw source snapshot
  this payload was derived from (verifiable against the rewrite
  Store). It is input provenance, NOT a sealed pre-off prediction
  receipt. ``modelHash`` is the SHA-256 of the canonical model
  parameter set actually used (ability weights, beta, pace constants).
  Both are genuinely computed; neither is a production fusion receipt.
  When provenance is unavailable both are null and the frontend's
  unified-forecast gate fails closed, exactly as it should.
"""
from __future__ import annotations

import hashlib
import json
from datetime import timezone
from typing import Optional

from ..analysis.ability import MODEL_VERSION as ABILITY_MODEL_VERSION
from ..analysis.ability import SEGMENT_WEIGHTS
from ..analysis.forecast import (
    FLOOR_FRACTION,
    PACE_CLOSER_BOOST,
    PACE_FRONT_CROWD_PENALTY,
    PACE_LONE_FRONT_BOOST,
    RaceForecast,
)
from ..analysis.pace import PaceForecast
from ..analysis.tickets import TicketPlan
from ..data.normalize import Obs, PastRun, RaceRecord, RunnerRecord
from ..safety.contracts import Segment

UNIFIED_VERSION = "arvexq-unified-live-v1"
ADAPTER_VERSION = "arvexq-rewrite-output-v1"
MODEL_VERSION = "arvexq-rewrite-v3-v9b"
# The serving beta was fitted on the 2026-10-21..2026-10-23 training
# slice only (time-ordered backtest). Races on/before that window must
# not be presented as pre-off forecasts of this model, so the same date
# is exported as trainedThrough and the UI gate enforces it.
BETA_FIT_THROUGH = "2026-10-23"

PROBABILITIES_CALIBRATED = False
RESEARCH_ONLY = True
HUMAN_OVERRIDES = False

KIND_LABELS = {
    "win": "単勝", "place": "複勝", "wide": "ワイド", "quinella": "馬連",
    "exacta": "馬単", "trio": "3連複", "trifecta": "3連単",
}
# Kinds the frontend ticket lane renders from unifiedForecast.ticketPlan.
UI_TICKET_KINDS = ("quinella", "exacta", "wide", "trio", "trifecta")
MAX_UI_TICKET_ITEMS = 5
# Engine stage key -> production paceStages key.
STAGE_KEYS = {
    "start": "start", "corner3": "turn3", "corner4": "turn4",
    "straight": "straight",
}
MARK_ORDER = ("◎", "○", "▲", "△", "☆", "注", "穴", "伏")


def _value(obs: Obs, default=None):
    return obs.value if obs.present else default


def _epoch(obs: Obs) -> int:
    if obs.present:
        try:
            return int(obs.value.timestamp())
        except (AttributeError, ValueError, OSError):
            return 0
    return 0


def model_hash(beta: float) -> str:
    """SHA-256 of the canonical parameter set used for a forecast."""
    params = {
        "adapter": ADAPTER_VERSION,
        "modelVersion": MODEL_VERSION,
        "abilityModelVersion": ABILITY_MODEL_VERSION,
        "segmentWeights": {
            segment.value: weights
            for segment, weights in sorted(
                SEGMENT_WEIGHTS.items(), key=lambda kv: kv[0].value
            )
        },
        "beta": beta,
        "floorFraction": FLOOR_FRACTION,
        "paceAdjustments": {
            "frontCrowdPenalty": PACE_FRONT_CROWD_PENALTY,
            "closerBoost": PACE_CLOSER_BOOST,
            "loneFrontBoost": PACE_LONE_FRONT_BOOST,
        },
    }
    blob = json.dumps(params, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


# ---------------------------------------------------------------- day


def _day_row(race: RaceRecord) -> dict:
    return {
        "id": race.race_id,
        "date": race.date,
        "circuit": _value(race.circuit, ""),
        "track": race.track,
        "raceNumber": _value(race.race_number),
        "startTime": _value(race.start_time, ""),
        "title": _value(race.title, ""),
        # Production day rows use "" for an unpublished surface and the
        # literal 不明 for unpublished weather/condition; mirror that.
        "surface": _value(race.surface, ""),
        "distance": _value(race.distance),
        "weather": _value(race.weather, "不明"),
        "condition": _value(race.condition, "不明"),
        "raceStatus": "",
        "updatedAtEpoch": _epoch(race.updated_at),
    }


def day_payload(date: str, races: list[RaceRecord]) -> dict:
    """Production /api/day shape (list rows only; details stay per-race)."""
    rows = [_day_row(race) for race in races if race.date == date]
    return {
        "ok": True,
        "date": date,
        "races": rows,
        "details": [],
        "complete": False,
        "raceCount": len(rows),
        "source": ADAPTER_VERSION,
    }


# -------------------------------------------------------------- horses


def _past_run(row: PastRun) -> dict:
    return {
        "date": row.date,
        "track": _value(row.track),
        "distance": _value(row.distance),
        "surface": _value(row.surface),
        "condition": _value(row.condition),
        "weather": _value(row.weather),
        "finish": _value(row.finish),
        "fieldSize": _value(row.field_size),
        "cornerPositions": list(row.corner_positions),
        "timeSeconds": _value(row.time_seconds),
        "timeBehindWinner": _value(row.time_behind_winner),
        "marginSeconds": _value(row.margin_seconds),
        "marginText": _value(row.margin_text),
        "jockey": _value(row.jockey),
        "carriedWeight": _value(row.carried_weight),
        "last3fSeconds": _value(row.last3f_seconds),
    }


def _horse(runner: RunnerRecord, segment: Segment) -> dict:
    runs = [_past_run(run) for run in runner.past_runs]
    return {
        "id": _value(runner.horse_id),
        "horseNumber": runner.number,
        "frameNumber": _value(runner.frame_number),
        "name": _value(runner.name, ""),
        "age": _value(runner.age),
        "sex": _value(runner.sex),
        "carriedWeight": _value(runner.carried_weight),
        "jockey": _value(runner.jockey),
        "trainer": _value(runner.trainer),
        "status": "出走取消" if runner.scratched else "",
        "scratched": runner.scratched,
        "winOdds": _value(runner.win_odds),
        "bodyWeight": _value(runner.body_weight),
        "bodyWeightChange": _value(runner.body_weight_change),
        # The UI merges recentRaces/allPastRuns and filters to runs
        # strictly before the race date; the normalizer already
        # enforced that, so both views carry the same evidence.
        "recentRaces": runs,
        "allPastRuns": runs,
        "debutNoHistory": segment is Segment.DEBUT and not runs,
    }


# ---------------------------------------------------------------- pace


def _lane(runner: Optional[RunnerRecord], field_size: int) -> int:
    """Lateral lane -2..2 from the gate (frame) position, inside to out."""
    frame = None
    if runner is not None and runner.frame_number.present:
        frame = runner.frame_number.value
    if not isinstance(frame, (int, float)) or frame < 1:
        return 0
    # Frames run 1..8 in JRA/NAR cards regardless of field size.
    lane = round((min(frame, 8) - 1) / 7 * 4) - 2
    return max(-2, min(2, lane))


def _pace_stages(race: RaceRecord, pace: PaceForecast) -> list[dict]:
    by_number = {r.number: r for r in race.runners}
    stages = []
    for engine_key in ("start", "corner3", "corner4", "straight"):
        order = pace.stages[engine_key].order
        pack = [
            {"no": number, "lane": _lane(by_number.get(number), pace.field_size)}
            for number, _ratio in order
        ]
        stages.append({"key": STAGE_KEYS[engine_key], "pack": pack})
    return stages


_SCENARIO_JP = {"fast": "ハイ", "normal": "ミドル", "slow": "スロー"}
_SCENARIO_CONSEQUENCE = {
    "fast": "ハイが一番濃く、そうなれば先行勢は競り合って苦しくなり、"
            "差し・追込に流れが向く",
    "normal": "ミドルが一番濃く、そうなれば隊列は落ち着いて"
              "極端な有利不利は出にくい",
    "slow": "スローが一番濃く、そうなれば前が残りやすく、"
            "先行馬が有利になる",
}


def _scenario_percentages(frequency: dict) -> dict:
    """Whole-percent display values that sum to exactly 100.

    Largest-remainder rounding over the measured fractions; the
    stored probabilities themselves keep their full precision.
    """
    raw = {name: float(frequency[name]) * 100.0
           for name in ("fast", "normal", "slow")}
    whole = {name: int(value) for name, value in raw.items()}
    short = 100 - sum(whole.values())
    by_remainder = sorted(raw, key=lambda n: (-(raw[n] - whole[n]), n))
    for name in by_remainder[:short]:
        whole[name] += 1
    return whole


def _scenario_scope_jp(race: RaceRecord, frequency: dict) -> str:
    scope = frequency.get("scope")
    track = race.track
    surface = _value(race.surface, "")
    distance = _value(race.distance)
    if scope == "track-surface-distance":
        return f"{track}{surface}{distance}m"
    if scope == "track-surface":
        return f"{track}{surface}"
    return f"{surface}全体"


def _scenario_text(race: RaceRecord, pace: PaceForecast,
                   frequency: dict,
                   honmei_number: Optional[int]) -> str:
    """Probability -> consequence sentences for the pace text.

    Every number is the measured historical frequency (with its
    sample size and scope named); the consequence follows the most
    frequent scenario, and the honmei remark only restates which
    side of that scenario the marked horse's own profile puts it
    on. Nothing is claimed beyond those two grounded facts.
    """
    pct = _scenario_percentages(frequency)
    top = max(("fast", "normal", "slow"),
              key=lambda n: (frequency[n], n))
    text = (
        f"同条件（{_scenario_scope_jp(race, frequency)}）の"
        f"過去{frequency.get('sample')}レースの実績では、ペースは"
        f"ハイ{pct['fast']}%・ミドル{pct['normal']}%・"
        f"スロー{pct['slow']}%。"
        f"{_SCENARIO_CONSEQUENCE[top]}。"
    )
    if honmei_number is not None:
        if honmei_number in pace.front_runners:
            side = {
                "fast": "競り合いに巻き込まれる側",
                "normal": "隊列の前の方で運ぶ側",
                "slow": "楽に前へ行ける側",
            }[top]
            text += f"◎{honmei_number}番は先行型で、その場合は{side}。"
        elif honmei_number not in pace.unknown_runners:
            side = {
                "fast": "流れが向く側",
                "normal": "中団から運ぶ側",
                "slow": "前が残って届きにくい側",
            }[top]
            text += f"◎{honmei_number}番は差し・追込型で、その場合は{side}。"
    return text


def _pace_block(race: RaceRecord, pace: PaceForecast,
                scenario_frequency: Optional[dict] = None,
                honmei_number: Optional[int] = None) -> dict:
    names = {r.number: _value(r.name, "") for r in race.runners}
    front = list(pace.front_runners)
    observed = pace.field_size - len(pace.unknown_runners)
    if front:
        listed = "、".join(f"{n}番{names.get(n, '')}" for n in front)
        text = f"{pace.pace_label}。過去走の初角位置から前に行く候補は{listed}。"
    elif pace.unknown_runners:
        # Some runners have no observed first-corner evidence, so a
        # front candidate could be hiding among them: the honest claim
        # is only that the candidates are unconfirmed.
        text = "過去走の初角位置の観測不足につき先行候補は未確認。"
    else:
        # Every active runner was observed and none profiled as a
        # front type. Claiming "観測不足" here would be false (this
        # exact text fired on the 2026-11-25 Nagoya 12R with coverage
        # 12/12 and unknown=[]), so state the observed fact instead.
        text = (f"{pace.pace_label}。過去走の初角位置で先行型と判定された"
                f"馬はなし（観測済み{observed}頭）。")
    if scenario_frequency:
        text += _scenario_text(race, pace, scenario_frequency,
                               honmei_number)
    # Per-scenario run-home (straight) orders from the pace engine:
    # the early stages are style-based and shared, but who fades and
    # who closes depends on the pace scenario, so the UI can switch
    # the final stage between the slow / normal / fast runnings of
    # the race instead of showing one fixed outcome. The normal
    # scenario's order is the same one published in paceStages, so
    # the two views cannot disagree.
    scenario_orders = {}
    for name in ("slow", "normal", "fast"):
        scenario = pace.scenarios.get(name) or {}
        stage_order = scenario.get("straight_order")
        scenario_orders[name] = [
            number for number, _ratio in stage_order.order
        ] if stage_order is not None else []
    return {
        "status": "past-corner-evidence-uncalibrated",
        "likelyForwardNumbers": front,
        "observedPositionCoverage": observed,
        "activeRunners": pace.field_size,
        "unknownNumbers": list(pace.unknown_runners),
        "pacePressure": pace.pace_pressure,
        "paceLabel": pace.pace_label,
        "testedScenarios": ["normal", "fast", "slow"],
        "scenarioProbabilities": (
            {name: scenario_frequency[name]
             for name in ("slow", "normal", "fast")}
            if scenario_frequency else None),
        "scenarioStraightOrders": scenario_orders,
        "scenarioFrequencyMeasured": bool(scenario_frequency),
        "scenarioFrequencySample": (
            scenario_frequency.get("sample") if scenario_frequency
            else None),
        "scenarioFrequencyScope": (
            scenario_frequency.get("scope") if scenario_frequency
            else None),
        "scenarioLabelVersion": (
            scenario_frequency.get("labelVersion") if scenario_frequency
            else None),
        "firstCornerMetersOfficial": None,
        "text": text,
    }


# --------------------------------------------------------------- marks


def _mark_reason(runner_forecast, calibrated: bool = False) -> str:
    parts = []
    if runner_forecast.p_win is not None:
        parts.append(
            f"勝率推定{runner_forecast.p_win * 100:.1f}%"
            f"・3着内推定{runner_forecast.p_top3 * 100:.1f}%"
            f"（{'校正済み' if calibrated else '未校正'}）"
        )
    for reason in runner_forecast.pace_reasons:
        parts.append(f"展開補正:{reason}")
    if runner_forecast.status == "unscored-floor-strength":
        parts.append("過去走の証拠不足のため下限確率で評価")
    return "／".join(parts)


def combined_gate_picks(plan: TicketPlan) -> list[int]:
    """Runners passing the combined EV gate, in place-EV
    lower-bound order (the place estimates' own order).

    Gate (user decision 2026-11-04): win EV >= 1.25 AND win
    probability >= 0.05 AND place EV lower bound >= 1.0. This list
    is the single source the bets-tab combined block and the 注
    attention overlay both read, so the two can never disagree.
    """
    win = {t.selection[0]: t for t in plan.win_ev_estimates}
    picks: list[int] = []
    for est in plan.place_ev_estimates:
        w = win.get(est.number)
        if w is None:
            continue
        if ((w.expected_return or 0) >= 1.25
                and (w.probability or 0) >= 0.05
                and est.expected_value_low >= 1.0):
            picks.append(est.number)
    return picks


def _marks(forecast: RaceForecast, calibrated: bool = False,
           attention: Optional[set] = None) -> tuple[list[dict], list[dict], Optional[int]]:
    """(predictionMarks, unifiedForecast.marks, honmei number).

    ``attention`` is the combined-gate qualifier set: those runners
    carry ``attention: true`` as an overlay (the 注 mark). The
    probability marks themselves are mechanically unchanged; a
    qualifier without a probability mark gets a predictionMarks
    entry with an empty mark so the overlay still has a carrier.
    """
    attention = attention or set()
    marked = [r for r in forecast.runners if r.mark]
    marked.sort(key=lambda r: MARK_ORDER.index(r.mark))
    prediction_marks = [
        {
            "horseNumber": r.number,
            "mark": r.mark,
            "winProbability": r.p_win,
            **({"attention": True} if r.number in attention else {}),
        }
        for r in marked
    ]
    marked_numbers = {r.number for r in marked}
    for r in forecast.runners:
        if r.number in attention and r.number not in marked_numbers:
            prediction_marks.append({
                "horseNumber": r.number,
                "mark": "",
                "winProbability": r.p_win,
                "attention": True,
            })
    unified_marks = [
        {
            "horseNumber": r.number,
            "markSymbol": r.mark,
            # Point estimates only: no scenario range is fabricated.
            "winProbabilityRange": None,
            "top3ProbabilityRange": None,
            "winProbability": r.p_win,
            "top3Probability": r.p_top3,
            "reason": _mark_reason(r, calibrated),
            **({"attention": True} if r.number in attention else {}),
        }
        for r in marked
    ]
    honmei = next((r.number for r in marked if r.mark == "◎"), None)
    return prediction_marks, unified_marks, honmei


def _diagnosis_reason(runner_forecast, calibrated: bool = False) -> str:
    text = _mark_reason(runner_forecast, calibrated)
    if runner_forecast.ability_score is None:
        note = "過去走の証拠不足のため能力スコアなし"
        return f"{text}／{note}" if text else note
    return text


# Diagnosis grade bands on the FINAL win probability (user decision
# 2026-11-04). The grade on the 全頭診断 card must agree with the
# probability printed on the same card; it was previously banded on
# the raw ability score, which let a runner whose final win
# probability was 9.2% carry an S because its ability score was
# high. Bands: S >= 20% / A >= 12% / B >= 7% / C >= 3.5% / D below
# that. Lane-agnostic: whichever lane produced the forecast, the
# probability it finally carries is the basis.
DIAGNOSIS_GRADE_BANDS = ((0.20, "S"), (0.12, "A"), (0.07, "B"),
                         (0.035, "C"))


def _diagnosis_grade(p_win: Optional[float]) -> Optional[str]:
    """Grade for one runner from its final win probability.

    A runner without a probability (the forecast could not price
    the field) keeps no grade — None, never an invented letter.
    """
    if p_win is None:
        return None
    for threshold, grade in DIAGNOSIS_GRADE_BANDS:
        if p_win >= threshold:
            return grade
    return "D"


def _diagnosis(forecast: RaceForecast, calibrated: bool = False) -> list[dict]:
    """All-runner diagnosis block for the 全頭診断 panel.

    Marks carry probabilities for the marked runners only; the
    diagnosis panel renders EVERY runner, so it needs the engine's
    per-runner ability score and probabilities for the whole field.
    Values are the engine's own: the ability layer's raw score in
    [0, 1] (never the win probability), the Plackett-Luce point
    probabilities, and the same reason text the marks carry. A runner
    the engine could not score keeps nulls, not invented values.

    The grade is banded on the FINAL win probability (see
    _diagnosis_grade), never on the ability score, so the grade on
    a diagnosis card cannot contradict the probability printed
    beside it; the ability score itself is still carried unchanged
    as the ability value.
    """
    return [
        {
            "horseNumber": r.number,
            "abilityScore": r.ability_score,
            "winProbability": r.p_win,
            "top3Probability": r.p_top3,
            "grade": _diagnosis_grade(r.p_win),
            "reason": _diagnosis_reason(r, calibrated),
        }
        for r in forecast.runners
    ]


# ------------------------------------------------------------- tickets


def _ticket_reason(plan: TicketPlan, calibrated: bool = False) -> str:
    if plan.probability_tickets:
        if plan.win_ev_estimates:
            base = (
                "校正済みの確率による参考候補。購入推奨ではありません"
                if calibrated else
                "未校正の確率による参考候補。購入推奨ではありません"
            )
        else:
            base = (
                "校正済みの確率による参考候補。期待値による購入推奨は"
                "行わず、購入推奨ではありません"
                if calibrated else
                "未校正の確率による参考候補。確率校正が未検証のため期待値は"
                "算出せず、購入推奨ではありません"
            )
    else:
        base = "確率候補が基準に達しないため見送り"
    suppressed = plan.suppressed or {}
    notes = []
    if suppressed.get("ev_win") == "calibration-not-validated":
        if plan.win_ev_estimates:
            notes.append(
                "単勝の期待値は校正済みの推定値として表示"
                "（期待値レーンの購入推奨は引き続き抑制）"
                if calibrated else
                "単勝の期待値は未校正の推定値として表示"
                "（確率校正・実測検証は未完了）"
            )
        else:
            notes.append(
                "単勝の期待値は表示対象のオッズがないため抑制"
                if calibrated else
                "単勝の期待値は確率未校正のため抑制")
    if any(str(k).startswith("ev_") and v == "odds-unavailable"
           for k, v in suppressed.items()):
        notes.append("複合券種は発走前の実オッズ不足のため期待値を算出しない")
    if "forecast" in suppressed:
        notes.append(f"予想自体が未成立: {suppressed['forecast']}")
    return "。".join([base, *notes])


def _ticket_plan_block(plan: TicketPlan, calibrated: bool = False) -> dict:
    items = [
        {
            "kind": KIND_LABELS[ticket.kind],
            "combo": list(ticket.selection),
            "probability": ticket.probability,
        }
        for ticket in plan.probability_tickets
        if ticket.kind in UI_TICKET_KINDS
    ]
    items.sort(key=lambda item: (-item["probability"], item["combo"]))
    items = items[:MAX_UI_TICKET_ITEMS]
    # Win EV estimates (uncalibrated): model win probability x real
    # win odds, only for runners whose win odds actually exist.
    # Combination kinds have no real odds and stay without EV.
    win_ev = [
        {
            "horseNumber": ticket.selection[0],
            "winProbability": ticket.probability,
            "odds": ticket.odds,
            "expectedValue": ticket.expected_return,
        }
        for ticket in plan.win_ev_estimates
    ]
    # Place EV ranges (display only): present only when the payload
    # carried observed place odds. combinedPicks is the combined
    # gate's qualifier list (see combined_gate_picks).
    place_ev = [
        {
            "horseNumber": est.number,
            "top3Probability": est.probability,
            "placeOddsLow": est.place_odds_low,
            "placeOddsHigh": est.place_odds_high,
            "expectedValueLow": est.expected_value_low,
            "expectedValueHigh": est.expected_value_high,
        }
        for est in plan.place_ev_estimates
    ]
    block = {
        "status": "参考候補" if items else "見送り",
        "items": items,
        "reason": _ticket_reason(plan, calibrated),
        "sameModelAndMarks": True,
        "maximumPoints": MAX_UI_TICKET_ITEMS,
        "expectedValue": None,
        "expectedValueStatus": (
            ("calibrated-estimate" if calibrated
             else "uncalibrated-estimate") if win_ev
            else "suppressed-calibration-not-validated"
        ),
        "winExpectedValues": win_ev,
        "suppressed": {k: str(v) for k, v in (plan.suppressed or {}).items()},
    }
    if place_ev:
        block["placeExpectedValues"] = place_ev
        block["combinedPicks"] = combined_gate_picks(plan)
    return block


def _recommended_bets(plan: TicketPlan, calibrated: bool = False) -> list[dict]:
    """Full probability-ticket list in the bet_view plan-item shape."""
    reason = _ticket_reason(plan, calibrated)
    bets = []
    for ticket in plan.probability_tickets:
        bets.append({
            "kind": KIND_LABELS[ticket.kind],
            "combos": [list(ticket.selection)],
            "points": 1,
            "level": "参考候補",
            "reason": reason,
            "comboProbabilities": [round(ticket.probability * 100, 1)],
            "probability": ticket.probability,
            "odds": ticket.odds,
            "oddsStatus": ticket.odds_status,
            # The tickets layer allows no EV while calibration is
            # unvalidated; keep the field present and explicitly null.
            "expectedValue": None,
            "stakeUnits": None,
        })
    # EV-lane tickets exist only when the tickets layer produced them
    # (validated calibration); include them verbatim if ever present.
    for ticket in plan.ev_tickets:
        bets.append({
            "kind": KIND_LABELS[ticket.kind],
            "combos": [list(ticket.selection)],
            "points": 1,
            "level": "期待値",
            "reason": "校正済み確率と実オッズによる期待値候補",
            "comboProbabilities": [round(ticket.probability * 100, 1)],
            "probability": ticket.probability,
            "odds": ticket.odds,
            "oddsStatus": ticket.odds_status,
            "expectedValue": ticket.expected_return,
            "stakeUnits": ticket.stake_units,
        })
    return bets


# ---------------------------------------------------------------- race


def _summary_row(race: RaceRecord) -> dict:
    """Snake-case summary row, mirroring the production /api/race body."""
    return {
        "race_id": race.race_id,
        "race_date": race.date,
        "circuit": _value(race.circuit, ""),
        "track": race.track,
        "race_no": _value(race.race_number),
        "start_time": _value(race.start_time, ""),
        "title": _value(race.title, ""),
        "surface": _value(race.surface, ""),
        "distance": _value(race.distance),
        "weather": _value(race.weather, "不明"),
        "condition": _value(race.condition, "不明"),
        "race_status": "",
        "updated_at": _epoch(race.updated_at),
    }


def race_payload(
    race: RaceRecord,
    forecast: RaceForecast,
    pace: PaceForecast,
    tickets: TicketPlan,
    *,
    provenance: Optional[dict] = None,
    calibrated_probabilities: bool = False,
    scenario_frequency: Optional[dict] = None,
) -> dict:
    """Production /api/race/<id> envelope for one rewrite forecast.

    ``provenance`` may carry ``snapshot_sha256`` (SHA-256 of the stored
    raw source snapshot), ``captured_at`` (ISO timestamp of that
    snapshot) and ``odds`` (the production odds rows, passed through
    untouched). Without provenance the receipt fields are null and the
    frontend's unified gate fails closed.
    """
    provenance = provenance or {}
    prediction_marks, unified_marks, honmei = _marks(
        forecast, calibrated_probabilities,
        attention=set(combined_gate_picks(tickets)))
    # Built once so the pace block and the forecast text can never
    # disagree about the measured scenario frequency.
    pace_block = _pace_block(race, pace, scenario_frequency,
                             honmei_number=honmei)
    circuit = _value(race.circuit, "")
    start_time = _value(race.start_time, "")
    unified = {
        "version": UNIFIED_VERSION,
        "raceId": race.race_id,
        "raceDate": race.date,
        "circuit": circuit,
        "modelFamily": "jumps" if race.segment is Segment.JUMPS else "flat",
        "specialHandling": (
            "新馬" if race.segment is Segment.DEBUT
            else "障害" if race.segment is Segment.JUMPS
            else "通常"
        ),
        "capturedAt": provenance.get("captured_at"),
        "trainedThrough": BETA_FIT_THROUGH,
        "modelVersion": MODEL_VERSION,
        "modelHash": model_hash(forecast.beta),
        "adapterVersion": ADAPTER_VERSION,
        "abilityModelVersion": ABILITY_MODEL_VERSION,
        "beta": forecast.beta,
        "probabilityStatus": forecast.probability_status,
        "forecastStatus": forecast.status,
        "roster": [
            {"horseNumber": r.number, "name": _value(r.name, "")}
            for r in race.runners
        ],
        "marks": unified_marks,
        "diagnosis": _diagnosis(forecast, calibrated_probabilities),
        "honmeiHorseNumber": honmei,
        "pace": pace_block,
        "paceStages": _pace_stages(race, pace),
        "ticketPlan": _ticket_plan_block(tickets, calibrated_probabilities),
        "analysisStages": {
            "ability": {"status": "prior-weights-unfitted",
                        "modelVersion": ABILITY_MODEL_VERSION},
            "pace": {"status": "past-corner-evidence-uncalibrated"},
            "probability": {"status": forecast.probability_status,
                            "calibrated": PROBABILITIES_CALIBRATED},
            "marks": {"status": "mechanical-from-probability"},
            "tickets": {"status": (
                ("win-ev-calibrated-estimate" if calibrated_probabilities
                 else "win-ev-uncalibrated-estimate")
                if tickets.win_ev_estimates
                else "probability-only-ev-suppressed"
            )},
        },
        "researchOnly": RESEARCH_ONLY,
        "probabilitiesCalibrated": PROBABILITIES_CALIBRATED,
        "humanOverrides": HUMAN_OVERRIDES,
        "source": ADAPTER_VERSION,
        # Input provenance only: SHA-256 of the stored raw snapshot.
        # Not a sealed pre-off prediction receipt (see module docstring).
        "receiptSha256": provenance.get("snapshot_sha256"),
        "receiptKind": "source-snapshot-sha256",
    }
    detail = {
        "id": race.race_id,
        "circuit": circuit,
        "date": race.date,
        "track": race.track,
        "raceNumber": _value(race.race_number),
        "title": _value(race.title, ""),
        "distance": _value(race.distance),
        "surface": _value(race.surface, ""),
        "weather": _value(race.weather, "不明"),
        "condition": _value(race.condition, "不明"),
        "fieldSize": len(race.runners),
        "startTime": start_time,
        "scheduledStartTime": start_time,
        "horses": [_horse(r, race.segment) for r in race.runners],
        "result": None,
        "source": race.source,
        "predictionStatus": forecast.probability_status,
        "predictionModelVersion": MODEL_VERSION,
        "prediction": None,
        "predictionMarks": prediction_marks,
        "recommendedBets": _recommended_bets(
            tickets, calibrated_probabilities),
        "forecastText": pace_block["text"],
        "unifiedForecast": unified,
    }
    return {
        "ok": True,
        "race_id": race.race_id,
        "summary": _summary_row(race),
        "analysis_ready": forecast.status == "ok",
        "detail_updated_at": (
            race.updated_at.value.astimezone(timezone.utc).isoformat()
            if race.updated_at.present else None
        ),
        "odds": provenance.get("odds") or [],
        "detail": detail,
    }
