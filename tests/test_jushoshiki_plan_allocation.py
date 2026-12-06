"""Allocation invariants for scripts/arvexq_jushoshiki_plan.py.

Since 2026-12-06 (user approval) the WIN5 / triple-umantan plans
allocate per-leg pick counts by exhaustive search (optimal_counts)
instead of the marginal-gain greedy.  These tests pin the two
properties the switch must never lose:

  * the exhaustive allocation never scores below greedy on the
    objective both optimise (the product of per-leg prefix sums),
    and matches an independent brute-force reference;
  * no finished plan ever exceeds its hard cap (WIN5 50 points /
    triple 100 points, 5,000 yen each), whatever the inputs.
"""
import importlib.util
import itertools
import random
from pathlib import Path

import pytest

_MODULE_PATH = (Path(__file__).resolve().parents[1] / "scripts"
                / "arvexq_jushoshiki_plan.py")
_spec = importlib.util.spec_from_file_location("arvexq_jushoshiki_plan",
                                              _MODULE_PATH)
plan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plan)


def _random_pools(rng, legs, max_items=14):
    pools = []
    for _ in range(legs):
        n = rng.randint(2, max_items)
        raw = sorted((rng.random() + 0.01 for _ in range(n)), reverse=True)
        total = sum(raw)
        pools.append([x / total for x in raw])
    return pools


def _brute_force(pools, cap, max_per_leg):
    pref = []
    for pool in pools:
        s, out = 0.0, []
        for x in pool:
            s += x
            out.append(s)
        pref.append(out)
    best, best_hit = None, -1.0
    ranges = [range(1, min(max_per_leg, len(p)) + 1) for p in pools]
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
    return list(best)


@pytest.mark.parametrize("legs,cap", [(5, plan.WIN5_CAP_POINTS),
                                      (3, plan.TRIPLE_CAP_POINTS)])
def test_optimal_never_below_greedy_and_within_cap(legs, cap):
    rng = random.Random(20261206)
    for _ in range(60):
        pools = _random_pools(rng, legs)
        greedy = plan.greedy_counts(pools, cap)
        optimal = plan.optimal_counts(pools, cap)
        assert plan.hit_probability(pools, optimal) >= \
            plan.hit_probability(pools, greedy) - 1e-12
        points, _ = plan.plan_totals(optimal, 1)
        assert points <= cap
        for pool, c in zip(pools, optimal):
            assert 1 <= c <= min(plan.MAX_PER_LEG, len(pool))


def test_optimal_matches_brute_force_reference():
    rng = random.Random(42)
    for legs, cap in [(5, 50), (3, 100), (4, 36)]:
        for _ in range(25):
            pools = _random_pools(rng, legs, max_items=9)
            assert plan.optimal_counts(pools, cap) == \
                _brute_force(pools, cap, plan.MAX_PER_LEG)


def test_optimal_empty_pool_matches_greedy_edge_case():
    pools = [[0.6, 0.4], [], [0.5, 0.3, 0.2]]
    assert plan.optimal_counts(pools, 50) == [1, 0, 1]
    assert plan.greedy_counts(pools, 50) == [1, 0, 1]


def test_build_plans_never_exceed_caps():
    rng = random.Random(7)
    for _ in range(40):
        win5_legs = []
        for _ in range(5):
            n = rng.randint(6, 16)
            raw = {i + 1: rng.random() + 0.05 for i in range(n)}
            total = sum(raw.values())
            win5_legs.append({k: v / total for k, v in raw.items()})
        for name, p in plan.build_win5_plans(win5_legs).items():
            assert p["points"] <= plan.WIN5_CAP_POINTS, name
            assert p["amount"] <= plan.BUDGET_YEN, name
            assert p["amount"] == p["points"] * plan.WIN5_UNIT_YEN
        triple_legs = win5_legs[:3]
        for name, p in plan.build_triple_plans(triple_legs).items():
            assert p["points"] <= plan.TRIPLE_CAP_POINTS, name
            assert p["amount"] <= plan.BUDGET_YEN, name
            assert p["amount"] == p["points"] * plan.TRIPLE_UNIT_YEN


def test_build_plans_use_optimal_counts():
    legs = [{1: 0.40, 2: 0.25, 3: 0.15, 4: 0.10, 5: 0.06, 6: 0.04},
            {1: 0.30, 2: 0.28, 3: 0.20, 4: 0.12, 5: 0.06, 6: 0.04},
            {1: 0.22, 2: 0.21, 3: 0.20, 4: 0.19, 5: 0.10, 6: 0.08},
            {1: 0.55, 2: 0.20, 3: 0.12, 4: 0.07, 5: 0.04, 6: 0.02},
            {1: 0.34, 2: 0.26, 3: 0.18, 4: 0.11, 5: 0.07, 6: 0.04}]
    pools = [sorted(p.values(), reverse=True) for p in legs]
    plans = plan.build_win5_plans(legs)
    assert plans["honsen"]["counts"] == \
        plan.optimal_counts(pools, plan.WIN5_CAP_POINTS)
    assert plans["honsen"]["hitProbability"] == \
        plan.hit_probability(pools, plans["honsen"]["counts"])
