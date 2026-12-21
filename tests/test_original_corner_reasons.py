"""Corner-position coverage and rank-model reasons
(2026-12-21 repair, owner "他もちゃんとみなおせや" ->
"直して").

Two findings from the day's audit of the original model:

  * pace_c3 / pace_c4 (3rd / 4th corner positions) reached
    14 of 496 runners — the pace forecast's corner cells
    are almost never collected.  Where the diagram did not
    cover a corner, the horse's own recorded corner
    positions now stand in (pace_corner_hist_map), on the
    same field-fraction scale; the forecast still wins
    where it exists.
  * the per-horse reasons were built from the logistic
    fallback's contributions even on days the LightGBM
    rank model set the probabilities, and six features
    （前走の指数 / 兄弟の勝ち数 / データ分析のコース適性・
    血統・ローテ・枠順） were never cited once in 496
    runners although the rank model splits on all of them.
    The reasons now cite the rank model's own SHAP
    contributions (_rank_contrib) when it is the model
    that dealt the probability.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import arvexq_netkeiba_original as orig


def run(date, corners, field=10):
    return {"date": date, "fieldSize": field,
            "cornerPositions": corners}


DETAIL = {"horses": [
    # three 4-corner runs: c3 positions 4,5,6 / c4 5,6,7
    {"horseNumber": 1, "recentRaces": [
        run("2026-12-01", [2, 3, 4, 5]),
        run("2026-11-20", [3, 4, 5, 6]),
        run("2026-11-05", [2, 4, 6, 7])]},
    # one run only: a position from a single run still
    # stands in (zero runs would carry nothing)
    {"horseNumber": 2, "recentRaces": [
        run("2026-12-01", [1, 1, 1, 1])]},
    # no past runs at all (a debut runner): nothing
    {"horseNumber": 4, "recentRaces": []},
    # two-value runs: the pair IS the 3rd / 4th corners
    # (a short-distance race records only the corners it
    # passes — the values read from the end of the list)
    {"horseNumber": 3, "recentRaces": [
        run("2026-12-01", [5, 6]), run("2026-11-20", [6, 7]),
        run("2026-11-05", [5, 5])]},
]}


class CornerHistTests(TestCase):
    def test_medians_and_minimum_runs(self):
        with patch.object(orig, "_detail", return_value=DETAIL):
            m = orig.pace_corner_hist_map("nar-2026-12-21-佐賀-01")
        self.assertEqual(m[1], {"c3": 0.5, "c4": 0.6})
        self.assertEqual(m[2], {"c3": 0.1, "c4": 0.1})
        self.assertNotIn(4, m)
        # horse 3's two-value runs read from the end:
        # c3 = 5,6,5 -> 0.5; c4 = 6,7,5 -> 0.6
        self.assertEqual(m[3], {"c3": 0.5, "c4": 0.6})

    def test_with_stamps_wires_the_map(self):
        with patch.object(orig, "_detail", return_value=DETAIL), \
                patch.object(orig, "with_prev",
                             side_effect=lambda rid, h: dict(h)), \
                patch.object(orig, "form_top3_map", return_value={}), \
                patch.object(orig, "course_frame_map", return_value={}):
            out = orig.with_stamps("nar-2026-12-21-佐賀-01",
                                   {"1": {}, "2": {}, "3": {},
                                    "4": {}})
        self.assertEqual(out["1"]["_pace_c3_hist"], 0.5)
        self.assertEqual(out["1"]["_pace_c4_hist"], 0.6)
        self.assertNotIn("_pace_c3_hist", out["4"])

    def test_horse_raw_fallback_and_forecast_priority(self):
        f = orig.horse_raw({"_pace_c3_hist": 0.4,
                            "_pace_c4_hist": 0.5}, None)
        self.assertEqual(f["pace_c3"], 0.4)
        self.assertEqual(f["pace_c4"], 0.5)
        f = orig.horse_raw(
            {"pace": {"corner3": {"pct": 0.2}},
             "_pace_c3_hist": 0.4, "_pace_c4_hist": 0.5}, None)
        self.assertEqual(f["pace_c3"], 0.2)
        self.assertEqual(f["pace_c4"], 0.5)


class _FakeBooster:
    """predict(pred_contrib=True) with a fabricated SHAP row:
    ha_blood strongly positive, nk_last strongly negative."""

    def predict(self, X, pred_contrib=False):
        F = len(orig.FEATURE_NAMES)
        out = np.zeros((len(X), 5 * F + 1))
        j = orig.FEATURE_NAMES.index("ha_blood")
        out[:, 5 * j:5 * j + 5] = 0.3
        j = orig.FEATURE_NAMES.index("nk_last")
        out[:, 5 * j:5 * j + 5] = -0.2
        return out


class RankContribTests(TestCase):
    def test_aggregation_and_reason_citation(self):
        field = [1, 2]
        X = np.zeros((2, 5 * len(orig.FEATURE_NAMES) + 3))
        with patch.object(orig, "RANK", {"model": _FakeBooster(),
                                         "T": 1.0, "races": 1}):
            contrib = orig._rank_contrib(X, field)
        self.assertAlmostEqual(contrib[1]["ha_blood"], 1.5)
        self.assertAlmostEqual(contrib[1]["nk_last"], -1.0)
        pcts = {n: {name: 0.9 for name in orig.FEATURE_NAMES}
                for n in field}
        reasons = orig._reasons(1, pcts, {}, contrib, 10)
        labels = [r["label"] for r in reasons]
        self.assertTrue(any("データ分析（血統）" in x
                            for x in labels))
        self.assertTrue(any("タイム指数（前走）" in x
                            and "下位" in x for x in labels))


if __name__ == "__main__":
    import unittest
    unittest.main()
