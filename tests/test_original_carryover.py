"""Carry-over guard for the day's original (2026-12-13).

An emergency gate-off run produced the day's only complete
researched file (every JRA race generated), and a later gate-on
force run - meaning only to refresh the NAR context points -
overwrote it with a partial file that withheld all of JRA again;
the packs rebuilt from it lost the JRA original.  These tests pin
the rule main() now applies at write time: a regeneration can add
and refresh races, never remove them.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import arvexq_netkeiba_original as orig


class TestCarryOverPrevious(TestCase):
    def setUp(self):
        import tempfile
        self.out = Path(tempfile.mkdtemp()) / "2026-12-13.json"

    def _write_prev(self, body):
        self.out.write_text(json.dumps(body), encoding="utf-8")

    def test_withheld_races_are_carried_over(self):
        # the 2026-12-13 shape: previous file complete, the new run
        # withheld the JRA races again for missing keibabook tables
        self._write_prev({
            "date": "2026-12-13",
            "races": {"jra-1": {"v": 1}, "nar-1": {"v": 1}},
            "withheld": {},
        })
        body = {"date": "2026-12-13",
                "races": {"nar-1": {"v": 2}},
                "withheld": {"jra-1": {"missing": ["競馬ブック"]}}}
        out = orig.carry_over_previous(body, self.out)
        self.assertEqual(out["races"]["jra-1"], {"v": 1})
        self.assertEqual(out["withheld"], {})

    def test_fresh_values_win(self):
        self._write_prev({"date": "2026-12-13",
                          "races": {"nar-1": {"v": 1}}, "withheld": {}})
        body = {"date": "2026-12-13",
                "races": {"nar-1": {"v": 2}}, "withheld": {}}
        out = orig.carry_over_previous(body, self.out)
        self.assertEqual(out["races"]["nar-1"], {"v": 2})

    def test_no_previous_file(self):
        body = {"date": "2026-12-13", "races": {}, "withheld": {}}
        self.assertEqual(orig.carry_over_previous(body, self.out), body)

    def test_other_dates_file_is_ignored(self):
        self._write_prev({"date": "2026-12-12",
                          "races": {"jra-1": {"v": 1}}, "withheld": {}})
        body = {"date": "2026-12-13", "races": {}, "withheld": {}}
        out = orig.carry_over_previous(body, self.out)
        self.assertEqual(out["races"], {})
