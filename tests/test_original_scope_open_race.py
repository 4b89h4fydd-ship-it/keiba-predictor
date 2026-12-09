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


def _short_block(ps, ana=7):
    b = _block(ps)
    b["ticketPlan"] = {"legs": [
        {"kind": "複勝", "label": "本線", "combos": [[1]]},
        {"kind": "3連複", "label": "穴", "combos": [[1, 2, ana]], "ana": ana}]}
    return b


class ShortNarTest(TestCase):
    PS = [.3, .2, .15, .12, .1, .08, .05]

    def test_short_race_with_ana_leg_is_picked(self):
        v = sc.evaluate_short_nar({"distance": 1200, "surface": "ダート"}, _short_block(self.PS))
        self.assertEqual(v["category"], "短距離")
        self.assertEqual([l["label"] for l in v["plan"]], ["本線", "穴"])
        self.assertAlmostEqual(v["score"], .5)  # no odds: 10x floor
        v = sc.evaluate_short_nar({"distance": 1200, "horses": [{"horseNumber": 7, "winOdds": 30}]},
                                  _short_block(self.PS))
        self.assertAlmostEqual(v["score"], 1.5)

    def test_long_race_and_no_ana_leg_are_not(self):
        self.assertIsNone(sc.evaluate_short_nar({"distance": 1400}, _short_block(self.PS)))
        self.assertIsNone(sc.evaluate_short_nar({"distance": 1600}, _short_block(self.PS)))
        b = _short_block(self.PS); b["ticketPlan"]["legs"] = b["ticketPlan"]["legs"][:1]
        self.assertIsNone(sc.evaluate_short_nar({"distance": 1200}, b))

    def test_small_field_and_missing_distance_are_not(self):
        self.assertIsNone(sc.evaluate_short_nar({"distance": 1200}, _short_block([.3, .3, .2, .1, .1])))
        self.assertIsNone(sc.evaluate_short_nar({}, _short_block(self.PS)))
