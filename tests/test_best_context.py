"""nk_best context （最高値を出したレースの文脈） — owner-approved
2026-12-13.

The chain pinned here:
  * the collection reads the Past summary's best cell as text
    and keeps where the best was set (nk_best_src);
  * the materials builder locates the best race inside the
    recent-5 window (sign-restored series, positional alignment)
    and records nk_best_context {circuit, track, identified,
    runsAgo, finish, marginSeconds} — circuit alone when the
    race is older than the window;
  * the original model (NAR races only) turns the context of a
    member-#1 nk_best into log-space points: a JRA loss (a
    <=1.0s loss most of all) is credited, a best set in a win
    or inside the same circuit is discounted, an untraced best
    is discounted least.  JRA races are never touched.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import arvexq_netkeiba_original as nk
import arvexq_nk_materials_build as mb
import netkeiba_direct_collect as dc


# ------------------------------------------------------------ collect

class SpeedRunSourceTest(TestCase):
    def test_jra_cell(self):
        src = dc._speed_run_source("東京芝1400 S 86 (-20)")
        self.assertEqual(src, {"track": "東京", "surface": "芝",
                               "distance": 1400, "value": 86})

    def test_nar_cell(self):
        src = dc._speed_run_source("高知ダ1400 H 51 (-12)")
        self.assertEqual(src["track"], "高知")
        self.assertEqual(src["surface"], "ダート")
        self.assertEqual(src["distance"], 1400)
        self.assertEqual(src["value"], 51)

    def test_unreadable_cells(self):
        self.assertIsNone(dc._speed_run_source(""))
        self.assertIsNone(dc._speed_run_source(None))
        self.assertIsNone(dc._speed_run_source("86"))
        self.assertIsNone(dc._speed_run_source("東京芝1400"))

    def test_past_summary_carries_source(self):
        html = """
        <table>
          <tr><th>馬番</th><th>チェック</th><th>馬名</th>
              <th>過去1年最高</th><th colspan="5">近走成績</th>
              <th>5走平均</th></tr>
          <tr><th></th><th></th><th></th><th></th>
              <th>5走前</th><th>4走前</th><th>3走前</th>
              <th>2走前</th><th>前走</th><th></th></tr>
          <tr><td>1</td><td></td><td>テストホース</td>
              <td>中山ダ1800 M 62 (-9)</td>
              <td></td><td></td><td></td><td></td><td></td>
              <td>40</td></tr>
          <tr><td>2</td><td></td><td>ベツバ</td>
              <td>-</td>
              <td></td><td></td><td></td><td></td><td></td>
              <td></td></tr>
        </table>"""
        out = dc.parse_speed_past_summary(html)
        self.assertIsNotNone(out)
        entry = out["1"]
        self.assertEqual(entry["nk_best"], 62)
        self.assertEqual(entry["nk_avg5"], 40)
        self.assertEqual(entry["nk_best_src"]["track"], "中山")
        self.assertEqual(entry["nk_best_src"]["value"], 62)

    def test_past_summary_with_hidden_sort_spans(self):
        # Production cells carry a Sort_Function_Data_Hidden
        # span (sort key = value + 1000) ahead of the visible
        # text; the best cell is prose ("東京芝1400 S 86 (-20)").
        # The source must survive that shape — this is the page
        # shape the 2026-12-13 production investigation checked
        # the capture against.
        hid = '<span class="Sort_Function_Data_Hidden">{}</span>'
        html = f"""
        <table class="SpeedIndex_Table Past">
          <tr><th>馬番</th><th>チェック</th><th>馬名</th>
              <th>過去1年最高</th><th colspan="5">近走成績</th>
              <th>5走平均</th></tr>
          <tr><th></th><th></th><th></th><th></th>
              <th>5走前</th><th>4走前</th><th>3走前</th>
              <th>2走前</th><th>前走</th><th></th></tr>
          <tr><td>1</td><td></td><td>テストホース</td>
              <td>{hid.format(1086)}東京芝1400 S 86 (-20)</td>
              <td>{hid.format(1018)}高知ダ1400 H 18 (-5)</td>
              <td></td><td></td><td></td><td></td>
              <td>{hid.format(1040)}40</td></tr>
          <tr><td>2</td><td></td><td>ベツバ</td>
              <td>{hid.format(1062)}中山ダ1800 M 62 (-9)</td>
              <td></td><td></td><td></td><td></td><td></td>
              <td>{hid.format(1035)}35</td></tr>
        </table>"""
        out = dc.parse_speed_past_summary(html)
        self.assertIsNotNone(out)
        entry = out["1"]
        self.assertEqual(entry["nk_best"], 86)
        self.assertEqual(entry["nk_avg5"], 40)
        self.assertEqual(entry["nk_best_src"],
                         {"track": "東京", "surface": "芝",
                          "distance": 1400, "value": 86})


class BestSrcZeroCoverageTest(TestCase):
    def test_zero_best_src_with_speed_present_is_named(self):
        # Speed indices reached the build but no nk_best_src:
        # the zero is explained on the record (named, with the
        # reason), not silently passed and not a false alarm.
        explained, unexplained = mb._classify_zero_coverage(
            ["nkBestSrc"], jra_present=False, odds_snapshots=0,
            stable_unpublished_only=False, best_src_supplied=False)
        self.assertIn("nkBestSrc", explained)
        self.assertEqual(unexplained, [])


# ------------------------------------------------------------ builder

class RestoreSignsTest(TestCase):
    def test_restores_from_avg5(self):
        out = mb._restore_recent_signs([51, 71, 3, 8, 74], -38.2)
        self.assertEqual(out, [-51, -71, -3, 8, -74])

    def test_impossible_average_is_none(self):
        self.assertIsNone(mb._restore_recent_signs([51, 71], 100.0))
        self.assertIsNone(mb._restore_recent_signs([51, 71], None))
        self.assertIsNone(mb._restore_recent_signs([], 0.0))


def _run(date, track, finish=None, margin=None, **kw):
    r = {"date": date, "track": track, "distance": 1400,
         "timeSeconds": 90.0}
    if finish is not None:
        r["finish"] = finish
    if margin is not None:
        r["marginText"] = margin
    r.update(kw)
    return r


class BestContextTest(TestCase):
    def test_identified_jra_close_loss(self):
        # restored series [-51,-71,-3,8,-74]; the best (8) is the
        # second-newest run, at 東京, lost by 0.0s.
        speed = {"nk_best": 8, "nk_avg5": -38.2,
                 "nk_recent5": [51, 71, 3, 8, 74],
                 "nk_best_src": {"track": "東京", "surface": "芝",
                                 "distance": 1400, "value": 8}}
        runs = [_run("2026-11-20", "高知", 5, "1.9"),
                _run("2026-11-01", "東京", 2, "0.0"),
                _run("2026-10-10", "高知", 7, "2.4")]
        ctx = mb._best_context(speed, runs)
        self.assertEqual(ctx["circuit"], "jra")
        self.assertTrue(ctx["identified"])
        self.assertEqual(ctx["runsAgo"], 2)
        self.assertEqual(ctx["finish"], 2)
        self.assertEqual(ctx["marginSeconds"], 0.0)

    def test_source_only_when_best_is_older_than_window(self):
        speed = {"nk_best": 56, "nk_avg5": -38.2,
                 "nk_recent5": [51, 71, 3, 8, 74],
                 "nk_best_src": {"track": "中山", "surface": "芝",
                                 "distance": 1800, "value": 56}}
        ctx = mb._best_context(speed, [_run("2026-11-20", "高知")])
        self.assertEqual(ctx["circuit"], "jra")
        self.assertFalse(ctx["identified"])
        self.assertIsNone(ctx["finish"])

    def test_source_value_mismatch_is_ignored(self):
        speed = {"nk_best": 56, "nk_avg5": -38.2,
                 "nk_recent5": [51, 71, 3, 8, 74],
                 "nk_best_src": {"track": "中山", "value": 40}}
        self.assertIsNone(mb._best_context(speed, []))

    def test_track_contradiction_is_not_guessed(self):
        # best value sits on the newest run, but that run is at
        # 高知 while the source cell says 東京: no identification.
        speed = {"nk_best": 74, "nk_avg5": -38.2,
                 "nk_recent5": [51, 71, 3, 8, 74],
                 "nk_best_src": {"track": "東京", "value": 74}}
        runs = [_run("2026-11-20", "高知", 1)]
        ctx = mb._best_context(speed, runs)
        self.assertFalse(ctx["identified"])
        self.assertEqual(ctx["circuit"], "jra")

    def test_same_circuit(self):
        speed = {"nk_best": 30, "nk_avg5": 10.0,
                 "nk_recent5": [10, 30, 20, 5, 15],
                 "nk_best_src": {"track": "高知", "value": 30}}
        runs = [_run("2026-11-20", "高知", 4, "1.2"),
                _run("2026-11-05", "高知", 3, "0.8"),
                _run("2026-10-20", "高知", 2, "0.5"),
                _run("2026-10-01", "高知", 6, "2.0")]
        ctx = mb._best_context(speed, runs)
        self.assertEqual(ctx["circuit"], "nar")
        self.assertTrue(ctx["identified"])
        self.assertEqual(ctx["runsAgo"], 4)

    def test_build_wiring(self):
        aq = "nar-2026-12-13-高知-01"
        nk_id = "202612130101"
        speed_index = {"races": {nk_id: {"horses": {"1": {
            "name": "テスト", "nk_best": 8, "nk_avg5": -38.2,
            "nk_dist": None, "nk_course": None,
            "nk_recent": [3, 8, 74], "nk_recent5": [51, 71, 3, 8, 74],
            "nk_best_src": {"track": "東京", "surface": "芝",
                            "distance": 1400, "value": 8}}}}}}
        detail = {"id": aq, "track": "高知", "surface": "ダート",
                  "distance": 1400,
                  "horses": [{"horseNumber": 1, "name": "テスト",
                              "allPastRuns": [
                                  _run("2026-11-20", "高知", 5,
                                       "1.9"),
                                  _run("2026-11-01", "東京", 2,
                                       "0.0")],
                              "recentRaces": []}]}
        out = mb.build("2026-12-13", speed_index, {},
                       {"targets": [{"netkeiba_race_id": nk_id,
                                     "arvexq_race_id": aq}]},
                       race_details={aq: detail})
        horse = out["races"][aq]["horses"]["1"]
        self.assertEqual(horse["nk_best_src"]["track"], "東京")
        ctx = horse["nk_best_context"]
        self.assertEqual(ctx["circuit"], "jra")
        self.assertEqual(ctx["runsAgo"], 2)
        self.assertEqual(out["version"], "nk-materials-v15")
        self.assertGreaterEqual(out["fieldCoverage"]["nkBestContext"], 1)


# ------------------------------------------------------------ model

class BestContextPointsTest(TestCase):
    def _points(self, mats, raws, detail=None):
        return nk._best_context_points(detail or {}, mats,
                                       sorted(raws), raws)

    def test_categories(self):
        raws = {1: {"nk_best": 40}, 2: {"nk_best": 60},
                3: {"nk_best": 60}, 4: {"nk_best": 60},
                5: {"nk_best": 60}}
        mats = {
            "2": {"nk_best_context": {
                "circuit": "jra", "track": "東京",
                "identified": True, "runsAgo": 1, "finish": 2,
                "marginSeconds": 0.4}},
            "3": {"nk_best_context": {
                "circuit": "nar", "track": "高知",
                "identified": True, "runsAgo": 2, "finish": 3,
                "marginSeconds": 1.2}},
            # horse 4: no context on record at all
            "5": {"nk_best_context": {
                "circuit": "jra", "track": "中山",
                "identified": True, "runsAgo": 1, "finish": 4,
                "marginSeconds": 0.4}},
        }
        pts, reasons = self._points(mats, raws)
        self.assertNotIn(1, pts)  # not a member-#1 best
        # 2nd in the JRA best race: placed, no credit (2026-12-13
        # revision — the signal is in 4th-or-worse finishes).
        self.assertEqual(pts[2], nk.BESTCTX_JRA_PLACED)
        self.assertEqual(pts[3], nk.BESTCTX_SAME)
        self.assertEqual(pts[4], nk.BESTCTX_UNKNOWN)
        self.assertEqual(pts[5], nk.BESTCTX_CLOSE)
        self.assertIn("惜敗", reasons[5][0]["label"])

    def test_placed_close_loss_gets_no_credit(self):
        # Even a 3rd by 0.2s in the JRA best race earns nothing:
        # the 2nd-3rd group measured O/E 0.93 / ROI 40% (n=19).
        raws = {1: {"nk_best": 60}}
        mats = {"1": {"nk_best_context": {
            "circuit": "jra", "identified": True, "runsAgo": 1,
            "finish": 3, "marginSeconds": 0.2}}}
        pts, _ = self._points(mats, raws)
        self.assertEqual(pts[1], 0.0)

    def test_won_and_plain_loss(self):
        raws = {1: {"nk_best": 60}, 2: {"nk_best": 60}}
        mats = {
            "1": {"nk_best_context": {
                "circuit": "jra", "identified": True, "runsAgo": 1,
                "finish": 1, "marginSeconds": None}},
            "2": {"nk_best_context": {
                "circuit": "jra", "identified": True, "runsAgo": 3,
                "finish": 5, "marginSeconds": 2.3}},
        }
        pts, _ = self._points(mats, raws)
        self.assertEqual(pts[1], nk.BESTCTX_WON)
        self.assertEqual(pts[2], nk.BESTCTX_JRA_LOSS)

    def test_finish_and_margin_completion(self):
        # materials name the race (runsAgo 1, at 東京) but carry
        # neither finish nor margin: the detail's past run fills
        # the finish, the settled-pack lookup fills the margin.
        raws = {1: {"nk_best": 60}}
        mats = {"1": {"nk_best_context": {
            "circuit": "jra", "track": "東京", "identified": True,
            "runsAgo": 1, "finish": None, "marginSeconds": None}}}
        detail = {"horses": [{
            "horseNumber": 1, "name": "テスト",
            "allPastRuns": [{"date": "2026-11-01", "track": "東京",
                             "distance": 1400, "finish": 4,
                             "timeSeconds": 85.0}],
            "recentRaces": []}]}
        with patch.object(nk, "_best_margin_from_results",
                          return_value=0.7) as mock_margin:
            pts, reasons = self._points(mats, raws, detail)
        self.assertEqual(pts[1], nk.BESTCTX_CLOSE)
        mock_margin.assert_called_once()

    def test_weight_env(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(nk.bestctx_weight(), 1.0)
        with patch.dict(os.environ,
                        {"ARVEXQ_ORIGINAL_BESTCTX_WEIGHT": "0"}):
            self.assertEqual(nk.bestctx_weight(), 0.0)
        with patch.dict(os.environ,
                        {"ARVEXQ_ORIGINAL_BESTCTX_WEIGHT": "abc"}):
            self.assertEqual(nk.bestctx_weight(), 1.0)


RID = "nar-2026-12-13-高知-12"
FIELD = [1, 2, 3, 4]
S = np.array([0.4, 0.3, 0.2, 0.1])
T = 1.2


def _softmax(s, t):
    z = np.exp((s - s.max()) / t)
    return z / z.sum()


def _fake_predict(fitted, horses, field, distance):
    pcts = {n: {} for n in field}
    contrib = {n: {} for n in field}
    raws = {1: {"nk_best": 40}, 2: {"nk_best": 60},
            3: {"nk_best": 55}, 4: {"nk_best": 50}}
    return S.copy(), _softmax(S, T), pcts, raws, contrib


def _detail(rid=RID):
    return {"id": rid, "date": "2026-12-13", "track": "高知",
            "surface": "ダート", "distance": 1400,
            "horses": [{"horseNumber": n, "winOdds": 3.0}
                       for n in FIELD]}


def _build(rid=RID, mat_race=None):
    fitted = {"model": None, "T": T, "through": "2026-12-12",
              "races": 300}
    with patch.object(nk, "predict", _fake_predict), \
            patch.object(nk, "with_prev", lambda rid_, h: h), \
            patch.object(nk, "material_gate", lambda rid_, f, p: []), \
            patch.object(nk.fp, "evaluate_detail",
                         lambda *a, **k: {}), \
            patch.object(nk, "RANK", None):
        return nk.build_block(rid, _detail(rid),
                              mat_race or {"horses": {}}, fitted,
                              None, {}, None)


_MAT = {"horses": {"2": {"nk_best_context": {
    "circuit": "jra", "track": "東京", "identified": True,
    "runsAgo": 1, "finish": 4, "marginSeconds": 0.4}}}}


class BestContextBuildTest(TestCase):
    def test_overlay_enters_probability_and_score(self):
        blk = _build(mat_race=_MAT)
        by_no = {h["horseNumber"]: h for h in blk["horses"]}
        self.assertEqual(by_no[2]["bestContextPoints"],
                         nk.BESTCTX_CLOSE)
        self.assertEqual(by_no[2]["score"],
                         round(float(S[1]) + nk.BESTCTX_CLOSE, 3))
        base = _softmax(S, T)
        self.assertGreater(by_no[2]["probability"],
                           round(float(base[1]), 4))
        self.assertAlmostEqual(
            sum(h["probability"] for h in blk["horses"]), 1.0,
            places=3)
        ctx_reasons = [r for r in by_no[2]["reasons"]
                       if "惜敗" in (r.get("label") or "")]
        self.assertEqual(len(ctx_reasons), 1)
        self.assertIn("nk_best context points", blk["probabilityMethod"])

    def test_jra_race_is_never_touched(self):
        blk = _build(rid="jra-2026-12-13-阪神-11", mat_race=_MAT)
        for h in blk["horses"]:
            self.assertEqual(h["bestContextPoints"], 0.0)
        self.assertNotIn("nk_best context points",
                         blk["probabilityMethod"])

    def test_weight_zero_disables(self):
        with patch.dict(os.environ,
                        {"ARVEXQ_ORIGINAL_BESTCTX_WEIGHT": "0"}):
            blk = _build(mat_race=_MAT)
        by_no = {h["horseNumber"]: h for h in blk["horses"]}
        base = _softmax(S, T)
        for i, n in enumerate(FIELD):
            self.assertEqual(by_no[n]["bestContextPoints"], 0.0)
            self.assertEqual(by_no[n]["probability"],
                             round(float(base[i]), 4))


if __name__ == "__main__":
    import unittest
    unittest.main()
