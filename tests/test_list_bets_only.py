"""Race lists: bet chips only on the rows, marks on the racecard.

2026-12-22 owner order ("レース押したら印、買い目でるように"):
the race list rows stop carrying mark displays and carry the
race's bets instead; the marks （印）, the 全頭診断 and the
full bets open with the race.

The mark displays a list row used to carry were the 期待値馬
badges (the app's own note calls them 印）: beside the 買い /
見送り chip on the venue race list (and embedded in it for a
signal horse that was the 厳選 pick), and under the title on
the category lists （厳選 / 重賞 / 高知ファイナル）.  The
◎○▲△☆注 marks themselves were never on the list rows; they
stay where they were, on the racecard.

These tests pin the fixed shape of arvexq/ui/static/app.js:
- fillAimChip no longer appends signal badges to the row and
  no longer embeds one in the 買い chip;
- the category list no longer calls fillSignalBadges;
- both lists append a bet chip built by listBetLines — the
  racecard banner's own lines (厳選 plan on signal races,
  the ◎'s 複勝 on every race, the plan's ワイド on signal
  races), so list and card can never disagree;
- the racecard keeps its mark column and its 買い目 banner.
"""
from pathlib import Path
import unittest

APP = Path(__file__).resolve().parents[1] / "arvexq/ui/static/app.js"


class ListBetsOnlyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = APP.read_text(encoding="utf-8")

    def _fn(self, name, next_name):
        body = self.source[self.source.index("function " + name + "("):]
        return body[:body.index("function " + next_name + "(")]

    def test_aim_chip_has_no_signal_badges(self):
        body = self._fn("fillAimChip", "renderRaceList")
        self.assertNotIn("signalBadge(", body)
        self.assertNotIn("fillSignalBadges", body)

    def test_category_list_has_no_signal_badges(self):
        body = self._fn("renderPickList", "renderSignalList")
        self.assertNotIn("fillSignalBadges", body)
        self.assertIn("appendListBetChip(sub, r.id)", body)

    def test_bet_chip_mirrors_the_racecard_banner(self):
        body = self._fn("listBetLines", "appendListBetChip")
        self.assertIn("seisenPlanText(pick)", body)
        self.assertIn("honmeiPlace(detail)", body)
        self.assertIn("wideBetLine(detail)", body)
        self.assertIn("detail.result.status === '確定'", body)

    def test_venue_row_appends_the_bet_chip(self):
        body = self._fn("fillAimChip", "renderRaceList")
        self.assertIn("listBetLines(detail, pick, entries.length > 0)", body)
        self.assertIn("'aim-list-chip list-bet'", body)

    def test_racecard_keeps_marks_and_banner(self):
        self.assertIn("tr.appendChild(el('td', 'mark', marks[row.number] || ''))",
                      self.source)
        self.assertIn("el('span', 'aim-bets-label', '買い目')", self.source)


if __name__ == "__main__":
    unittest.main()
