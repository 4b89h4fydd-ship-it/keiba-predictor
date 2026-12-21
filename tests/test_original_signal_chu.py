"""注 is the 期待値馬 mark (owner 2026-12-21, "連動させな意味ない").

Until this change the original's 注 was simply the sixth mark
of the going-adjusted top-3 order, dealt whether or not the
race had anything to do with the validated signals — while the
期待値馬 badges elsewhere in the app come from the signals file
(arvexq_signals_build.py).  The two pointed at different horses.
These tests pin the linked rule (deal_marks / load_signals in
arvexq_netkeiba_original.py):

  * a race with signal horses deals 注 to the one highest in
    the dealing order; it takes 注 ahead of any sequence mark,
    and the ◎○▲△☆ sequence fills in behind it;
  * a race with no signal horse deals no 注 at all;
  * the role travels with the entry, so the app can label the
    mark 単 (win) / 単・紐 (winPlace) like the 期待値馬 badges.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import arvexq_netkeiba_original as orig


def sig(number, role="win"):
    return {"number": number, "name": "テスト", "winOdds": 12.0,
            "role": role}


class TestDealMarks(TestCase):
    def test_no_signals_no_chu(self):
        marks, chu = orig.deal_marks([1, 2, 3, 4, 5, 6, 7], [])
        self.assertIsNone(chu)
        self.assertNotIn("注", marks.values())
        self.assertEqual([marks[n] for n in (1, 2, 3, 4, 5)],
                         ["◎", "○", "▲", "△", "☆"])
        self.assertNotIn(6, marks)

    def test_none_signals_no_chu(self):
        marks, chu = orig.deal_marks([1, 2, 3], None)
        self.assertIsNone(chu)
        self.assertNotIn("注", marks.values())

    def test_signal_horse_takes_chu_and_sequence_fills_in(self):
        # the signal horse stands 3rd in the order: 注 goes to
        # it, and the sequence fills in behind (6 marks in all)
        marks, chu = orig.deal_marks([1, 2, 3, 4, 5, 6, 7], [sig(3)])
        self.assertEqual(chu["number"], 3)
        self.assertEqual(marks[3], "注")
        self.assertEqual([marks[n] for n in (1, 2, 4, 5, 6)],
                         ["◎", "○", "▲", "△", "☆"])
        self.assertEqual(len(marks), 6)

    def test_signal_horse_below_the_sequence_still_gets_chu(self):
        marks, chu = orig.deal_marks([1, 2, 3, 4, 5, 6, 7],
                                     [sig(7, "winPlace")])
        self.assertEqual(chu["number"], 7)
        self.assertEqual(marks[7], "注")
        self.assertEqual(chu["role"], "winPlace")
        self.assertEqual([marks[n] for n in (1, 2, 3, 4, 5)],
                         ["◎", "○", "▲", "△", "☆"])

    def test_multiple_signals_highest_in_order_wins(self):
        marks, chu = orig.deal_marks([5, 3, 9, 1], [sig(9), sig(3)])
        self.assertEqual(chu["number"], 3)
        self.assertEqual(marks[3], "注")
        self.assertNotEqual(marks.get(9), "注")

    def test_signal_horse_not_in_the_field(self):
        marks, chu = orig.deal_marks([1, 2, 3], [sig(9)])
        self.assertIsNone(chu)
        self.assertNotIn("注", marks.values())

    def test_small_field_is_never_padded(self):
        marks, chu = orig.deal_marks([2, 1], [sig(1)])
        self.assertEqual(marks, {2: "◎", 1: "注"})


class TestLoadSignals(TestCase):
    def _with_packs(self, body):
        packs = Path(tempfile.mkdtemp())
        if body is not None:
            (packs / "signals").mkdir()
            (packs / "signals" / "2026-12-21.json").write_text(
                json.dumps(body, ensure_ascii=False), encoding="utf-8")
        old = orig.PACKS
        orig.PACKS = packs
        self.addCleanup(setattr, orig, "PACKS", old)

    def test_reads_the_signals_file(self):
        self._with_packs({
            "date": "2026-12-21",
            "races": {"nar-2026-12-21-水沢-09": [sig(9, "win")]},
        })
        out = orig.load_signals("2026-12-21")
        self.assertEqual(out["nar-2026-12-21-水沢-09"][0]["number"], 9)
        self.assertEqual(out["nar-2026-12-21-水沢-09"][0]["role"], "win")

    def test_missing_file_means_no_signals(self):
        self._with_packs(None)
        self.assertEqual(orig.load_signals("2026-12-21"), {})
