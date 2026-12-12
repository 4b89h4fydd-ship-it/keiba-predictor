"""Completeness gate for the day's original (owner 2026-12-13).

The morning gate treated an existing researched file as "done";
the 2026-12-13 03:05 run wrote one with all 35 JRA races withheld
(keibabook not yet collected) and the day stayed without a JRA
original.  These tests pin the rule the gate now uses: a day is
complete only when every race the generator attempts (all but jump
races and banei, which build_day skips by design) is generated -
none withheld, none missing.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import arvexq_original_completeness as oc


def _day(*rows):
    return {"races": [{"id": rid, "surface": surf} for rid, surf in rows]}


DAY = _day(
    ("jra-2026-12-13-中山-11", "ダート"),
    ("jra-2026-12-13-阪神-11", "芝"),
    ("jra-2026-12-13-中山-04", "障害"),          # jump: skipped by design
    ("nar-2026-12-13-帯広-01", "ダート"),          # banei: skipped by design
    ("nar-2026-12-13-高知-12", "ダート"),
)
EXPECTED = ["jra-2026-12-13-中山-11", "jra-2026-12-13-阪神-11",
            "nar-2026-12-13-高知-12"]


class TestExpectedRaces(TestCase):
    def test_skips_jump_and_banei(self):
        self.assertEqual(oc.expected_races(DAY), EXPECTED)


class TestAssess(TestCase):
    def test_complete_day(self):
        res = {"races": {r: {} for r in EXPECTED}, "withheld": {}}
        out = oc.assess(DAY, res)
        self.assertTrue(out["complete"])
        self.assertEqual(out["generated"], 3)
        self.assertEqual(out["withheld"], [])
        self.assertEqual(out["missing"], [])

    def test_withheld_races_make_the_day_partial(self):
        # the 2026-12-13 shape: JRA races present only as withheld
        res = {"races": {"nar-2026-12-13-高知-12": {}},
               "withheld": {"jra-2026-12-13-中山-11": {"missing": ["競馬ブック"]},
                            "jra-2026-12-13-阪神-11": {"missing": ["競馬ブック"]}}}
        out = oc.assess(DAY, res)
        self.assertFalse(out["complete"])
        self.assertEqual(out["withheld"],
                         ["jra-2026-12-13-中山-11", "jra-2026-12-13-阪神-11"])
        self.assertEqual(out["missing"], [])

    def test_missing_race_makes_the_day_partial(self):
        res = {"races": {"nar-2026-12-13-高知-12": {}}, "withheld": {}}
        out = oc.assess(DAY, res)
        self.assertFalse(out["complete"])
        self.assertEqual(out["missing"],
                         ["jra-2026-12-13-中山-11", "jra-2026-12-13-阪神-11"])

    def test_no_file_is_partial(self):
        out = oc.assess(DAY, None)
        self.assertFalse(out["complete"])
        self.assertEqual(out["generated"], 0)
        self.assertEqual(out["missing"], EXPECTED)

    def test_withheld_and_generated_prefers_generated(self):
        res = {"races": {r: {} for r in EXPECTED},
               "withheld": {"jra-2026-12-13-中山-11": {"missing": ["競馬ブック"]}}}
        out = oc.assess(DAY, res)
        self.assertTrue(out["complete"])
        self.assertEqual(out["withheld"], [])


if __name__ == "__main__":
    import unittest
    unittest.main()
