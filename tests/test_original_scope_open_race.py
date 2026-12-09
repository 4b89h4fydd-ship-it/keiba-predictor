"""厳選 = the open race (2026-12-09 refit on settled payouts)."""
from unittest import TestCase

from scripts import arvexq_original_scope as sc


def _block(ps):
    return {"oddsUsed": False, "horses": [
        {"horseNumber": i + 1, "abilityRank": i + 1, "probability": p}
        for i, p in enumerate(ps)]}


class OpenRaceTest(TestCase):
    def test_open_race_is_picked_with_umaren_flow(self):
        v = sc.evaluate_open_race({"surface": "ダート"},
                                  _block([.28, .2, .15, .12, .1, .08, .07]))
        self.assertEqual(v["category"], "混戦")
        self.assertEqual(v["plan"], [{"kind": "馬連", "combos": [[1, 2], [1, 3], [1, 4], [1, 5]]}])

    def test_clear_favourite_and_very_open_are_not(self):
        self.assertIsNone(sc.evaluate_open_race({}, _block([.4, .2, .15, .12, .13])))
        self.assertIsNone(sc.evaluate_open_race({}, _block([.18, .17, .16, .15, .14, .2])))

    def test_small_field_jump_and_odds_blocks_are_not(self):
        self.assertIsNone(sc.evaluate_open_race({}, _block([.3, .3, .2, .2])))
        self.assertIsNone(sc.evaluate_open_race({"surface": "障害"}, _block([.28, .2, .15, .12, .1])))
        b = _block([.28, .2, .15, .12, .1]); b["oddsUsed"] = True
        self.assertIsNone(sc.evaluate_open_race({}, b))
