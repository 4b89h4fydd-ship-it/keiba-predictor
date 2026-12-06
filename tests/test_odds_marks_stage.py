"""Unit tests for the odds-marks stage (odds-marks-v2, 2026-12-06).

The stage (scripts/arvexq_rewrite_publish._market_marks_rebuild)
re-bases a materials-lane forecast on the market-implied vector
when the payload carries a real win odd for every runner. From
odds-marks-v2 (user order 2026-12-06: issue on the market alone)
the issued vector is the pure market vector. These tests pin, on
synthetic forecasts:

* the ranking is the win-odds order (◎ goes to the market's
  first choice even when the model disagrees),
* every runner's issued strength is its OWN market-implied
  probability — inside what odds-marks-v1 treated as a band
  (far edge within 1.15 of the band's shortest odds) the model
  can no longer reorder runners or take their probability mass,
* forecast (predicted) odds never qualify a race,
* a partial market never qualifies a race (the materials
  vector is kept),
* the stamp info marks the pure-market mode and version, and
  records the market source and update time,
* the stamp info preserves the consumed win-odds vector itself
  (marketOdds, with its sha256) so an issued probability stays
  re-derivable after the payload's odds rows have moved on
  (chain-audit F4, 2026-12-06),
* the replaced materials vector is preserved in the stamp
  info (engineProbabilities) for the nightly odds-marks
  shadow's counterfactual plan.
"""
from __future__ import annotations

import hashlib
import json
import unittest

from rewrite.analysis.forecast import RaceForecast, RunnerForecast
from scripts.arvexq_rewrite_publish import _market_marks_rebuild


def _forecast(probs: dict[int, float]) -> RaceForecast:
    runners = tuple(
        RunnerForecast(
            number=n, name=f"H{n}", ability_score=None, strength=p,
            pace_adjustment=1.0, pace_reasons=(), p_win=p, p_top2=p,
            p_top3=p, mark="", status="ok")
        for n, p in probs.items())
    return RaceForecast("test-race", 1.0, "uncalibrated", runners, "ok")


def _old(odds: dict[int, float], forecast_odds: bool = False) -> dict:
    return {
        "horses": [
            {"horseNumber": n, "winOdds": o, "oddsForecast": forecast_odds}
            for n, o in odds.items()],
        "oddsSource": "netkeiba実オッズ",
        "oddsUpdatedAt": "06:42:45",
    }


class OddsMarksStageTests(unittest.TestCase):
    def test_ranking_follows_market_not_model(self):
        fc = _forecast({1: 0.30, 2: 0.10, 3: 0.25, 4: 0.05, 5: 0.20, 6: 0.10})
        out = _market_marks_rebuild(
            fc, _old({1: 8.0, 2: 2.0, 3: 3.5, 4: 20.0, 5: 5.0, 6: 12.0}),
            "2026-12-05")
        self.assertIsNotNone(out)
        new_forecast, info = out
        marks = {r.number: r.mark for r in new_forecast.runners if r.mark}
        self.assertEqual(
            marks, {2: "◎", 3: "○", 5: "▲", 1: "△", 6: "☆"})
        self.assertTrue(info["applied"])
        self.assertEqual(info["oddsSource"], "netkeiba実オッズ")
        self.assertEqual(info["oddsUpdatedAt"], "06:42:45")

    def test_market_probability_mass_is_preserved(self):
        odds = {1: 8.0, 2: 2.0, 3: 3.5, 4: 20.0, 5: 5.0, 6: 12.0}
        fc = _forecast({n: 0.1 for n in odds})
        new_forecast, _ = _market_marks_rebuild(fc, _old(odds), "2026-12-05")
        inv = {n: 1.0 / o for n, o in odds.items()}
        total = sum(inv.values())
        market = sorted((v / total for v in inv.values()), reverse=True)
        issued = sorted((r.strength for r in new_forecast.runners),
                        reverse=True)
        for expected, got in zip(market, issued):
            self.assertAlmostEqual(expected, got, places=5)

    def test_inside_old_band_market_order_stands(self):
        # 2.0 and 2.2 were inside one band under odds-marks-v1
        # (ratio 1.10 <= 1.15) and the model's preferred runner
        # took the higher mark. Under v2 the market order stands
        # even there: the model's preference moves nothing.
        fc = _forecast({1: 0.05, 2: 0.20, 3: 0.40, 4: 0.05, 5: 0.20, 6: 0.10})
        new_forecast, _ = _market_marks_rebuild(
            fc, _old({1: 30.0, 2: 2.0, 3: 2.2, 4: 25.0, 5: 6.0, 6: 10.0}),
            "2026-12-06")
        marks = {r.number: r.mark for r in new_forecast.runners if r.mark}
        self.assertEqual(marks[2], "◎")
        self.assertEqual(marks[3], "○")

    def test_outside_band_market_order_stands(self):
        # 2.0 vs 2.4: the market's order stands, as it did
        # under v1 outside a band.
        fc = _forecast({1: 0.05, 2: 0.20, 3: 0.40, 4: 0.05, 5: 0.20, 6: 0.10})
        new_forecast, _ = _market_marks_rebuild(
            fc, _old({1: 30.0, 2: 2.0, 3: 2.4, 4: 25.0, 5: 6.0, 6: 10.0}),
            "2026-12-05")
        marks = {r.number: r.mark for r in new_forecast.runners if r.mark}
        self.assertEqual(marks[2], "◎")
        self.assertEqual(marks[3], "○")

    def test_issued_strength_is_own_market_probability(self):
        # Pure market: each runner's issued strength equals its
        # own inverse-odds share, runner by runner — not merely
        # the same multiset of probabilities reassigned along a
        # hybrid order (the v1 behaviour inside a band).
        odds = {1: 30.0, 2: 2.0, 3: 2.2, 4: 25.0, 5: 6.0, 6: 10.0}
        fc = _forecast({1: 0.05, 2: 0.20, 3: 0.40, 4: 0.05, 5: 0.20, 6: 0.10})
        new_forecast, _ = _market_marks_rebuild(
            fc, _old(odds), "2026-12-06")
        inv = {n: 1.0 / o for n, o in odds.items()}
        total = sum(inv.values())
        for r in new_forecast.runners:
            self.assertAlmostEqual(
                r.strength, inv[r.number] / total, places=5)

    def test_stamp_info_marks_pure_market(self):
        fc = _forecast({n: 0.1 for n in range(1, 7)})
        _, info = _market_marks_rebuild(
            fc, _old({n: 3.0 for n in range(1, 7)}), "2026-12-06")
        self.assertEqual(info["version"], "odds-marks-v2")
        self.assertEqual(info["mode"], "pure-market")
        self.assertNotIn("bandRatio", info)

    def test_forecast_odds_never_qualify(self):
        fc = _forecast({n: 0.1 for n in range(1, 7)})
        out = _market_marks_rebuild(
            fc, _old({n: 3.0 for n in range(1, 7)}, forecast_odds=True),
            "2026-12-05")
        self.assertIsNone(out)

    def test_partial_market_never_qualifies(self):
        fc = _forecast({n: 0.1 for n in range(1, 7)})
        out = _market_marks_rebuild(
            fc, _old({1: 30.0, 2: 2.0, 3: 2.2, 4: 25.0, 5: 6.0}),
            "2026-12-05")
        self.assertIsNone(out)

    def test_consumed_market_odds_preserved_in_info(self):
        # Chain-audit F4 (2026-12-06): the stamp must carry the
        # exact win-odds vector the stage consumed, per runner,
        # so the issued probabilities can be re-derived after
        # the payload's odds rows have been refreshed in place
        # (source + update time alone could not prove which
        # odds were consumed — the 2026-12-06 Saga 1R case).
        odds = {1: 8.0, 2: 2.0, 3: 3.5, 4: 20.0, 5: 5.0, 6: 12.0}
        fc = _forecast({n: 0.1 for n in odds})
        _, info = _market_marks_rebuild(
            fc, _old(odds), "2026-12-05")
        stamped = {e["horseNumber"]: e["winOdds"]
                   for e in info["marketOdds"]}
        self.assertEqual(stamped, odds)
        self.assertEqual(
            [e["horseNumber"] for e in info["marketOdds"]],
            sorted(odds))
        digest = hashlib.sha256(json.dumps(
            info["marketOdds"], separators=(",", ":"),
            sort_keys=True).encode()).hexdigest()
        self.assertEqual(info["marketOddsSha256"], digest)

    def test_engine_probabilities_preserved_in_info(self):
        # The stamp must carry the materials-only vector the
        # stage replaced, verbatim per runner, so the nightly
        # odds-marks shadow can rebuild the plan the engine
        # would have issued (its counterfactual input).
        probs = {1: 0.30, 2: 0.10, 3: 0.25, 4: 0.05, 5: 0.20, 6: 0.10}
        fc = _forecast(probs)
        _, info = _market_marks_rebuild(
            fc, _old({1: 8.0, 2: 2.0, 3: 3.5, 4: 20.0, 5: 5.0, 6: 12.0}),
            "2026-12-05")
        eng = {e["horseNumber"]: e
               for e in info["engineProbabilities"]}
        self.assertEqual(sorted(eng), sorted(probs))
        for n, p in probs.items():
            self.assertAlmostEqual(eng[n]["winProbability"], p,
                                   places=6)
            self.assertAlmostEqual(eng[n]["top3Probability"], p,
                                   places=6)


if __name__ == "__main__":
    unittest.main()
