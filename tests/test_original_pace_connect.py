"""Pace connection for the netkeiba original (owner 2026-12-13).

Until now build_block computed the four-pillar scenario AFTER the
marks were dealt and used it for display only: positionPoints was
a constant 0.0 and the pace call never reached a mark (the
2026-12-12 高知12R winner was the procedure's own lone
front-runner in a slow pace and got no credit).  These tests pin
the wiring: the scenario's PACE points (not the bias steps, which
stay display-only) enter the probability in log space with
weight pace_weight(), positionPoints carries the amount that
entered the score, score = abilityScore + positionPoints, and a
pace reason is shown.

2026-12-20 (owner design: 展開はネット競馬のやつを見る): the
default weight is 0 again — these pace points are computed from
the horses' own past runs, not from netkeiba, so by default the
scenario is display-only and pace reaches the score through the
netkeiba pace forecast features.  A positive
ARVEXQ_ORIGINAL_PACE_WEIGHT restores the 2026-12-13 wiring per
run; the entering-score test below pins that wiring at 0.25.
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
    return S.copy(), _softmax(S, T), pcts, {}, contrib


def _fake_evaluation(detail, agg, today_bias):
    return {
        "scenario": {"pace": "スロー", "leadCount": 1, "leadHorses": [2]},
        "bias": {"frontBack": "front", "frontBackSource": "history",
                 "innerOuter": None, "innerOuterSource": "history",
                 "todayRaces": 0},
        "horses": [
            {"horseNumber": 1, "positionPoints": -0.7,
             "reasons": [{"step": "bias", "points": -0.7,
                          "label": "前が残る馬場で脚質に合わない"}]},
            {"horseNumber": 2, "positionPoints": 1.7,
             "reasons": [{"step": "pace", "points": 1.0,
                          "label": "スロー想定で先行が有利"},
                         {"step": "bias", "points": 0.7,
                          "label": "前が残る馬場で脚質に合う"}]},
            {"horseNumber": 3, "positionPoints": 0.0, "reasons": []},
            {"horseNumber": 4, "positionPoints": 0.0, "reasons": []},
        ],
    }


def _detail():
    return {"id": RID, "date": "2026-12-13", "track": "高知",
            "surface": "ダート", "distance": 1400,
            "horses": [{"horseNumber": n, "winOdds": 3.0} for n in FIELD]}


def _build():
    fitted = {"model": None, "T": T, "through": "2026-12-12", "races": 300}
    with patch.object(nk, "predict", _fake_predict), \
            patch.object(nk, "with_prev", lambda rid, h: h), \
            patch.object(nk, "material_gate", lambda rid, f, p: []), \
            patch.object(nk.fp, "evaluate_detail", _fake_evaluation), \
            patch.object(nk, "RANK", None):
        return nk.build_block(RID, _detail(), {"horses": {}}, fitted,
                              None, {}, None)


class PaceConnectTest(TestCase):
    def test_pace_points_enter_score_and_probability(self):
        with patch.dict(os.environ,
                        {"ARVEXQ_ORIGINAL_PACE_WEIGHT": "0.25"}):
            blk = _build()
        by_no = {h["horseNumber"]: h for h in blk["horses"]}
        # only the pace step counts: horse 1 has a bias step only,
        # horse 2's +1.7 position total is pace +1.0 / bias +0.7.
        self.assertEqual(by_no[1]["positionPoints"], 0.0)
        self.assertEqual(by_no[2]["positionPoints"], 0.25)
        self.assertEqual(by_no[2]["abilityScore"], round(float(S[1]), 3))
        self.assertEqual(by_no[2]["score"],
                         round(float(S[1]) + 0.25, 3))
        base = _softmax(S, T)
        self.assertGreater(by_no[2]["probability"], round(float(base[1]), 4))
        self.assertAlmostEqual(
            sum(h["probability"] for h in blk["horses"]), 1.0, places=3)
        pace_reasons = [r for r in by_no[2]["reasons"]
                        if r.get("step") == "pace"]
        self.assertEqual(pace_reasons,
                         [{"step": "pace", "points": 0.25,
                           "label": "スロー想定で先行が有利"}])
        self.assertEqual(blk["scenario"]["pace"], "スロー")
        self.assertIn("pace position points x0.25",
                      blk["probabilityMethod"])

    def test_default_weight_is_display_only(self):
        # 2026-12-20: the default pace weight is 0 (see the module
        # docstring); the scenario is carried for display only.
        with patch.dict(os.environ, {}, clear=True):
            blk = _build()
        by_no = {h["horseNumber"]: h for h in blk["horses"]}
        base = _softmax(S, T)
        for i, n in enumerate(FIELD):
            self.assertEqual(by_no[n]["positionPoints"], 0.0)
            self.assertEqual(by_no[n]["probability"],
                             round(float(base[i]), 4))
            self.assertEqual([r for r in by_no[n]["reasons"]
                              if r.get("step") == "pace"], [])
        self.assertNotIn("pace position points",
                         blk["probabilityMethod"])
        # the scenario itself is still carried for display
        self.assertEqual(blk["scenario"]["pace"], "スロー")

    def test_pace_points_helper_ignores_bias_steps(self):
        pts, reasons = nk._pace_points(_fake_evaluation(None, None, None))
        self.assertEqual(pts, {2: 1.0})
        self.assertEqual(len(reasons[2]), 1)
        self.assertEqual(nk._pace_points(None), ({}, {}))
        self.assertEqual(nk._pace_points({}), ({}, {}))

    def test_pace_weight_env(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(nk.pace_weight(), nk.PACE_WEIGHT)
        with patch.dict(os.environ,
                        {"ARVEXQ_ORIGINAL_PACE_WEIGHT": "0.5"}):
            self.assertEqual(nk.pace_weight(), 0.5)
        with patch.dict(os.environ,
                        {"ARVEXQ_ORIGINAL_PACE_WEIGHT": "abc"}):
            self.assertEqual(nk.pace_weight(), nk.PACE_WEIGHT)


if __name__ == "__main__":
    import unittest
    unittest.main()
