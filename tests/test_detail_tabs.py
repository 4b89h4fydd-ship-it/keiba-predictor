"""Race detail: two tabs （出走表 / 印・買い目）, slim card.

2026-12-23 owner orders (with screenshots, corrected the same
night): the detail page carries exactly two tabs — 出走表 and
印・買い目 (marks and bets together, not split) — the 全頭診断
tag is removed, and the card itself loses the mark column, the
勝率 column and the per-horse direction record line under the
name, while keeping 馬番 / 馬名 (larger) / オッズ・人気.

Also pinned: the live-odds overlay applies to settled races, so
the official final odds replace the pack's frozen odds.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "arvexq/ui/static/app.js"
CSS = ROOT / "arvexq/ui/static/styles.css"


class DetailTabsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = APP.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")

    def _fn(self, name, next_name):
        start = self.source.index("function " + name)
        end = self.source.index("function " + next_name, start)
        return self.source[start:end]

    def test_two_tabs_only(self):
        body = self._fn("renderRace", "diagnosisBlock")
        self.assertIn("'race-tab active', '出走表'", body)
        self.assertIn("'race-tab', '印・買い目'", body)
        self.assertIn("fusionPanel.appendChild(fusionBox(detail, pair[0], strict))", body)
        self.assertIn("cardPanel.appendChild(cardBox)", body)

    def test_no_shindan_tag(self):
        body = self._fn("renderRace", "diagnosisBlock")
        self.assertNotIn("dgChip", body)
        self.assertNotIn("'bet-chip', '全頭診断'", body)

    def test_card_columns(self):
        body = self._fn("renderRace", "diagnosisBlock")
        self.assertIn("['col-number', 'col-name', 'col-oddspop']", body)
        self.assertIn("headTh('oddspop', 'オッズ・人気', 'odds', true)", body)
        self.assertNotIn("'winprob'", body)
        self.assertNotIn("mark mark-original", body)
        self.assertNotIn("hdir", body)
        self.assertNotIn("directionLine(horseByNo[row.number], dirToday)", body)

    def test_horse_name_enlarged(self):
        self.assertIn("td.name .hname{font-weight:600;font-size:20px", self.css)
        self.assertIn(".race-tab.active", self.css)

    def test_detail_loads_marks_for_the_races_own_date(self):
        body = self._fn("renderRace", "diagnosisBlock")
        self.assertIn("loadClaudeMarks(detail.date)", body)
        self.assertIn("loadScope(detail.date)", body)

    def test_live_odds_overlay_applies_after_settling(self):
        body = self._fn("overlayLiveOdds", "oddsTimeLabel")
        self.assertNotIn("if (detail.result && detail.result.status === '確定') return null;", body)


if __name__ == "__main__":
    unittest.main()
