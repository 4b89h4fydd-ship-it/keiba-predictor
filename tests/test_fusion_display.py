"""Fusion display on the race detail, and the 期待値馬 removal.

2026-12-22 night, owner-approved sample v1 plus the follow-up
rules decided the same night:

- the race detail carries six sections — 自前印 (the app's
  originalModel marks), Muse印 (the reads Muse itself
  dealt, stored verbatim in api-static/claude-marks),
  融合印 (rank orders added, a horse missing on one side
  counts 7th), 被り印, 絞るならこれ and 買い目一覧 (on the
  researched ◎ since 2026-12-26 — see the axis bullet
  below; the 3連系 widen only their 3rd column, to the
  pool of the axis side's marked horses);
- a race missing any material shows データ不足 with the
  reasons and falls back to the app's own marks and the
  bets built from them — except 高知ファイナル on the
  detail, which never falls back;
- the WIN5 / トリプル pages no longer carry the fusion
  candidate comparison at all (owner order 2026-12-26,
  "これいらんぞ ゆうたとおりやれや", replacing the
  2026-12-23 always-render rule for these pages): no
  自前候補 / Muse候補 / 融合候補 / 被り sections, no
  fused 買い目一覧 and no 絞るならこれ there — the pages
  keep only the owner-settled method form (the stage-1
  methodCandidates and the published plan's total).  The
  race detail's fusion box above is a separate, still
  current shape and is untouched by that removal;
- 中央 (JRA) race details are the exception (owner
  decision 2026-12-23 noon): 自前印 / Muse印 /
  被り印（選出）/ 買い目一覧 — no 融合印, no 絞るならこれ.
  地方 details keep the six sections above;
- the bets axis everywhere on the detail and on the bets
  page is the researched (Muse) marks when the race
  carries them (owner decision 2026-12-26, replacing the
  2026-12-23 app-◎ axis for 中央 and the fused-◎ axis
  for 地方）: the JRA 買い目一覧 sits on the Muse ◎,
  the 地方 絞るならこれ / 買い目一覧 on the Muse ◎ with
  the Muse candidates as the pool, the データ不足
  fallback prefers the Muse marks, and the bets page's
  複勝 / ワイド read the Muse ◎ / ◎-○ / ◎-▲.
  自前印 and 融合印 stay on screen as side-by-side
  sections only; a race with no Muse marks keeps the
  previous axis untouched;
- for 地方 the fused order adds a third member (owner
  adoption 2026-12-25): the production model's top-3
  rate (本番3着内率, originalModel top3Probability)
  ranked, top 6, a horse outside a member counting 7th
  there — 中央 keeps the two-member form, and a race
  whose model rates are incomplete falls back to the
  two-member form;
- the venue race list marks a データ不足 race on its row;
- 厳選 excludes データ不足 races (list and home count);
- the 期待値馬 display is gone: no badges, no role chips,
  no explanation line, no home button, no #/signals page.
  The 注 mark itself stays.

These tests pin that shape of arvexq/ui/static/app.js and
of the claude-marks data file for 2026-12-22.
"""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "arvexq/ui/static/app.js"
MARKS = ROOT / "arvexq/ui/static/api-static/claude-marks/2026-12-22.json"


class FusionDisplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = APP.read_text(encoding="utf-8")

    def _fn(self, name, next_name):
        body = self.source[self.source.index("function " + name + "("):]
        return body[:body.index("function " + next_name + "(")]

    def test_claude_marks_come_from_their_own_file(self):
        self.assertIn("api-static/claude-marks/", self.source)
        self.assertIn("function loadClaudeMarks(dateOverride)", self.source)
        self.assertIn("function claudeMarksEntry(", self.source)

    def test_fusion_check_names_what_is_missing(self):
        body = self._fn("fusionCheck", "fusionMarksLine")
        self.assertIn("Muse印が無い", body)
        self.assertIn("自前印がそろっていない", body)
        self.assertIn("融合印が6頭そろわない", body)
        # a horse missing on one side counts 7th there
        self.assertIn("|| 7", body)

    def test_fusion_adds_prod_top3_as_third_member_for_nar(self):
        # owner adoption 2026-12-25: for 地方 the fused
        # order adds the production model's top-3 rate
        # ranking as a third member of the rank sum.
        body = self._fn("fusionCheck", "fusionMarksLine")
        # the member joins only outside 中央
        self.assertIn("isJraCircuit(detail) ? [] : prodTop3List(detail)", body)
        # a horse outside the member counts 7th there
        self.assertIn("(prodRank[m.number] || 7)", body)
        # the tie-break extends to the third member's rank
        self.assertIn("(a.prodRank - b.prodRank)", body)
        # the candidate pool is the union of all three sides
        self.assertIn("own.concat(claude).concat(prod)", body)
        # the member is not a completeness condition
        for line in body.splitlines():
            if "missing.push" in line:
                self.assertNotIn("prod", line)
        helper = self._fn("prodTop3List", "scratchedNumbers")
        # ranked on the model's top-3 rate, top 6 only
        self.assertIn("top3Probability", helper)
        self.assertIn(".slice(0, 6)", helper)
        # scratched horses are out of the ranking
        self.assertIn("scratchedNumbers(detail)", helper)
        # an incomplete rate field leaves the member empty
        self.assertIn("return [];", helper)

    def test_fusion_box_has_the_six_sections(self):
        body = self._fn("fusionBox", "dataLackChip")
        for title in ("自前印（アプリ）", "Muse印", "融合印",
                      "被り印（両方に挙がった馬）", "絞るならこれ！",
                      "買い目一覧"):
            self.assertIn(title, body)

    def test_jra_detail_form_has_no_fusion_and_no_narrow(self):
        # owner decision 2026-12-23 noon: a 中央 detail shows
        # both mark sets and the overlap as the selection —
        # nothing fused.  The bets axis is the researched
        # (Muse) marks when the race carries them (owner
        # decision 2026-12-26, replacing the app-◎ axis).
        body = self._fn("appendJraSections", "fusionLegView")
        for title in ("自前印（アプリ）", "Muse印", "被り印（選出）",
                      "買い目一覧", "Muse◎", "自前◎"):
            self.assertIn(title, body)
        self.assertNotIn("融合印", body)
        self.assertNotIn("絞るならこれ", body)
        # the axis prefers the researched marks, the app's
        # own marks only when there are none
        self.assertIn("check.claude.length ? check.claude : check.own", body)
        self.assertIn("fusionBets(detail, axisMarks,", body)

    def test_fusion_box_branches_to_the_jra_form(self):
        body = self._fn("fusionBox", "dataLackChip")
        self.assertIn("isJraCircuit(detail)", body)
        self.assertIn("appendJraSections(wrap, detail, check)", body)
        helper = self._fn("isJraCircuit", "appendJraSections")
        self.assertIn("c === '中央'", helper)
        self.assertIn("c === 'JRA'", helper)

    def test_fusion_box_fallback_prefers_researched_and_never_strict(self):
        body = self._fn("fusionBox", "dataLackChip")
        self.assertIn("データ不足", body)
        self.assertIn("check.missing.join('、')", body)
        self.assertIn("if (!strict && (check.claude.length || check.own.length))", body)
        # the fallback's bets sit on the researched marks
        # when the race carries them (owner decision
        # 2026-12-26), on the app's marks only otherwise
        self.assertIn("check.claude.length ? check.claude : check.own", body)
        self.assertIn("Muse印のみ", body)
        self.assertIn("アプリ印のみ", body)

    def test_nar_bets_axis_is_the_researched_marks(self):
        # owner decision 2026-12-26: the 地方 sections stay
        # (自前印 / Muse印 / 融合印 / 被り印）, but 絞るなら
        # これ and 買い目一覧 are built on the researched
        # marks and their pool, not on the fused order.
        body = self._fn("fusionBox", "dataLackChip")
        self.assertIn("check.claude.length ? check.claude : check.fused", body)
        self.assertIn("fusionBets(detail, axisMarks, axisPool)", body)
        self.assertIn("Muse◎", body)
        self.assertIn("融合◎", body)

    def test_bets_page_axis_is_the_researched_marks(self):
        # owner decision 2026-12-26: the bets page's 複勝
        # and ワイド sit on the researched marks when the
        # race carries them; renderRaceBets attaches them.
        bets = self._fn("renderRaceBets", "wideBetLine")
        self.assertIn("detail.claudeAxisMarks = claudeMarksList(cm, id)", bets)
        place = self._fn("honmeiPlace", "seisenHasPlace")
        self.assertIn("detail.claudeAxisMarks", place)
        wide = self._fn("wideBetLine", "raceBetsBox")
        self.assertIn("detail.claudeAxisMarks", wide)
        self.assertIn("byMark['◎'] + '-' + byMark['○']", wide)
        self.assertIn("byMark['◎'] + '-' + byMark['▲']", wide)

    def test_detail_page_appends_the_fusion_box(self):
        body = self._fn("renderRace", "diagnosisBlock")
        self.assertIn("fusionBox(detail, pair[0], strict)", body)
        # 高知ファイナル is must-complete: strict comes from
        # the scope categories
        self.assertIn("indexOf('kochiFinal') !== -1", body)

    def test_venue_rows_carry_the_data_lack_marker(self):
        body = self._fn("fillAimChip", "renderRaceList")
        self.assertIn("appendDataLackChip(rowSub, detail, pair[0], pair[1])", body)
        self.assertIn("データ不足", self._fn("dataLackChip", "appendDataLackChip"))

    def test_seisen_excludes_incomplete_races(self):
        body = self._fn("renderPickList", "appendVenueSections")
        self.assertIn("key !== 'seisen'", body)
        self.assertIn("fusionCheck(res[i], cm).complete", body)
        home = self._fn("renderVenues", "renderPickList")
        self.assertIn("fusionCheck(res[i], cm).complete", home)

    def test_triple_and_win5_pages_have_no_fusion_sections(self):
        # owner order 2026-12-26: the fusion candidate
        # comparison is off the WIN5 / トリプル pages
        # entirely — only the settled method form (stage-1
        # methodCandidates + the published plan's total)
        # renders there.  The race detail's fusion box is a
        # different surface and keeps its sections (pinned
        # by the tests above).
        for body in (self._fn("renderTripleList", "scopeRows"),
                     self._fn("renderWin5List", "triplePostedPlan")):
            self.assertNotIn("fusionCheck(res[i], cm)", body)
            self.assertNotIn("fusionLegView(checks[i])", body)
            self.assertNotIn("fusionSection('自前候補（アプリ）'", body)
            self.assertNotIn("fusionSection('Muse候補'", body)
            self.assertNotIn("fusionSection('融合候補'", body)
            self.assertNotIn("被り（両方に挙がった馬）", body)
            self.assertNotIn("買い目一覧（融合候補", body)
            self.assertNotIn("絞るならこれ！", body)
            self.assertIn("methodCandidatesBox(race)", body)
        win5 = self._fn("renderWin5List", "triplePostedPlan")
        self.assertIn("組み合わせ勝率", win5)

    def test_triple_and_win5_pages_carry_no_fused_pool_bets(self):
        # the fused pool's 買い目一覧 and its narrowing went
        # out with the sections above (2026-12-26); the
        # narrowing helpers themselves stay in the file for
        # now, unused by these two pages.
        triple = self._fn("renderTripleList", "scopeRows")
        self.assertNotIn("triplePermPairs(nums)", triple)
        self.assertNotIn("tripleCapNarrow(fusedNumsT.map(tripleNarrowPairs))", triple)
        self.assertNotIn("fusionYenUnit(pTotal, 50)", triple)
        self.assertNotIn("fusionYenUnit(nt, 50)", triple)
        win5 = self._fn("renderWin5List", "triplePostedPlan")
        self.assertNotIn("win5NarrowLegs(fusedNums)", win5)
        self.assertNotIn("fusionYenUnit(total, 100)", win5)
        self.assertNotIn("fusionYenUnit(nTotal, 100)", win5)
        self.assertNotIn("上の正式買い目のとおり", self.source)
        narrow = self._fn("tripleNarrowPairs", "tripleNarrowTotal")
        self.assertIn("pairs.push([nums[1], nums[0]])", narrow)
        cap = self._fn("win5NarrowLegs", "fusionLegNote")
        self.assertIn("total() > 50", cap)

    def test_expected_value_display_is_gone(self):
        self.assertNotIn("signalBadge(", self.source)
        self.assertNotIn("signalRoleBadge(", self.source)
        self.assertNotIn("signalNote(", self.source)
        self.assertNotIn("renderSignalList", self.source)
        self.assertNotIn("home-chip-signal", self.source)
        self.assertNotIn("seg[0] === 'signals'", self.source)
        # the signals file still loads: it gates the bets
        self.assertIn("function loadSignals()", self.source)
        self.assertIn("function signalEntries(", self.source)


class ClaudeMarksDataTest(unittest.TestCase):
    def test_todays_file_carries_only_the_two_read_races(self):
        body = json.loads(MARKS.read_text(encoding="utf-8"))
        self.assertEqual(body["date"], "2026-12-22")
        self.assertEqual(sorted(body["races"].keys()), [
            "nar-2026-12-22-名古屋-11",
            "nar-2026-12-22-名古屋-12",
        ])

    def test_nagoya_12r_marks_are_the_trial_read_verbatim(self):
        body = json.loads(MARKS.read_text(encoding="utf-8"))
        marks = [(m["number"], m["mark"])
                 for m in body["races"]["nar-2026-12-22-名古屋-12"]["marks"]]
        self.assertEqual(marks, [(1, "◎"), (7, "○"), (8, "▲"),
                                 (9, "△"), (11, "☆"), (2, "注")])

    def test_nagoya_11r_marks_are_the_trial_read_verbatim(self):
        body = json.loads(MARKS.read_text(encoding="utf-8"))
        marks = [(m["number"], m["mark"])
                 for m in body["races"]["nar-2026-12-22-名古屋-11"]["marks"]]
        self.assertEqual(marks, [(10, "◎"), (1, "○"), (8, "▲"),
                                 (4, "△"), (5, "☆")])


if __name__ == "__main__":
    unittest.main()
