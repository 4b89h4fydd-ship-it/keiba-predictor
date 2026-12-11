"""Unit tests for the keibabook materials wiring (2026-12-11).

Pins:
* kb_materials turns one horse's collection entry (training
  rows + card) into the numeric candidate signals, with the
  collector's own mark points;
* a missing collection file / race / horse yields all-None —
  never an estimate;
* the lanes' kb_coverage reports the covered share of the
  field, or None when the collection reached no runner;
* the kb signals sit in both lanes' drop sets, so the fitted
  feature vector is unchanged by their presence.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from arvexq.prediction import kb_materials
from arvexq.prediction.oddsfree_jra import (
    JRA_DROP, SIGNALS as JRA_SIGNALS, kb_coverage as jra_kb_coverage)
from arvexq.prediction.oddsfree_nar import (
    NAR_DROP, SIGNALS as NAR_SIGNALS, kb_coverage as nar_kb_coverage)


def _entry():
    return {
        "arrow": "↗",
        "rows": [
            {"kind": "time", "mark": "○"},
            {"kind": "oikiri", "mark": "▲"},
            {"kind": "awase", "text": "併せ"},
        ],
        "card": {
            "marks": {"記者A": "◎", "記者B": "△"},
            "danwaMark": "○",
            "danwa": "○状態は上向き",
            "cpuPage": {"rating": 72.5},
        },
    }


class KbSignalsTests(unittest.TestCase):
    def test_signals_from_entry(self):
        sig = kb_materials.kb_signals(_entry())
        self.assertEqual(sig["kb_train_mark"], 4.0)   # best of ○/▲
        self.assertEqual(sig["kb_arrow"], 1.0)        # ↗
        self.assertEqual(sig["kb_danwa"], 4.0)        # ○
        self.assertEqual(sig["kb_press"], 7.0)        # ◎5 + △2
        self.assertEqual(sig["kb_cpu_rating"], 72.5)

    def test_missing_entry_is_all_none(self):
        for entry in (None, {}, {"rows": [], "card": {}}):
            sig = kb_materials.kb_signals(entry)
            self.assertTrue(
                all(v is None for v in sig.values()), entry)

    def test_race_horses_merge_and_day_load(self):
        day = {"races": {"nar-2026-12-11-園田-01": {
            "kbId": "1",
            "horses": {"1": {"arrow": "→", "rows": [
                {"kind": "time", "mark": "◎"}]}},
            "card": {"1": {"marks": {}, "danwaMark": "▲"}}}}}
        with tempfile.TemporaryDirectory() as td:
            date_dir = os.path.join(td, "2026-12-11")
            os.makedirs(date_dir)
            with open(os.path.join(date_dir, "training.json"),
                      "w", encoding="utf-8") as fh:
                json.dump(day, fh, ensure_ascii=False)
            races = kb_materials.load_kb_day("2026-12-11", base=td)
            self.assertEqual(
                kb_materials.load_kb_day("2026-12-12", base=td), {})
        horses = kb_materials.kb_race_horses(
            races, "nar-2026-12-11-園田-01")
        sig = kb_materials.kb_signals(horses[1])
        self.assertEqual(sig["kb_train_mark"], 5.0)
        self.assertEqual(sig["kb_arrow"], 0.0)
        self.assertEqual(sig["kb_danwa"], 3.0)


class KbCoverageTests(unittest.TestCase):
    def test_coverage_share_and_none(self):
        record = {"field": [1, 2, 3, 4], "signals": {
            "1": {"kb_train_mark": 4.0},
            "2": {"kb_train_mark": None},
            "3": {"kb_train_mark": 5.0},
            "4": {}}}
        self.assertEqual(nar_kb_coverage(record, [1, 2, 3, 4]), 0.5)
        self.assertEqual(jra_kb_coverage(record, [1, 2, 3, 4]), 0.5)
        bare = {"field": [1, 2],
                "signals": {"1": {}, "2": {"press_all": 3}}}
        self.assertIsNone(nar_kb_coverage(bare, [1, 2]))
        self.assertIsNone(jra_kb_coverage(bare, [1, 2]))

    def test_kb_signals_are_candidates_only(self):
        for name in ("kb_train_mark", "kb_arrow", "kb_danwa",
                     "kb_press"):
            self.assertIn(name, NAR_SIGNALS)
            self.assertIn(name, NAR_DROP)
            self.assertIn(name, JRA_SIGNALS)
            self.assertIn(name, JRA_DROP)
        self.assertIn("kb_cpu_rating", JRA_SIGNALS)
        self.assertIn("kb_cpu_rating", JRA_DROP)


if __name__ == "__main__":
    unittest.main()
