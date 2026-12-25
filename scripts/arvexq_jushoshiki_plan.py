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


def optimal_counts(pools: list, cap: int, max_per_leg: int = MAX_PER_LEG,
                   min_per_leg: int = 1) -> list:
    """Per-leg pick counts by exhaustive search (2026-12-06,
    user approval): the count vector whose hit probability --
    the product of the per-leg prefix sums -- is largest among
    every vector with min_per_leg..min(max_per_leg, len(pool))
    picks per leg and total points (product of counts) <= cap.

    Ties go to the first vector in lexicographic order, the same
    rule the verifying backtest (round-2 jushoshiki research)
    used.  The exact optimum never scores below greedy_counts on
    this objective; greedy is the same search approximated."""
    legs = [list(p) for p in pools]
    counts = [1 if p else 0 for p in legs]
    if any(c == 0 for c in counts):
        return counts
    pref = [_prefix_sums(p) for p in legs]
    ranges = [range(min(min_per_leg, len(p)),
                    min(max_per_leg, len(p)) + 1) for p in legs]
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


# ---------------------------------------------------------------------
# Method plans (2026-12-26, user decision "新しい買い方"): the
# two-stage construction the user settled with the assistant on the
# 2026-12-19 WIN5 / 2026-12-25 triple samples.
#
#   Stage 1 (candidates): per leg, a pool of at most
#   METHOD_POOL_SIZE horses -- the top of the user's own win
#   probabilities (estimated without looking at the odds), plus
#   the market favourite when it is not already there.  Each pool
#   horse carries one of three roles: 的中 (own probability high),
#   配当 (own probability above the market's normalised figure),
#   市場 (the market's axis), with 両方 when the first two overlap
#   at the top.
#
#   Stage 2 (narrowing): the whole product is designed as ONE
#   allocation problem first -- per-leg counts by the same
#   exhaustive search as optimal_counts, maximising the product
#   of the per-leg own-probability prefix sums within the hard
#   cap.  Before the search, the market favourite is cut from
#   the first-place candidates of the one or two legs where the
#   user's estimate and the market disagree most (gap ratio =
#   the favourite's raw implied probability 1/odds divided by
#   the user's own probability for it, at least
#   METHOD_GAP_RATIO_MIN).  For WIN5 a favourite firmer than
#   METHOD_FIRM_GUARD_RAW raw implied is never cut (too strong
#   an axis to drop); for the triple there is no firm guard and
#   only the single largest-gap leg is cut, because the cut
#   favourite stays available in second place.
#
#   The popularity-rank sums of the finished combinations are
#   computed and carried on the plan ("popSums"): combinations
#   whose winners' popularity ranks sum to a single digit are
#   the tickets everybody else holds, and the cut above is what
#   keeps them to a few -- the rule reduces them, it does not
#   force them to zero (user decision).  The 15-16 band is
#   reported as a reference only, never targeted.
#
# A leg is {"own": {number: own win probability},
#           "odds": {number: win odds}}; the market figures and
# the popularity ranks are derived from the odds here, so every
# figure in one plan comes from one odds snapshot (the builder
# passes the pack odds with the live-odds overlay applied --
# for the triple that is the pre-deadline snapshot, which is
# what the user's rule requires for the market axis).
# build_method_* return None when any leg lacks the inputs the
# rule needs (own probabilities or odds); the caller then keeps
# the previous plans -- the method never runs on half inputs.

METHOD_RULE_ID = "method-2026-12-26"
METHOD_GAP_RATIO_MIN = 2.5
METHOD_FIRM_GUARD_RAW = 0.45
METHOD_POOL_SIZE = 5
METHOD_MAX_CUT_LEGS_WIN5 = 2
METHOD_MAX_CUT_LEGS_TRIPLE = 1
METHOD_ZONE = (15, 16)


def popularity_ranks(win_odds: dict) -> dict:
    """Popularity rank per runner from win odds (1 = favourite);
    ties go to the lower horse number."""
    order = sorted((win_odds or {}).items(), key=lambda kv: (kv[1], kv[0]))
    return {int(n): i + 1 for i, (n, _) in enumerate(order)}


def _normalised(probs: dict) -> dict:
    total = sum(probs.values())
    if total <= 0:
        return {}
    return {n: p / total for n, p in probs.items()}


def _method_leg(raw: dict):
    """One leg prepared for the method rule, or None when the
    inputs are unusable: own probabilities normalised, the
    market's raw implied and normalised probabilities, the
    popularity ranks, the market favourite and the stage-1
    pool (own top METHOD_POOL_SIZE plus the favourite)."""
    own_in = {int(n): float(p) for n, p in (raw.get("own") or {}).items()
              if isinstance(p, (int, float)) and not isinstance(p, bool) and p > 0}
    odds = {}
    for n, o in (raw.get("odds") or {}).items():
        try:
            o = float(o)
        except (TypeError, ValueError):
            continue
        if o > 1.0:
            odds[int(n)] = o
    if len(own_in) < 2 or len(odds) < 2:
        return None
    if any(n not in odds for n in own_in):
        return None
    own = _normalised(own_in)
    market_raw = {n: 1.0 / o for n, o in odds.items()}
    market = market_probabilities(odds)
    ranks = popularity_ranks(odds)
    favourite = min(odds, key=lambda n: (odds[n], n))
    by_own = sorted(own, key=lambda n: (-own[n], n))
    pool = list(by_own[:METHOD_POOL_SIZE])
    if favourite not in pool:
        pool.append(favourite)
    return {
        "own": own, "odds": odds, "marketRaw": market_raw,
        "market": market, "ranks": ranks, "favourite": favourite,
        "byOwn": by_own, "pool": pool,
    }


def _gap_ratio(leg: dict) -> float:
    fav = leg["favourite"]
    own_fav = leg["own"].get(fav, 0.0)
    if own_fav <= 0:
        return float("inf")
    return leg["marketRaw"][fav] / own_fav


def _cut_legs(legs: list, max_cuts: int, firm_guard: bool) -> list:
    """Leg indices whose market favourite is cut from the
    first-place candidates: the largest gap ratios first, among
    legs whose ratio clears METHOD_GAP_RATIO_MIN (and, when
    firm_guard, whose favourite is not too firm to drop)."""
    scored = []
    for i, leg in enumerate(legs):
        ratio = _gap_ratio(leg)
        if ratio < METHOD_GAP_RATIO_MIN:
            continue
        if firm_guard and leg["marketRaw"][leg["favourite"]] >= METHOD_FIRM_GUARD_RAW:
            continue
        scored.append((ratio, i))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return sorted(i for _, i in scored[:max_cuts])


def _pop_sum_stats(rank_lists: list) -> dict:
    """Popularity-rank sums over every combination of the given
    per-leg rank lists (the winners' ranks for the triple)."""
    combos = 0
    single = 0
    zone = 0
    lo = hi = None
    for combo in itertools.product(*rank_lists):
        s = sum(combo)
        combos += 1
        if s <= 9:
            single += 1
        if METHOD_ZONE[0] <= s <= METHOD_ZONE[1]:
            zone += 1
        lo = s if lo is None else min(lo, s)
        hi = s if hi is None else max(hi, s)
    return {"combos": combos, "singleDigit": single, "zone": zone,
            "min": lo, "max": hi}


def method_role(leg: dict, number: int) -> str:
    """The stage-1 role of a pool horse: 市場 (the market's
    axis), 両方 (own top and near the market's top), 配当 (own
    probability above the market's normalised figure), 的中
    (own probability carries it)."""
    own_rank = leg["byOwn"].index(number) + 1 if number in leg["own"] else 99
    pop_rank = leg["ranks"].get(number, 99)
    if pop_rank == 1 and own_rank > 1:
        return "市場"
    if own_rank <= 2 and pop_rank <= 3:
        return "両方"
    if leg["own"].get(number, 0.0) > leg["market"].get(number, 0.0):
        return "配当"
    return "的中率"


def build_method_win5_plan(legs_in: list) -> dict | None:
    """The WIN5 plan under the 2026-12-26 method rule.  Returns
    None when any leg lacks usable own probabilities or odds."""
    legs = [_method_leg(raw) for raw in legs_in]
    if any(leg is None for leg in legs) or len(legs) != 5:
        return None
    cuts = _cut_legs(legs, METHOD_MAX_CUT_LEGS_WIN5, firm_guard=True)
    pools = []
    for i, leg in enumerate(legs):
        pool = [n for n in leg["byOwn"] if n in leg["pool"]]
        if i in cuts:
            pool = [n for n in pool if n != leg["favourite"]]
        if not pool:
            return None
        pools.append(pool)
    prob_pools = [[leg["own"][n] for n in pool] for leg, pool in zip(legs, pools)]
    # The adopted form never lets a leg ride on a single horse:
    # at least two picks per leg, then the allocation search.
    counts = optimal_counts(prob_pools, WIN5_CAP_POINTS,
                            max_per_leg=max(len(p) for p in prob_pools),
                            min_per_leg=2)
    points, amount = plan_totals(counts, WIN5_UNIT_YEN)
    if points > WIN5_CAP_POINTS or amount > BUDGET_YEN:
        raise ValueError(f"WIN5 method plan over cap: {points} points")
    picks = [pool[:c] for pool, c in zip(pools, counts)]
    return {
        "rule": METHOD_RULE_ID,
        "counts": counts, "points": points, "amount": amount,
        "unitYen": WIN5_UNIT_YEN,
        "hitProbability": hit_probability(prob_pools, counts),
        "picks": picks,
        "pools": pools,
        "legs": legs,
        "cutLegs": [
            {"legIndex": i, "number": legs[i]["favourite"],
             "gapRatio": round(_gap_ratio(legs[i]), 3),
             "marketRaw": round(legs[i]["marketRaw"][legs[i]["favourite"]], 4),
             "own": round(legs[i]["own"][legs[i]["favourite"]], 4)}
            for i in cuts
        ],
        "popSums": _pop_sum_stats(
            [[legs[i]["ranks"][n] for n in picks[i]] for i in range(len(legs))]),
    }


def build_method_triple_plan(legs_in: list) -> dict | None:
    """The triple-umantan plan under the 2026-12-26 method rule
    ("和" read as the sum of the WINNERS' popularity ranks; a
    cut favourite stays available in second place).  Returns
    None when any leg lacks usable own probabilities or odds."""
    legs = [_method_leg(raw) for raw in legs_in]
    if any(leg is None for leg in legs) or len(legs) != 3:
        return None
    cuts = _cut_legs(legs, METHOD_MAX_CUT_LEGS_TRIPLE, firm_guard=False)
    pair_lists = []
    pair_numbers = []
    for i, leg in enumerate(legs):
        firsts = set(leg["pool"])
        if i in cuts:
            firsts.discard(leg["favourite"])
        seconds = set(leg["pool"]) | {leg["favourite"]}
        pairs = [(p, a, b) for p, a, b in exacta_pairs(leg["own"])
                 if a in firsts and b in seconds]
        if not pairs:
            return None
        pair_lists.append([p for p, _, _ in pairs])
        pair_numbers.append([(a, b) for _, a, b in pairs])
    counts = optimal_counts(pair_lists, TRIPLE_CAP_POINTS)
    points, amount = plan_totals(counts, TRIPLE_UNIT_YEN)
    if points > TRIPLE_CAP_POINTS or amount > BUDGET_YEN:
        raise ValueError(f"triple method plan over cap: {points} points")
    chosen = [nums[:c] for nums, c in zip(pair_numbers, counts)]
    winner_ranks = []
    for i, pairs in enumerate(chosen):
        winners = sorted({a for a, _ in pairs})
        winner_ranks.append([legs[i]["ranks"][n] for n in winners])
    return {
        "rule": METHOD_RULE_ID,
        "counts": counts, "points": points, "amount": amount,
        "unitYen": TRIPLE_UNIT_YEN,
        "hitProbability": hit_probability(pair_lists, counts),
        "pairs": chosen,
        "pairProbs": [[p for p in pl[:c]] for pl, c in zip(pair_lists, counts)],
        "legs": legs,
        "cutLegs": [
            {"legIndex": i, "number": legs[i]["favourite"],
             "gapRatio": round(_gap_ratio(legs[i]), 3),
             "marketRaw": round(legs[i]["marketRaw"][legs[i]["favourite"]], 4),
             "own": round(legs[i]["own"][legs[i]["favourite"]], 4)}
            for i in cuts
        ],
        "popSums": _pop_sum_stats(winner_ranks),
    }
