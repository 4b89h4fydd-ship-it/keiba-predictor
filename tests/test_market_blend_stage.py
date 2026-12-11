"""Unit tests for the market-blend stage (odds-marks-v3, 2026-12-11).

The blend (scripts/arvexq_rewrite_publish._market_marks_rebuild
with a blend weight resolved from the committed config by
_market_blend_weight) issues the geometric blend of the market
vector with the materials lane's own win vector on circuits the
validation armed. These tests pin, on synthetic forecasts:

* with no weight (None / config absent / weight 0) the stage is
  exactly odds-marks-v2: pure market strengths, v2 stamp;
* with a weight, the ranking follows the blended vector — a
  runner the model rates far above the market can take ◎;
* the blended stamp records version odds-marks-v3, mode
  market-blend, the weight, and still preserves both source
  vectors (marketOdds with its sha256, engineProbabilities);
* a lane vector with no probability mass falls back to the
  pure market vector for that race;
* the config resolver fails closed: missing file, missing
  circuit or a zero weight all return None, and segment
  "jra_flat" reads the config's "jra" entry.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from rewrite.analysis.forecast import RaceForecast, RunnerForecast
import scripts.arvexq_rewrite_publish as publish
from scripts.arvexq_rewrite_publish import (
    _market_blend_weight, _market_marks_rebuild)


def _forecast(probs: dict[int, float]) -> RaceForecast:
    runners = tuple(
        RunnerForecast(
            number=n, name=f"H{n}", ability_score=None, strength=p,
            pace_adjustment=1.0, pace_reasons=(), p_win=p, p_top2=p,
            p_top3=p, mark="", status="ok")
        for n, p in probs.items())
    return RaceForecast("test-race", 1.0, "uncalibrated", runners, "ok")


def _old(odds: dict[int, float]) -> dict:
    return {
        "horses": [
            {"horseNumber": n, "winOdds": o}
            for n, o in odds.items()],
        "oddsSource": "netkeiba実オッズ",
        "oddsUpdatedAt": "06:42:45",
    }


class MarketBlendStageTests(unittest.TestCase):
    def test_no_weight_is_pure_market(self):
        odds = {1: 8.0, 2: 2.0, 3: 3.5, 4: 20.0, 5: 5.0, 6: 12.0}
        fc = _forecast({1: 0.30, 2: 0.10, 3: 0.25, 4: 0.05,
                        5: 0.20, 6: 0.10})
        new_forecast, info = _market_marks_rebuild(
            fc, _old(odds), "2026-12-11")
        self.assertEqual(info["version"], "odds-marks-v2")
        self.assertEqual(info["mode"], "pure-market")
        self.assertNotIn("blendWeight", info)
        inv = {n: 1.0 / o for n, o in odds.items()}
        total = sum(inv.values())
        for r in new_forecast.runners:
            self.assertAlmostEqual(
                r.strength, inv[r.number] / total, places=5)

    def test_blend_ranking_can_follow_the_model(self):
        # Market's first choice is 2 (2.0), the model's is 3 by a
        # wide margin; at w=0.6 the blend's top pick is 3.
        odds = {1: 30.0, 2: 2.0, 3: 2.4, 4: 25.0, 5: 6.0, 6: 10.0}
        fc = _forecast({1: 0.02, 2: 0.08, 3: 0.70, 4: 0.02,
                        5: 0.08, 6: 0.10})
        new_forecast, info = _market_marks_rebuild(
            fc, _old(odds), "2026-12-11", blend_weight=0.6)
        marks = {r.number: r.mark for r in new_forecast.runners
                 if r.mark}
        self.assertEqual(marks[3], "◎")
        self.assertEqual(info["version"], "odds-marks-v3")
        self.assertEqual(info["mode"], "market-blend")
        self.assertEqual(info["blendWeight"], 0.6)
        self.assertEqual(info["modelBase"], "oddsfree-materials")
        # Both source vectors stay preserved for re-derivation.
        self.assertEqual(
            {e["horseNumber"] for e in info["marketOdds"]},
            set(odds))
        self.assertEqual(
            {e["horseNumber"] for e in info["engineProbabilities"]},
            set(odds))

    def test_blend_strengths_are_the_geometric_pool(self):
        odds = {1: 4.0, 2: 2.0, 3: 8.0}
        probs = {1: 0.10, 2: 0.30, 3: 0.60}
        fc = _forecast(probs)
        new_forecast, _ = _market_marks_rebuild(
            fc, _old(odds), "2026-12-11", blend_weight=0.5)
        inv = {n: 1.0 / o for n, o in odds.items()}
        total = sum(inv.values())
        market = {n: v / total for n, v in inv.items()}
        raw = {n: market[n] ** 0.5 * probs[n] ** 0.5 for n in odds}
        raw_total = sum(raw.values())
        for r in new_forecast.runners:
            self.assertAlmostEqual(
                r.strength, raw[r.number] / raw_total, places=5)

    def test_empty_model_vector_falls_back_to_market(self):
        odds = {1: 4.0, 2: 2.0, 3: 8.0}
        fc = _forecast({1: 0.0, 2: 0.0, 3: 0.0})
        _, info = _market_marks_rebuild(
            fc, _old(odds), "2026-12-11", blend_weight=0.6)
        self.assertEqual(info["mode"], "pure-market")
        self.assertEqual(info["version"], "odds-marks-v2")


class BlendWeightResolverTests(unittest.TestCase):
    def _with_config(self, payload):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            if payload is not None:
                json.dump(payload, fh)
        self._path = Path(path)
        self._orig = publish.MARKET_BLEND_CONFIG
        publish.MARKET_BLEND_CONFIG = self._path
        self.addCleanup(self._restore)

    def _restore(self):
        publish.MARKET_BLEND_CONFIG = self._orig
        self._path.unlink(missing_ok=True)

    def test_armed_circuit_returns_weight(self):
        self._with_config({"version": "market-blend-config-v1",
                           "circuits": {"nar": {"weight": 0.6}}})
        self.assertEqual(_market_blend_weight("nar"), 0.6)
        self.assertIsNone(_market_blend_weight("jra_flat"))

    def test_jra_flat_reads_jra_entry(self):
        self._with_config({"circuits": {"jra": {"weight": 0.25}}})
        self.assertEqual(_market_blend_weight("jra_flat"), 0.25)

    def test_zero_weight_never_arms(self):
        self._with_config({"circuits": {"nar": {"weight": 0}}})
        self.assertIsNone(_market_blend_weight("nar"))

    def test_missing_file_fails_closed(self):
        self._with_config(None)
        self.assertIsNone(_market_blend_weight("nar"))


if __name__ == "__main__":
    unittest.main()
