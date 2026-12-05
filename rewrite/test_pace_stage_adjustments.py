"""Stage-adjustment regressions for the pace forecast.

Covers the 2026-12-06 rework (user report: 「展開予想が甘すぎる」):
the start / corner3 / corner4 orders read the style profile
shifted by the rider's shrunk early-position residual (frozen
stats table, passed in by the caller) plus the NAR-only
post-position term, while the front set, the pace label, the
formation straight and the anchored goal keep the raw profile.

Fixtures reuse rewrite/test_analysis.py: SUMMARY is a NAR dirt
race at Nagoya, past runs carry 10-horse fields.
"""
import json
import os
import tempfile
import unittest

from rewrite.analysis.pace import (
    forecast_pace, load_jockey_stats, profile_weights_for_circuit,
    style_profile)
from rewrite.test_analysis import (
    CLOSER_RUNS, FRONT_RUNS, MID_RUNS, horse, race_with)


def _race():
    return race_with([
        horse(1, FRONT_RUNS, jockey="前騎手"),
        horse(2, MID_RUNS, jockey="対象騎手"),
        horse(3, CLOSER_RUNS, jockey="後騎手"),
        horse(4, MID_RUNS, jockey="並騎手"),
        horse(5, FRONT_RUNS, jockey="前騎手"),
    ])


def _profiles(race):
    weights = profile_weights_for_circuit(race.circuit)
    return {r.number: style_profile(
        r, surface="ダート", distance=1500, weights=weights)
        for r in race.active_runners}


class StageAdjustmentTests(unittest.TestCase):
    def test_no_stats_keeps_nar_draw_only(self):
        # With no stats table the only shift is the NAR draw
        # term: start + (-0.04) * ((number - 1) / (field - 1) - 0.5).
        race = _race()
        pace = forecast_pace(race)
        profs = _profiles(race)
        start = dict(pace.stages["start"].order)
        for number, prof in profs.items():
            expected = prof.start_ratio \
                - 0.04 * ((number - 1) / (5 - 1) - 0.5)
            self.assertAlmostEqual(start[number], round(expected, 3),
                                   places=3)

    def test_forward_rider_shifts_all_three_early_stages(self):
        race = _race()
        base = forecast_pace(race)
        # shrunk residual: -8.0 / (80 + 20) = -0.08 (forward).
        stats = {"対象騎手": (-8.0, 80)}
        adj = forecast_pace(race, jockey_stats=stats)
        for stage in ("start", "corner3", "corner4"):
            before = dict(base.stages[stage].order)
            after = dict(adj.stages[stage].order)
            self.assertAlmostEqual(before[2] - after[2], 0.08,
                                   places=3)
            # an unrelated rider's horse does not move
            self.assertAlmostEqual(before[4], after[4], places=3)

    def test_goal_straight_front_and_label_are_untouched(self):
        race = _race()
        base = forecast_pace(race)
        adj = forecast_pace(race, jockey_stats={"対象騎手": (-8.0, 80)})
        self.assertEqual(base.stages["goal"].order,
                         adj.stages["goal"].order)
        self.assertEqual(base.stages["straight"].order,
                         adj.stages["straight"].order)
        self.assertEqual(base.front_runners, adj.front_runners)
        self.assertEqual(base.pace_label, adj.pace_label)
        self.assertEqual(base.pace_pressure, adj.pace_pressure)
        for name in ("normal", "fast", "slow"):
            self.assertEqual(base.scenarios[name]["goal_order"].order,
                             adj.scenarios[name]["goal_order"].order)

    def test_unknown_rider_gets_no_rider_term(self):
        race = _race()
        base = forecast_pace(race)
        adj = forecast_pace(race, jockey_stats={"別人": (-8.0, 80)})
        for stage in ("start", "corner3", "corner4"):
            self.assertEqual(base.stages[stage].order,
                             adj.stages[stage].order)


class JockeyStatsLoaderTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "stats.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"version": "pace-jockey-stats-v1",
                           "jockeys": {"騎手A": [-1.5, 30]}},
                          fh, ensure_ascii=False)
            self.assertEqual(load_jockey_stats(path),
                             {"騎手A": (-1.5, 30)})

    def test_missing_and_malformed_return_none(self):
        self.assertIsNone(load_jockey_stats("/nonexistent/x.json"))
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "bad.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            self.assertIsNone(load_jockey_stats(path))


if __name__ == "__main__":
    unittest.main()
