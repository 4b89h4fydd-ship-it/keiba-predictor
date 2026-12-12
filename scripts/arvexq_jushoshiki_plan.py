"""Shared bet-plan logic for WIN5 and トリプル馬単 (2026-12-04 rework,
user order: the engine's win probabilities lose to the market, so the
plans are rebuilt on the market itself).

Probability basis (user spec 2026-12-04):
  * Each race's base probabilities are the win odds available at
    generation time, turned into implied probabilities (1/odds) and
    normalised to sum to 1 -- the bookmaker's takeout is removed by
    the normalisation.  (In the backtest the packs carry the final
    odds, so the same code prices the closing market there.)
  * The engine's win probabilities are NOT blended in.  They are used
    only through validated correction conditions (below).
  * Exacta (馬単) probabilities use the discounted Harville form the
    user specified:  P(a first, b second) = p_a * p_b^0.75 / S_a,
    where S_a = sum of p^0.75 over every runner except a.

Corrections (user spec, updated 2026-12-04): the engine is used
only for conditions where its misreading of the odds has been
verified.  Information everyone can see and the market has long
priced in (prize money, class moves, last-race finishes, jockey
changes) is NEVER a correction -- verification showed real/expected
~= 1.0 there.  Two candidates exist and both are still being
tracked, NOT passed:

  A. Late money (人気が2つ以上上昇した馬): verified real/expected
     x1.19.
  B. Layoff >= 60 days with body weight up >= 10 kg: verified
     real/expected x1.55.

Neither is applied today: the plans are odds-only.  Judgment is
2026-12-20; a candidate that passes is enabled in
CORRECTION_REGISTRY below and then applied at HALF its verified
factor (1 + (factor - 1) / 2), per the user's rule.  Until a
candidate is explicitly enabled there, apply_* functions return
the base probabilities unchanged.

Announcement rule for corrections (2026-12-04, user order): even
when a candidate passes and its correction is enabled, the number
of X posts does NOT grow.  A correction is surfaced only through
the app's notification -- never as an extra X post, and the
posted bet texts are not rewritten to advertise it.  The registry
carries this as each entry's "announce" field so the rule travels
with the switch itself.

Input-availability guard for corrections (2026-12-04, user
order): a correction may only use information that is knowable
when the bets are composed -- the formal bets are posted about
60 minutes before the deadline and never changed afterwards.
In particular a correction must NEVER use:
  * later legs' race-day body weights (not yet announced when
    the earlier legs are priced), or
  * last-minute odds movements after the composition time.
Sole exception: for G1 races, the body weights JRA publishes on
Thursday after training may stand in for race-day weights.
Any future correction input must be checked against this guard
before it is wired in.

Allocation (user spec; exhaustive search since 2026-12-06):
  * Per-leg pick counts are chosen by exhaustive search: every
    count vector with 1..MAX_PER_LEG picks per leg whose total
    points (the product of the counts) stay within the cap is
    enumerated, and the vector with the largest hit probability
    (the product of the per-leg prefix sums) wins.  The search
    space is small (WIN5 6^5 = 7,776 vectors, triple 6^3 = 216).
  * This replaced the marginal-gain greedy allocation on
    2026-12-06 (user approval) after the round-2 jushoshiki
    research measured the exact optimum ahead of greedy on the
    same objective -- coverage +0.0012 (WIN5) / +0.0023 (triple),
    positive in both period halves and both years.  greedy_counts
    is kept unchanged as the research reference.
  * The plan total is hard-capped: WIN5 50 points at 100 yen
    (5,000 yen), triple 100 points at 50 yen (5,000 yen).
    build_*_plans raises ValueError if a finished plan ever
    exceeds its cap -- an over-cap plan is never published.

Two versions per product (user spec):
  * "honsen" (本線版): the coverage-maximising plan on the base
    probabilities.
  * "highPayout" (高配当版): the same allocation after removing the
    firmest piece of every leg -- for WIN5 each leg's market
    favourite, for the triple each leg's most likely exacta pair --
    so no all-favourite combination remains.

The naive baseline used by the nightly report ("オッズ上位を同じ
点数で買った場合") is plain_allocation(): top picks by market
probability, counts widened thinnest-leg-first (the pre-2026-12-04
triple rule) up to the same total points.
"""
from __future__ import annotations

import itertools
import json
import os

WIN5_CAP_POINTS = 50
WIN5_UNIT_YEN = 100
TRIPLE_CAP_POINTS = 100
TRIPLE_UNIT_YEN = 50
BUDGET_YEN = 5000
MAX_PER_LEG = 6

LATE_MONEY_RATIO = 1.25   # implied probability must rise >= 25%

# Correction registry (2026-12-04, user order): candidates under
# tracking.  "enabled" stays False until the 2026-12-20 judgment
# passes the candidate; the applied factor is then half the
# verified one (see applied_factor).  Do not enable by hand ahead
# of the judgment.  "announce" records the user's rule that a
# passed correction is surfaced ONLY through the app's
# notification: enabling a correction must never add an X post.
CORRECTION_REGISTRY = {
    "late_money": {"verified_factor": 1.19, "enabled": False,
                   "judgment": "2026-12-20",
                   "announce": "app-notification-only"},
    "layoff_weight": {"verified_factor": 1.55, "enabled": False,
                      "judgment": "2026-12-20",
                      "announce": "app-notification-only"},
}


# Basis stamp (2026-12-13): every generated plan carries this so the
# generated data itself states that the plans are odds-only and the
# tracked correction candidates (A/B/C) are NOT applied yet.
BASIS_NOTE_ODDS_ONLY = "odds-only: 候補A等の補正は未適用（検証判定は2026-12-20）"


def formal_post_at(date: str, first_start: str, product: str):
    """When the day's formal bet post goes out (JST): 60 minutes
    before the product's deadline.  The deadline is the first
    leg's start minus 5 minutes for WIN5 (its sales close) and
    the first leg's start for the triple (its first leg's close)
    -- the same rule the publisher (arvexq-auto-publish's
    jushoshikiTimes) uses.  Returns a JST datetime, or None when
    the start time is unusable.  The generator-side freeze guard
    in arvexq_auto_win5.py / arvexq_auto_triple.py keys off this:
    once the formal post is due, the published plans no longer
    change, so what was posted is what the nightly report scores.
    """
    import datetime as _dt
    try:
        hh, mm = (int(x) for x in str(first_start).strip().split(":"))
        day = _dt.date.fromisoformat(date)
    except (TypeError, ValueError):
        return None
    jst = _dt.timezone(_dt.timedelta(hours=9))
    start = _dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=jst)
    deadline = start - _dt.timedelta(minutes=5 if product == "win5" else 0)
    return deadline - _dt.timedelta(minutes=60)


def applied_factor(name: str):
    """The factor a correction applies with, or None when the
    correction is not enabled: half the verified factor's lift
    (user rule for passed candidates)."""
    entry = CORRECTION_REGISTRY.get(name) or {}
    if not entry.get("enabled"):
        return None
    return 1.0 + (float(entry["verified_factor"]) - 1.0) / 2.0


def market_probabilities(win_odds: dict) -> dict:
    """Normalised implied probabilities from win odds.

    win_odds: {horse_number: odds}.  Runners without a usable odd
    (> 1.0) are dropped.  Returns {} when nothing is usable."""
    inv = {}
    for number, odds in (win_odds or {}).items():
        try:
            o = float(odds)
        except (TypeError, ValueError):
            continue
        if o > 1.0:
            inv[int(number)] = 1.0 / o
    total = sum(inv.values())
    if total <= 0:
        return {}
    return {n: v / total for n, v in inv.items()}


def exacta_pairs(probs: dict) -> list:
    """All (probability, first, second) exacta pairs, best first.

    P(a, b) = p_a * p_b^0.75 / sum_{c != a} p_c^0.75  (user spec)."""
    out = []
    for a, pa in probs.items():
        if pa <= 0:
            continue
        s = sum(pb ** 0.75 for c, pb in probs.items() if c != a)
        if s <= 0:
            continue
        for b, pb in probs.items():
            if b == a or pb <= 0:
                continue
            out.append((pa * pb ** 0.75 / s, a, b))
    out.sort(key=lambda x: (-x[0], x[1], x[2]))
    return out


def late_money_movements(ref_odds: dict, now_odds: dict) -> dict:
    """Runners whose implied probability rose >= LATE_MONEY_RATIO
    between the reference snapshot and now.  Returns
    {number: ratio} for the boosted runners only."""
    ref = market_probabilities(ref_odds)
    now = market_probabilities(now_odds)
    out = {}
    for n, p_now in now.items():
        p_ref = ref.get(n)
        if p_ref and p_ref > 0 and p_now / p_ref >= LATE_MONEY_RATIO:
            out[n] = p_now / p_ref
    return out


def apply_late_money_boost(probs: dict, movements: dict) -> tuple:
    """Boost the moved runners and renormalise.  Returns
    (new_probs, [numbers boosted]).  The correction is NOT enabled
    (see CORRECTION_REGISTRY): until the 2026-12-20 judgment passes
    it, this returns the base probabilities unchanged."""
    factor = applied_factor("late_money")
    if factor is None or not movements:
        return dict(probs), []
    boosted = [n for n in movements if n in probs]
    if not boosted:
        return dict(probs), []
    out = {n: p * (factor if n in boosted else 1.0)
           for n, p in probs.items()}
    total = sum(out.values())
    if total <= 0:
        return dict(probs), []
    return {n: p / total for n, p in out.items()}, boosted


def load_movements(root: str, date: str, race_id: str, now_odds: dict) -> dict:
    """Movement data for one race from the research odds-band
    capture (rewrite/data/research/odds_bands/<date>.jsonl): the
    earliest snapshot of the race is the reference, the pack odds
    are 'now'.  Returns {} when no snapshot exists (the normal case
    at morning generation time) -- the correction then stays off."""
    path = os.path.join(root, "rewrite", "data", "research",
                        "odds_bands", f"{date}.jsonl")
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return {}
    ref = None
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("race") == race_id and isinstance(row.get("win"), dict):
            ref = {int(k): v for k, v in row["win"].items()}
            break
    if not ref:
        return {}
    return late_money_movements(ref, now_odds)


def _prefix_sums(pool: list) -> list:
    out, s = [], 0.0
    for p in pool:
        s += p
        out.append(s)
    return out


def greedy_counts(pools: list, cap: int, max_per_leg: int = MAX_PER_LEG) -> list:
    """Per-leg pick counts by marginal (hit gain / point gain).

    pools: per-leg item probabilities, best first.  Every leg starts
    at one pick; the next pick goes to the leg with the largest
    (hit-probability gain / point gain); ties go to the larger hit
    gain, then the earlier leg.  Never exceeds cap points."""
    legs = [list(p) for p in pools]
    counts = [1 if p else 0 for p in legs]
    if any(c == 0 for c in counts):
        return counts
    pref = [_prefix_sums(p) for p in legs]

    def points(cs):
        t = 1
        for c in cs:
            t *= max(1, c)
        return t

    def hit(cs):
        h = 1.0
        for i, c in enumerate(cs):
            h *= pref[i][c - 1] if c else 0.0
        return h

    while True:
        cur_points, cur_hit = points(counts), hit(counts)
        best = None
        best_key = None
        for i, pool in enumerate(legs):
            k = counts[i]
            if k >= min(max_per_leg, len(pool)):
                continue
            trial = counts[:]
            trial[i] += 1
            new_points = points(trial)
            if new_points > cap:
                continue
            d_points = new_points - cur_points
            d_hit = hit(trial) - cur_hit
            if d_points <= 0 or d_hit <= 0:
                continue
            key = (d_hit / d_points, d_hit, -i)
            if best_key is None or key > best_key:
                best_key, best = key, i
        if best is None:
            return counts
        counts[best] += 1


def optimal_counts(pools: list, cap: int, max_per_leg: int = MAX_PER_LEG) -> list:
    """Per-leg pick counts by exhaustive search (2026-12-06,
    user approval): the count vector whose hit probability --
    the product of the per-leg prefix sums -- is largest among
    every vector with 1..min(max_per_leg, len(pool)) picks per
    leg and total points (product of counts) <= cap.

    Ties go to the first vector in lexicographic order, the same
    rule the verifying backtest (round-2 jushoshiki research)
    used.  The exact optimum never scores below greedy_counts on
    this objective; greedy is the same search approximated."""
    legs = [list(p) for p in pools]
    counts = [1 if p else 0 for p in legs]
    if any(c == 0 for c in counts):
        return counts
    pref = [_prefix_sums(p) for p in legs]
    ranges = [range(1, min(max_per_leg, len(p)) + 1) for p in legs]
    best = None
    best_hit = -1.0
    for trial in itertools.product(*ranges):
        points = 1
        for c in trial:
            points *= c
        if points > cap:
            continue
        hit = 1.0
        for i, c in enumerate(trial):
            hit *= pref[i][c - 1]
        if hit > best_hit:
            best_hit, best = hit, trial
    return list(best) if best is not None else counts


def plain_counts(pools: list, target_points: int,
                 max_per_leg: int = MAX_PER_LEG) -> list:
    """The naive baseline allocation: counts widened thinnest-leg
    first (ties: the leg whose next item is most likely) until the
    total reaches target_points (never above it)."""
    counts = [1 if p else 0 for p in pools]
    if any(c == 0 for c in counts):
        return counts

    def points(cs):
        t = 1
        for c in cs:
            t *= max(1, c)
        return t

    while points(counts) < target_points:
        best = None
        best_key = None
        for i, pool in enumerate(pools):
            if counts[i] >= min(max_per_leg, len(pool)):
                continue
            trial = counts[:]
            trial[i] += 1
            if points(trial) > target_points:
                continue
            key = (counts[i], -pool[counts[i]], i)
            if best_key is None or key < best_key:
                best_key, best = key, i
        if best is None:
            break
        counts[best] += 1
    return counts


def plan_totals(counts: list, unit_yen: int) -> tuple:
    points = 1
    for c in counts:
        points *= max(1, c)
    return points, points * unit_yen


def hit_probability(pools: list, counts: list) -> float:
    h = 1.0
    for pool, c in zip(pools, counts):
        if not c:
            return 0.0
        h *= sum(pool[:c])
    return h


def build_win5_plans(leg_probs: list, movements: list = None) -> dict:
    """leg_probs: per-leg {number: base probability}.  movements:
    per-leg movement dicts (optional).  Returns
    {"honsen": plan, "highPayout": plan}; a plan is
    {"counts": [...], "points": n, "amount": yen,
     "hitProbability": p, "corrected": [numbers]}."""
    plans = {}
    corrected_all = []
    probs = []
    for i, leg in enumerate(leg_probs):
        mv = (movements or [{}] * len(leg_probs))[i]
        adj, boosted = apply_late_money_boost(leg, mv)
        probs.append(adj)
        corrected_all.extend(boosted)
    pools = [sorted(p.values(), reverse=True) for p in probs]
    counts = optimal_counts(pools, WIN5_CAP_POINTS)
    points, amount = plan_totals(counts, WIN5_UNIT_YEN)
    if points > WIN5_CAP_POINTS or amount > BUDGET_YEN:
        raise ValueError(f"WIN5 plan over cap: {points} points")
    plans["honsen"] = {
        "counts": counts, "points": points, "amount": amount,
        "unitYen": WIN5_UNIT_YEN,
        "hitProbability": hit_probability(pools, counts),
        "corrected": sorted(set(corrected_all)),
        "basis": "odds-only", "basisNote": BASIS_NOTE_ODDS_ONLY,
    }
    # 高配当版: drop each leg's market favourite, then re-allocate.
    pools_hp = []
    for p in probs:
        rest = sorted(p.values(), reverse=True)[1:]
        pools_hp.append(rest)
    if all(pools_hp):
        counts_hp = optimal_counts(pools_hp, WIN5_CAP_POINTS)
        points_hp, amount_hp = plan_totals(counts_hp, WIN5_UNIT_YEN)
        if points_hp > WIN5_CAP_POINTS or amount_hp > BUDGET_YEN:
            raise ValueError(f"WIN5 highPayout plan over cap: {points_hp}")
        plans["highPayout"] = {
            "counts": counts_hp, "points": points_hp, "amount": amount_hp,
            "unitYen": WIN5_UNIT_YEN,
            "hitProbability": hit_probability(pools_hp, counts_hp),
            "corrected": sorted(set(corrected_all)),
        "basis": "odds-only", "basisNote": BASIS_NOTE_ODDS_ONLY,
        }
    return plans


def build_triple_plans(leg_probs: list, movements: list = None) -> dict:
    """leg_probs: per-leg {number: base probability} for the three
    races.  Plans carry per-leg pair counts; the pair lists
    themselves are exacta_pairs() of the (corrected) probabilities."""
    plans = {}
    corrected_all = []
    pair_lists = []
    for i, leg in enumerate(leg_probs):
        mv = (movements or [{}] * len(leg_probs))[i]
        adj, boosted = apply_late_money_boost(leg, mv)
        corrected_all.extend(boosted)
        pair_lists.append([p for p, _, _ in exacta_pairs(adj)])
    counts = optimal_counts(pair_lists, TRIPLE_CAP_POINTS)
    points, amount = plan_totals(counts, TRIPLE_UNIT_YEN)
    if points > TRIPLE_CAP_POINTS or amount > BUDGET_YEN:
        raise ValueError(f"triple plan over cap: {points} points")
    plans["honsen"] = {
        "counts": counts, "points": points, "amount": amount,
        "unitYen": TRIPLE_UNIT_YEN,
        "hitProbability": hit_probability(pair_lists, counts),
        "corrected": sorted(set(corrected_all)),
        "basis": "odds-only", "basisNote": BASIS_NOTE_ODDS_ONLY,
    }
    pools_hp = [pl[1:] for pl in pair_lists]
    if all(pools_hp):
        counts_hp = optimal_counts(pools_hp, TRIPLE_CAP_POINTS)
        points_hp, amount_hp = plan_totals(counts_hp, TRIPLE_UNIT_YEN)
        if points_hp > TRIPLE_CAP_POINTS or amount_hp > BUDGET_YEN:
            raise ValueError(f"triple highPayout plan over cap: {points_hp}")
        plans["highPayout"] = {
            "counts": counts_hp, "points": points_hp, "amount": amount_hp,
            "unitYen": TRIPLE_UNIT_YEN,
            "hitProbability": hit_probability(pools_hp, counts_hp),
            "corrected": sorted(set(corrected_all)),
        "basis": "odds-only", "basisNote": BASIS_NOTE_ODDS_ONLY,
        }
    return plans
