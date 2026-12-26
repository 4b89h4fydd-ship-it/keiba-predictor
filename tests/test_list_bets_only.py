"""Race lists: no chips on the rows at all.

2026-12-22 the rows carried the race's bet chips (the
listBetLines lines: the 厳選 plan on signal races, the ◎'s
複勝 on every race, the plan's ワイド on signal races) beside
the venue list's 買い / 見送り chip.  The owner had already
said on 2026-12-22 13:47 "一覧はそのまま、レースのチップ
いらない", and repeated it on 2026-12-23 when the chips were
still on the published lists: list rows are the race name
and the post time only, and the bets live on the race page
the row opens.

These tests pin the fixed shape of arvexq/ui/static/app.js:
- neither list builds a bet chip: listBetLines and
  appendListBetChip are gone, and no 'aim-list-chip
  list-bet' / 'pending' / 'steam' / 'keshi' chip is built;
- fillAimChip (the venue row fill) and appendListDataLack
  (the category row fill) append the データ不足 marker
  only — that marker is a separate owner order
  (2026-12-22 night) and stays;
- the racecard dropped its mark column on 2026-12-23 (the
  marks moved into the detail's 印・買い目 tab).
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

    def test_no_bet_chip_helpers_or_chips(self):
        self.assertNotIn("function listBetLines(", self.source)
        self.assertNotIn("function appendListBetChip(", self.source)
        self.assertNotIn("'aim-list-chip list-bet'", self.source)
        self.assertNotIn("'aim-list-chip pending'", self.source)
        self.assertNotIn("'aim-list-chip steam'", self.source)
        self.assertNotIn("'aim-list-chip keshi'", self.source)

    def test_venue_row_is_name_and_time_only(self):
        body = self._fn("renderRaceList", "fillRaceNav")
        self.assertNotIn("aimChip", body)
        self.assertIn("fillAimChip(sub, r.id)", body)

    def test_venue_fill_appends_data_lack_only(self):
        body = self._fn("fillAimChip", "renderRaceList")
        self.assertIn("appendDataLackChip(rowSub, detail, pair[0], pair[1])", body)
        self.assertNotIn("見送り", body)
        self.assertNotIn("listBetLines", body)
        self.assertNotIn("loadSeisenPick", body)
        self.assertNotIn("loadSignals", body)

    def test_category_list_appends_data_lack_only(self):
        body = self._fn("renderPickList", "appendVenueSections")
        self.assertIn("appendListDataLack(sub, r.id)", body)
        self.assertNotIn("appendListBetChip", body)
        fill = self._fn("appendListDataLack", "fillAimChip")
        self.assertIn("appendDataLackChip(sub, detail, pair[0], pair[1])", fill)
        self.assertNotIn("listBetLines", fill)

    def test_racecard_has_no_mark_column(self):
        # Owner order 2026-12-23: the card drops its mark
        # column (the marks live in the 印・買い目 tab).
        self.assertNotIn("el('td', 'mark mark-original', mk)", self.source)
        self.assertNotIn("tr.appendChild(el('td', 'mark', marks[row.number] || ''))",
                         self.source)


if __name__ == "__main__":
    unittest.main()
