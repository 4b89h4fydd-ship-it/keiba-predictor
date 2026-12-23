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
- the list rows carry no bet chips any more (owner order,
  2026-12-23: the listBetLines helper that joined the line
  onto the rows is gone; the racecard banner itself retired
  on 2026-12-22 night, when the detail page's bets moved
  into the fusion block);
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

    def test_list_rows_carry_no_bet_chips(self):
        # Until 2026-12-23 the shared listBetLines helper put
        # the wide line (and the 複勝 / 厳選 plan lines) on
        # the list rows as chips.  The owner had the chips
        # removed ("レースのチップいらない"): the helper is
        # gone and the wide line lives on the bets page only
        # (see test_bets_page_renders_a_wide_section).
        self.assertNotIn("function listBetLines(", self.source)
        self.assertNotIn("'aim-list-chip list-bet'", self.source)
        self.assertNotIn("aim-bets-label", self.source)

    def test_no_app_built_trio_section(self):
        self.assertNotIn("3連複・3連単（夢枠・印の馬から）", self.source)
        self.assertNotIn("function comb(n, k)", self.source)


if __name__ == "__main__":
    unittest.main()
