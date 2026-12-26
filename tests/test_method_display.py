"""Race detail: the method 3-tab display (2026-12-26).

Owner-approved shape (mock iterated and approved the same night):
when the day's method file (api-static/method/<date>.json, built
from the researched diagnoses of the スーパープレミアム版
procedure) carries a race, the detail swaps to three tabs —
出走表・診断 (marks strip on top, then every runner with a
frame-coloured number chip, its mark, the win-percentage red
badge, its diagnosis and a 逆材料 line) / 展開予想 (the
formation diagram plus the pace call) / 買い目 (的中率重視 and
配当重視 boxes only).  A race with no method entry keeps the
existing two-tab detail untouched.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "arvexq/ui/static/app.js"
CSS = ROOT / "arvexq/ui/static/styles.css"


class MethodDisplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = APP.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")

    def _fn(self, name, next_name):
        start = self.source.index("function " + name)
        end = self.source.index("function " + next_name, start)
        return self.source[start:end]

    def test_method_url_and_loader(self):
        self.assertIn("api-static/method/", self.source)
        self.assertIn("function loadMethod(dateOverride)", self.source)
        self.assertIn("function methodEntry(method, id)", self.source)
        self.assertIn("loadMethod(detail.date)", self.source)

    def test_three_tabs(self):
        body = self._fn("installMethodDetail", "renderMessage")
        self.assertIn("'race-tab active', '出走表・診断'", body)
        self.assertIn("'race-tab', '展開予想'", body)
        self.assertIn("'race-tab', '買い目'", body)

    def test_fallback_kept(self):
        body = self._fn("renderRace", "diagnosisBlock")
        self.assertIn("'race-tab active', '出走表'", body)
        self.assertIn("'race-tab', '印・買い目'", body)
        self.assertIn("if (!entry) return;", body)

    def test_card_shape(self):
        body = self._fn("methodCardPanel", "methodPaceSvg")
        self.assertIn("method-marks", body)
        self.assertIn("method-num waku", body)
        self.assertIn("method-win-badge", body)
        self.assertIn("逆材料：", body)

    def test_pace_diagram(self):
        body = self._fn("methodPaceSvg", "methodPacePanel")
        self.assertIn("ゴール →", body)
        self.assertIn("'後ろ'", body)
        self.assertIn("'真ん中'", body)
        self.assertIn("'前'", body)

    def test_bets_two_boxes(self):
        body = self._fn("methodBetsPanel", "installMethodDetail")
        self.assertIn("'的中率重視'", body)
        self.assertIn("'配当重視'", body)
        self.assertIn("'届いた馬なし'", body)

    def test_bets_axis_group_format(self):
        # Owner's standing bet notation (2026-12-26): axis first,
        # partners dot-joined behind a hyphen (ワイド 2-5.6.9);
        # 3連複 nagashi collapses the same way and is rendered
        # (before this change the app drew win/wide only).
        body = self._fn("methodBetsPanel", "installMethodDetail")
        self.assertIn("methodPairGroup(hit.wide)", body)
        self.assertIn("methodPairGroup(val.wide)", body)
        self.assertIn("methodTrioLine(val.trio)", body)
        pairs = self._fn("methodPairGroup", "methodTrioLine")
        self.assertIn("partners.join('.')", pairs)
        trio = self._fn("methodTrioLine", "methodBetsPanel")
        self.assertIn("'3連複 '", trio)
        self.assertIn("'3連複（ボックス） '", trio)

    def test_list_chip_follows_method_entry(self):
        # 案B (owner decision, 2026-12-26): a race the day's
        # method file carries counts as complete on the list
        # too — the chip judges by the same methodEntry the
        # detail swap uses, so model-exempt races （新馬戦・障害）,
        # which carry no 自前印， lose the データ不足 chip.
        # Races without a method entry are judged by the
        # researched marks alone (owner decision 2026-12-26,
        # second form: they are the only marks the detail
        # shows).
        body = self._fn("appendDataLackChip", "minutesToOff")
        self.assertIn("methodEntry(method, detail && detail.id)", body)
        self.assertIn("researchedMarksComplete(detail, claudeMarks)", body)
        for caller in ("appendListDataLack", "fillAimChip"):
            start = self.source.index("function " + caller)
            chunk = self.source[start:start + 600]
            self.assertIn("loadMethod()", chunk)
            self.assertIn("pair[1]", chunk)

    def test_styles(self):
        self.assertIn(".method-win-badge", self.css)
        self.assertIn("background:#dc2626", self.css)
        self.assertIn(".method-num.waku3", self.css)
        self.assertIn(".method-bet-box", self.css)

    def test_jushoshiki_candidate_form(self):
        # The WIN5 / triple candidate lists in the form the
        # owner settled on the night of 2026-12-26: frame chip,
        # name, the own win percentage as the red badge, the
        # win odds and the role tag, all from the file's
        # methodCandidates (the pool the method plan was
        # narrowed from); the narrowed totals carry the
        # combined probability next to points and amount.
        row = self._fn("methodCandidateRow", "methodCandidatesBox")
        self.assertIn("'method-num waku' + frame", row)
        self.assertIn("'method-win-badge'", row)
        self.assertIn("formatProb(c.winProbability)", row)
        self.assertIn("'jushoshiki-role'", row)
        self.assertIn("formatOdds(c.winOdds)", row)
        win5 = self._fn("renderWin5List", "triplePostedPlan")
        self.assertIn("methodCandidatesBox(race)", win5)
        self.assertIn("組み合わせ勝率", win5)
        bets = self._fn("renderWin5Bets", "renderTripleBets")
        self.assertIn("組み合わせ勝率", bets)
        triple = self._fn("renderTripleList", "scopeRows")
        self.assertIn("methodCandidatesBox(race)", triple)
        self.assertIn(".jushoshiki-role", self.css)


if __name__ == "__main__":
    unittest.main()
