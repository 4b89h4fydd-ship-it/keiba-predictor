"""Bets page: the published plan's ワイド is shown, the 3連 slot is gone.

2026-12-22 owner report (Nagoya 9R): the bets page showed the
◎'s 複勝 alone.  The published plan (preRaceBet) carried the
ワイド next to it, but raceBetsBox built its sections from the
marks alone and never read preRaceBet — the renderer that does
(renderBets) had no caller.  The same day the owner cut the
bets to 複勝・ワイドだけ (the generator stopped dealing the
3連単, c76a4285), so the app-built 3連複・3連単 夢枠 section
also had to go.

These tests pin the fixed shape of arvexq/ui/static/app.js:
- wideBetLine reads the ワイド combinations out of preRaceBet;
- raceBetsBox renders a ワイド section from it, behind the
  期待値馬 gate like the other non-複勝 sections;
- the racecard banner joins the same line;
- no 3連複・3連単（夢枠・印の馬から）section is built anymore.
"""
from pathlib import Path
import unittest

APP = Path(__file__).resolve().parents[1] / "arvexq/ui/static/app.js"


class BetsPageWideTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = APP.read_text(encoding="utf-8")

    def test_wide_line_reads_the_published_plan(self):
        self.assertIn("function wideBetLine(detail)", self.source)
        self.assertIn("b.kind !== 'ワイド'", self.source)
        self.assertIn("detail.preRaceBet || {}", self.source)

    def test_bets_page_renders_a_wide_section(self):
        box = self.source[self.source.index("function raceBetsBox(detail)"):]
        box = box[:box.index("function renderWin5Bets")]
        self.assertIn("el('h3', 'bets-h', 'ワイド')", box)
        self.assertIn("wideBetLine(detail)", box)

    def test_racecard_banner_carries_the_wide_line(self):
        # Since the 2026-12-22 night fix the banner reads the
        # shared listBetLines helper (which carries the wide
        # line on signal races), so list and card cannot
        # disagree; the helper itself keeps the wide gate.
        self.assertIn(
            "listBetLines(detail, detail.seisenPick, hasSignals)",
            self.source)
        helper = self.source[self.source.index("function listBetLines("):]
        helper = helper[:helper.index("function appendListBetChip")]
        self.assertIn("wideBetLine(detail)", helper)

    def test_no_app_built_trio_section(self):
        self.assertNotIn("3連複・3連単（夢枠・印の馬から）", self.source)
        self.assertNotIn("function comb(n, k)", self.source)


if __name__ == "__main__":
    unittest.main()
