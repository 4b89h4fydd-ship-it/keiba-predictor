# -*- coding: utf-8 -*-
"""Adopted-form wiring (owner 2026-12-22): the rank-sum order
that deals NAR marks on an opted-in run with a foundation file.

The order function must reproduce the measurement chain's
_ranksum_order (v12_lib.ranks_desc + cand37 members) exactly,
and must fall back (None) on any gap instead of guessing.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "scripts"))
import arvexq_netkeiba_original as mod  # noqa: E402


def _entry(**kw):
    e = {"useLastGood": False, "hasProdTop3": False,
         "candidates": [
             {"num": 1, "best52": 50.0, "recent52": 40.0,
              "rate34": 0.5, "lastGood37": None, "nkBest": 30},
             {"num": 2, "best52": 50.0, "recent52": 45.0,
              "rate34": 0.5, "lastGood37": None, "nkBest": 30},
             {"num": 3, "best52": 40.0, "recent52": 35.0,
              "rate34": 0.9, "lastGood37": None, "nkBest": 10}]}
    e.update(kw)
    return e


def test_ranks_desc_ties_averaged():
    assert mod._ranks_desc({1: 10.0, 2: 10.0, 3: 5.0}) == \
        {1: 1.5, 2: 1.5, 3: 3.0}


def test_order_matches_hand_computed_ranksum():
    # best52: 1,2 tie at 1.5 / 3 is 3rd; recent52: 2,1,3;
    # rate34: 3, then 1,2 tie at 2.5; nkBest: 1,2 tie, 3 last.
    # sums: 1 -> 1.5+2+2.5+1.5 = 7.5; 2 -> 1.5+1+2.5+1.5 = 6.5;
    #       3 -> 3+3+1+3 = 10.  Order: 2, 1, 3.
    order, keys = mod._adopted_order(_entry(), [1, 2, 3], {})
    assert order == [2, 1, 3]
    assert keys == ["best52", "recent52", "rate34", "nkBest"]


def test_prodtop3_member_only_when_flagged_and_covered():
    order, keys = mod._adopted_order(
        _entry(hasProdTop3=True), [1, 2, 3],
        {1: 0.9, 2: 0.1, 3: 0.5})
    assert keys[-1] == "prodTop3"
    assert order[0] == 1  # the 0.9 top-3 horse jumps first
    # a candidate missing from the first-stage block drops the
    # member (the chain's hasProd condition), never the race
    order2, keys2 = mod._adopted_order(
        _entry(hasProdTop3=True), [1, 2, 3], {1: 0.9, 2: 0.1})
    assert "prodTop3" not in keys2


def test_fallback_on_gaps():
    # candidate not in today's field -> no dealing
    assert mod._adopted_order(_entry(), [1, 2], {}) is None
    # missing member value -> no dealing
    e = _entry()
    e["candidates"][0]["nkBest"] = None
    assert mod._adopted_order(e, [1, 2, 3], {}) is None


def test_foundation_loader_switch():
    import os
    os.environ.pop("ARVEXQ_ORIGINAL_ADOPTED_MARKS", None)
    assert mod.load_adopted_foundation("2026-12-21") == {}
    assert not mod.adopted_marks_enabled()
