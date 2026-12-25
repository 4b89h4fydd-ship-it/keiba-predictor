"""Reproduction tests for the 2026-12-26 method rule
(scripts/arvexq_jushoshiki_plan.build_method_*_plan).

The fixtures are the two samples the user and the assistant
built by hand on the night of 2026-12-25/26 and the user
adopted ("これにしよ"):

  * WIN5 2026-12-19: the adopted form was 48 points / 4,800 yen,
    per-leg picks 3･7 / 1･7 / 1･3･8 / 8･3 / 2･12, combined own
    probability about 0.56%, and only 4 of the 48 combinations
    with a popularity-rank sum in single digits (the market
    favourites of 中京11R and 阪神11R -- the two largest-gap legs
    -- cut).
  * Triple 2026-12-25 大井 (deadline snapshot, 18:28): only the
    大井11R favourite (8番, 1.3x) was cut from first place and
    kept in second; the winners' popularity-rank sums started
    at 7 instead of 3.

Inputs: the own win probabilities are the estimates recorded
for the samples (percent, full-field).  Runners outside the
samples' candidate lists carry the residual probability mass,
spread evenly -- each share stays below the lowest candidate
share, so the stage-1 pools are exactly the samples' pools.
Odds are the race packs' full-field win odds with the samples'
candidate odds (their own snapshot) written over them; the
popularity ranks that produces match the ranks computed for
the samples exactly.
"""
import importlib.util
import json
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_MODULE_PATH = _ROOT / "scripts" / "arvexq_jushoshiki_plan.py"
_spec = importlib.util.spec_from_file_location("arvexq_jushoshiki_plan",
                                              _MODULE_PATH)
plan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plan)

_API = _ROOT / "arvexq" / "ui" / "static" / "api-static"


def _pack_odds(race_id):
    pack = json.loads((_API / "race" / f"{race_id}.json").read_text(encoding="utf-8"))
    odds = {}
    for h in pack["detail"].get("horses") or []:
        o = h.get("winOdds")
        if isinstance(o, (int, float)) and not isinstance(o, bool) and o > 1.0:
            odds[int(h["horseNumber"])] = float(o)
    return odds


def _leg(own_pct, odds):
    """own_pct: {number: percent} for the sample candidates.
    The residual mass goes to the other runners evenly."""
    own = {n: p / 100.0 for n, p in own_pct.items()}
    rest = [n for n in odds if n not in own]
    share = (1.0 - sum(own.values())) / len(rest)
    assert share < min(own.values()), "residual share must stay below the pool"
    for n in rest:
        own[n] = share
    return {"own": own, "odds": odds}


WIN5_IDS = ["jra-2026-12-19-阪神-10", "jra-2026-12-19-中山-10",
            "jra-2026-12-19-中京-11", "jra-2026-12-19-阪神-11",
            "jra-2026-12-19-中山-11"]
WIN5_OWN = [{3: 22, 7: 17, 1: 16, 9: 15},
            {1: 30, 7: 18, 3: 15},
            {1: 15, 3: 13, 8: 12, 6: 11},
            {8: 13, 5: 12, 3: 11, 13: 10, 2: 8},
            {2: 18, 12: 13, 1: 11, 8: 9, 3: 8}]
WIN5_ODDS = [{3: 4.1, 7: 1.7, 1: 9.1, 9: 7.3},
             {1: 2.6, 7: 2.5, 3: 24.1},
             {1: 6.6, 3: 12.9, 8: 11.9, 6: 2.6},
             {8: 10.1, 5: 2.8, 3: 12.6, 13: 17.6, 2: 38.4},
             {2: 5.3, 12: 2.1, 1: 14.3, 8: 32.4, 3: 83.4}]


def _win5_legs():
    legs = []
    for rid, own_pct, demo_odds in zip(WIN5_IDS, WIN5_OWN, WIN5_ODDS):
        odds = _pack_odds(rid)
        odds.update(demo_odds)
        legs.append(_leg(own_pct, odds))
    return legs


def test_method_win5_reproduces_adopted_sample():
    result = plan.build_method_win5_plan(_win5_legs())
    assert result is not None
    # The two largest-gap legs are cut: 中京11R (leg 2, favourite
    # 6) and 阪神11R (leg 3, favourite 5).  The firmer favourites
    # (阪神10R 7 at 1.7x, 中山11R 12 at 2.1x) survive the guard.
    assert [(c["legIndex"], c["number"]) for c in result["cutLegs"]] == \
        [(2, 6), (3, 5)]
    assert result["counts"] == [2, 2, 3, 2, 2]
    assert result["picks"] == [[3, 7], [1, 7], [1, 3, 8], [8, 3], [2, 12]]
    assert result["points"] == 48
    assert result["amount"] == 4800
    assert result["hitProbability"] == pytest.approx(0.0056, abs=0.0002)
    sums = result["popSums"]
    assert sums["combos"] == 48
    assert sums["singleDigit"] == 4
    assert sums["min"] == 8 and sums["max"] == 20
    assert sums["zone"] == 11


TRIPLE_OWN = [{1: 18, 3: 16, 10: 15},
              {10: 17, 12: 15, 7: 14},
              {15: 22, 8: 19, 1: 15}]
# Win odds of the 2026-12-25 18:28 published snapshot (the
# pre-deadline re-read the triple rule uses); 大井9R 1番 is the
# final-odds figure, as in the sample (it was outside the
# snapshot's pool).
TRIPLE_ODDS = [
    {3: 1.7, 10: 7.9, 15: 11.7, 5: 12.0, 2: 13.4, 1: 17.0, 13: 17.4,
     8: 19.6, 4: 24.8, 9: 26.0, 7: 26.2, 11: 36.8, 12: 48.8, 14: 49.9,
     6: 104.9},
    {10: 3.9, 11: 4.5, 12: 4.6, 7: 9.8, 9: 12.3, 3: 12.6, 14: 20.5,
     5: 21.1, 15: 22.6, 4: 22.9, 13: 24.2, 6: 31.0, 1: 38.6, 2: 47.3},
    {8: 1.3, 7: 13.0, 14: 13.1, 6: 14.7, 15: 15.4, 1: 25.7, 16: 29.6,
     5: 31.3, 10: 37.4, 3: 38.2, 13: 47.7, 11: 63.4, 4: 79.5, 12: 80.8,
     9: 113.9, 2: 104.4},
]


def test_method_triple_reproduces_adopted_sample():
    legs = [_leg(own, odds) for own, odds in zip(TRIPLE_OWN, TRIPLE_ODDS)]
    result = plan.build_method_triple_plan(legs)
    assert result is not None
    # Only the largest-gap leg is cut: 大井11R (leg 2), favourite
    # 8 -- out of first place, still present in second place.
    assert [(c["legIndex"], c["number"]) for c in result["cutLegs"]] == [(2, 8)]
    leg3 = result["pairs"][2]
    assert leg3 and all(a != 8 for a, _ in leg3)
    assert any(b == 8 for _, b in leg3)
    assert result["points"] <= plan.TRIPLE_CAP_POINTS
    assert result["amount"] == result["points"] * plan.TRIPLE_UNIT_YEN
    assert result["amount"] <= plan.BUDGET_YEN
    points = 1
    for c in result["counts"]:
        points *= c
    assert result["points"] == points
    # The all-favourite winner path (rank sum 3) is gone.
    assert result["popSums"]["min"] >= 7


def test_method_plans_refuse_half_inputs():
    legs = _win5_legs()
    legs[0] = {"own": {}, "odds": legs[0]["odds"]}
    assert plan.build_method_win5_plan(legs) is None
    legs = _win5_legs()
    legs[2] = {"own": legs[2]["own"], "odds": {}}
    assert plan.build_method_win5_plan(legs) is None
    assert plan.build_method_triple_plan(legs[:3]) is None
