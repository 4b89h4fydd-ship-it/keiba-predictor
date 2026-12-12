"""Original view reaches the packs (2026-12-06).

The app shows two forecasts side by side: the issued one (市場)
and a second reading (オリジナル) built by the owner's own
odds-free procedure — ability from every runner's last five runs
(margins and class), the race shape from the horses that go for
the lead, the course bias (today's same-course results first,
the course's history behind them), an overlay of ability with
position, a fine adjustment that may move a mark one step at
most, and a ticket plan.  Odds are never an input; the displayed
probability is a softmax of the final evaluation score.
``attach_four_pillar`` computes the display-only block at the
same final point as the stable comments and never changes the
issued forecast.  NAR races carry no stable comments, so a
comment adjustment must never appear on a NAR horse.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import arvexq_four_pillar as fp
from scripts import arvexq_static_api_build as build_mod

DATE = "2026-12-06"


def _run(date, finish, n, cp_first, margin=1.0, level=None):
    return {"date": date, "finish": finish, "fieldSize": n,
            "cornerPositions": [cp_first, cp_first, cp_first, cp_first],
            "marginSeconds": margin, "opponentLevel": level,
            "track": "東京", "surface": "芝", "distance": 1600,
            "condition": "良"}


def _strong_runs(cp=5):
    """Close seconds and a win — high ability, mid-pack style."""
    return [_run("2026-11-01", 2, 12, cp, margin=0.2),
            _run("2026-10-01", 1, 12, cp, margin=0.0),
            _run("2026-09-01", 2, 12, cp, margin=0.3),
            _run("2026-08-01", 3, 12, cp, margin=0.4)]


def _weak_runs(cp=5):
    return [_run("2026-11-01", 10, 12, cp, margin=3.0),
            _run("2026-10-01", 11, 12, cp, margin=3.5),
            _run("2026-09-01", 9, 12, cp, margin=2.8),
            _run("2026-08-01", 10, 12, cp, margin=3.2)]


def _front_runs():
    return [_run(f"2026-{m:02d}-01", 4, 12, 1, margin=0.8)
            for m in (8, 9, 10, 11)]


def _horse(no, runs, jockey="騎手A", comment=None, odds=99.0):
    h = {"horseNumber": no, "name": f"H{no}", "jockey": jockey,
         "recentRaces": runs, "winOdds": odds}
    if comment:
        h["stableComment"] = {"text": comment, "source": "netkeiba"}
    return h


def _detail(horses, circuit="中央", track="東京"):
    rid = ("jra-2026-12-06-東京-01" if circuit == "中央"
           else "nar-2026-12-06-大井-01")
    return {"id": rid, "circuit": circuit, "track": track,
            "date": DATE, "surface": "芝", "distance": 1600,
            "horses": horses,
            "unifiedForecast": {"marks": [
                {"horseNumber": h["horseNumber"], "markSymbol": "◎",
                 "winProbability": 0.9 if h["horseNumber"] == 1 else 0.01}
                for h in horses]}}


def _by_no(block):
    return {h["horseNumber"]: h for h in block["horses"]}


def _rank(block, no):
    order = sorted(block["horses"],
                   key=lambda h: -h["probability"])
    return [h["horseNumber"] for h in order].index(no) + 1


class OddsFreeTest(TestCase):
    def test_market_favourite_does_not_win_the_original(self):
        # Horse 1 is the market's big favourite (and carries tiny
        # winOdds) but its recent runs are heavy defeats; horse 2's
        # runs are close seconds and a win.  The original must
        # follow the runs, not the market.
        horses = [_horse(1, _weak_runs(), odds=1.5)] + [
            _horse(2, _strong_runs(), odds=80.0)] + [
            _horse(i, _weak_runs()) for i in range(3, 7)]
        block = fp.evaluate_detail(_detail(horses),
                                   fp.build_aggregates([]))
        self.assertIsNotNone(block)
        self.assertFalse(block["oddsUsed"])
        by_no = _by_no(block)
        self.assertEqual(by_no[2]["mark"], "◎")
        self.assertEqual(by_no[2]["abilityRank"], 1)
        self.assertGreater(by_no[2]["probability"],
                           by_no[1]["probability"])
        total = sum(h["probability"] for h in block["horses"])
        self.assertAlmostEqual(total, 1.0, places=2)

    def test_probability_is_softmax_of_score(self):
        horses = [_horse(1, _strong_runs())] + [
            _horse(i, _weak_runs()) for i in range(2, 7)]
        block = fp.evaluate_detail(_detail(horses),
                                   fp.build_aggregates([]))
        self.assertIn("softmax", block["probabilityMethod"])


class ShapeTest(TestCase):
    def test_four_leaders_make_a_hot_pace(self):
        horses = [_horse(i, _front_runs()) for i in range(1, 5)] + [
            _horse(i, _strong_runs(cp=10)) for i in range(5, 7)] + [
            _horse(i, _weak_runs()) for i in range(7, 9)]
        block = fp.evaluate_detail(_detail(horses),
                                   fp.build_aggregates([]))
        self.assertEqual(block["scenario"]["pace"], "ハイ")
        self.assertEqual(block["scenario"]["leadCount"], 4)
        by_no = _by_no(block)
        # Front runners are marked down in a hot pace, closers up.
        self.assertLess(by_no[1]["positionPoints"], 0)
        self.assertGreater(by_no[5]["positionPoints"], 0)

    def test_one_leader_makes_a_slow_pace(self):
        horses = [_horse(1, _front_runs())] + [
            _horse(i, _weak_runs()) for i in range(2, 7)]
        block = fp.evaluate_detail(_detail(horses),
                                   fp.build_aggregates([]))
        self.assertEqual(block["scenario"]["pace"], "スロー")
        self.assertGreater(_by_no(block)[1]["positionPoints"], 0)


class FineAdjustmentTest(TestCase):
    def test_comment_moves_the_mark_at_most_one_step(self):
        base_horses = [_horse(i, _strong_runs()) for i in range(1, 7)]
        plain = fp.evaluate_detail(_detail(base_horses),
                                   fp.build_aggregates([]))
        target = _rank(plain, 6)
        commented = [_horse(i, _strong_runs()) for i in range(1, 6)]
        commented.append(_horse(
            6, _strong_runs(),
            comment="前走から良化してきた。状態は良く絶好調。"))
        lifted = fp.evaluate_detail(_detail(commented),
                                    fp.build_aggregates([]))
        self.assertGreaterEqual(_rank(lifted, 6), target - 1)

    def test_comment_only_on_jra(self):
        text = "前走から良化してきた。状態は良く絶好調。"
        horses = [_horse(1, _strong_runs(), comment=text)] + [
            _horse(i, _weak_runs()) for i in range(2, 5)]
        nar = fp.evaluate_detail(_detail(horses, circuit="地方"),
                                  fp.build_aggregates([]))
        steps = [r["step"] for r in _by_no(nar)[1]["reasons"]]
        self.assertNotIn("comment", steps)
        jra = fp.evaluate_detail(_detail(horses), fp.build_aggregates([]))
        steps = [r["step"] for r in _by_no(jra)[1]["reasons"]]
        self.assertIn("comment", steps)

    def test_mixed_comment_scores_zero(self):
        text = "良化はしているが、まだ太めで様子見。"
        horses = [_horse(1, _strong_runs(), comment=text)] + [
            _horse(i, _weak_runs()) for i in range(2, 5)]
        block = fp.evaluate_detail(_detail(horses),
                                   fp.build_aggregates([]))
        steps = [r["step"] for r in _by_no(block)[1]["reasons"]]
        self.assertNotIn("comment", steps)


class TicketPlanTest(TestCase):
    """2026-12-09: 本線（◎の複勝）＋穴（3連複 ◎・○・穴 1点）."""

    @staticmethod
    def _ranked(ps):
        return [{"horseNumber": i + 1, "probability": p} for i, p in enumerate(ps)]

    def test_firm_axis_is_a_place_bet(self):
        horses = [_horse(1, _strong_runs())] + [
            _horse(i, _weak_runs()) for i in range(2, 9)]
        block = fp.evaluate_detail(_detail(horses),
                                   fp.build_aggregates([]))
        plan = block["ticketPlan"]
        self.assertEqual(plan["legs"][0], {"kind": "複勝", "label": "本線", "combos": [[1]]})

    def test_ana_is_the_best_ranked_at_ten_or_more(self):
        odds = {1: 2.5, 2: 4.0, 3: 6.0, 4: 12.0, 5: 15.0, 6: 30.0, 7: 50.0}
        plan = fp._ticket_plan(self._ranked([.3, .2, .15, .1, .1, .08, .07]), odds)
        self.assertEqual(plan["type"], "本線＋穴")
        self.assertEqual(plan["legs"][2]["kind"], "3連複")
        self.assertEqual(plan["legs"][2]["combos"], [[1, 2, 4]])
        self.assertEqual(plan["legs"][3], {"kind": "3連複", "label": "穴押さえ",
                                           "combos": [[1, 2, 5]], "ana": 5})

    def test_ana_legs_are_place_then_trio(self):
        odds = {1: 2.5, 2: 4.0, 3: 6.0, 4: 12.0, 5: 15.0, 6: 30.0, 7: 50.0}
        plan = fp._ticket_plan(self._ranked([.3, .2, .15, .1, .1, .08, .07]), odds)
        self.assertEqual([(l["label"], l["kind"], l["combos"]) for l in plan["legs"]], [
            ("本線", "複勝", [[1]]), ("穴", "複勝", [[4]]),
            ("穴", "3連複", [[1, 2, 4]]), ("穴押さえ", "3連複", [[1, 2, 5]])])

    def test_ana_as_second_uses_the_next_horse(self):
        odds = {1: 2.5, 2: 11.0, 3: 6.0, 4: 12.0, 5: 15.0, 6: 30.0}
        plan = fp._ticket_plan(self._ranked([.3, .2, .15, .1, .1, .08]), odds)
        self.assertEqual(plan["legs"][2]["combos"], [[1, 2, 3]])
        self.assertEqual(plan["legs"][3]["combos"], [[1, 3, 4]])

    def test_no_odds_or_small_field_is_place_only(self):
        self.assertEqual(fp._ticket_plan(self._ranked([.3, .2, .2, .15, .15, .1]))["type"], "複勝")
        self.assertEqual(fp._ticket_plan(self._ranked([.5, .3, .2]), {1: 2, 2: 20, 3: 30})["type"], "複勝")
        self.assertEqual(fp._ticket_plan(self._ranked([.5, .5]))["type"], "見送り")


def _archive_race(track, winner_no):
    fins = []
    for i in range(10):
        no = i + 1
        fins.append({"horseNumber": no, "name": f"A{no}",
                     "finish": 1 if no == winner_no else 5,
                     "winOdds": 10.0,
                     "cornerPositions": [no, no, no, no],
                     "jockey": "騎手A", "last3FSeconds": 36.0,
                     "timeSeconds": 100.0})
    return {"track": track, "surface": "芝", "distance": 1600,
            "finishers": fins}


def _resulted_detail(rid, track, top3_front=True):
    fins = []
    for i in range(10):
        no = i + 1
        fin = no if no <= 3 else 6
        cp = no if top3_front else 11 - no
        fins.append({"finish": fin, "horseNumber": no,
                     "cornerPositions": [cp, cp, cp, cp]})
    return {"id": rid, "circuit": "中央", "track": track,
            "surface": "芝", "distance": 1600, "horses": [],
            "result": {"status": "確定", "finishers": fins}}


class TodayBiasTest(TestCase):
    def test_today_bias_from_same_course_results(self):
        details = {
            "r1": _resulted_detail("r1", "東京"),
            "r2": _resulted_detail("r2", "東京"),
            "r3": _resulted_detail("r3", "中山"),
        }
        tb = fp._today_bias(details, "東京", "芝", "target")
        self.assertEqual(tb["races"], 2)
        self.assertEqual(tb["frontBack"], "front")
        self.assertEqual(tb["innerOuter"], "inner")


class AttachTest(TestCase):
    def _setup(self, with_archive: bool):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        out_dir = root / "arvexq" / "ui" / "static" / "api-static"
        out_dir.mkdir(parents=True)
        if with_archive:
            res = root / "rewrite" / "data" / "research" / "results"
            res.mkdir(parents=True)
            day = {"date": "2026-12-01",
                   "races": {"x": _archive_race("東京", 1)}}
            (res / "2026-12-01.json").write_text(
                json.dumps(day, ensure_ascii=False), encoding="utf-8")
        return root, out_dir

    def test_attach_adds_block_and_keeps_market(self):
        _, out_dir = self._setup(with_archive=True)
        horses = [_horse(1, _strong_runs())] + [
            _horse(i, _weak_runs()) for i in range(2, 7)]
        detail = _detail(horses)
        before = copy.deepcopy(detail["unifiedForecast"])
        model = build_mod.DayModel(DATE)
        model.details[detail["id"]] = detail
        report = build_mod.attach_four_pillar(model, out_dir)
        self.assertEqual(report["races"], 1)
        self.assertIn("fourPillar", detail)
        self.assertEqual(detail["unifiedForecast"], before)
        block = detail["fourPillar"]
        self.assertEqual(_by_no(block)[1]["mark"], "◎")
        self.assertEqual(block["oddsUsed"], False)
        self.assertIn("ticketPlan", block)
        self.assertIn("scenario", block)

    def test_attach_without_archive_still_attaches(self):
        _, out_dir = self._setup(with_archive=False)
        horses = [_horse(1, _strong_runs())] + [
            _horse(i, _weak_runs()) for i in range(2, 7)]
        detail = _detail(horses)
        model = build_mod.DayModel(DATE)
        model.details[detail["id"]] = detail
        report = build_mod.attach_four_pillar(model, out_dir)
        self.assertEqual(report["races"], 1)
        self.assertIn("fourPillar", detail)


class RecommendedTest(TestCase):
    """おすすめ: the two forecasts' marks pooled (user order
    2026-12-06).  Probabilities are never averaged — the pool is
    built from the marks alone, both-marked horses first."""

    def _block(self, marks):
        return {"horses": [{"horseNumber": no, "mark": mk}
                            for no, mk in marks.items()]}

    def test_pool_unions_marks_and_prefers_both_marked(self):
        detail = {"predictionMarks": [
            {"horseNumber": 1, "mark": "◎"},
            {"horseNumber": 2, "mark": "○"},
            {"horseNumber": 3, "mark": "▲"}]}
        block = self._block({2: "◎", 3: "○", 4: "▲"})
        rec = fp.build_recommended(detail, block)
        self.assertIsNotNone(rec)
        self.assertEqual(rec["label"], "おすすめ")
        self.assertFalse(rec["oddsUsed"])
        order = [h["horseNumber"] for h in rec["horses"]]
        # Both-marked horses lead the pool (2: ○+◎, 3: ▲+○),
        # then the single-marked ones by their mark points.
        self.assertEqual(order, [2, 3, 1, 4])
        by_no = {h["horseNumber"]: h for h in rec["horses"]}
        self.assertTrue(by_no[2]["both"])
        self.assertTrue(by_no[3]["both"])
        self.assertFalse(by_no[1]["both"])
        self.assertEqual(by_no[2]["mark"], "◎")
        self.assertIn("ticketPlan", rec)
        total = sum(h["probability"] for h in rec["horses"])
        self.assertAlmostEqual(total, 1.0, places=2)

    def test_pool_too_small_is_none(self):
        detail = {"predictionMarks": [{"horseNumber": 1, "mark": "◎"}]}
        block = self._block({1: "◎"})
        self.assertIsNone(fp.build_recommended(detail, block))

    def test_attach_adds_recommended_beside_four_pillar(self):
        _, out_dir = AttachTest._setup(self, with_archive=False)
        horses = [_horse(1, _strong_runs())] + [
            _horse(i, _weak_runs()) for i in range(2, 7)]
        detail = _detail(horses)
        detail["predictionMarks"] = [
            {"horseNumber": 1, "mark": "◎"},
            {"horseNumber": 2, "mark": "○"}]
        model = build_mod.DayModel(DATE)
        model.details[detail["id"]] = detail
        report = build_mod.attach_four_pillar(model, out_dir)
        self.assertEqual(report["recommended"], 1)
        self.assertIn("recommended", detail)
        self.assertIn("ticketPlan", detail["recommended"])


class CombinedMarksTest(TestCase):
    """合わせた印: the two forecasts' marks laid side by side,
    each kept exactly as dealt (user order 2026-12-06, corrected
    the same night — a scored re-ranking was built first and
    rejected).  No points, no sums, no new ◎: byMark pairs, for
    every mark, the market horse(s) with the original horse(s),
    and wider original marks (extra △, 注, 押さえ) pass through
    untouched."""

    def _block(self, marks):
        return {"horses": [{"horseNumber": no, "mark": mk}
                            for no, mk in marks.items()]}

    def _pairs(self, combined):
        return [(g["mark"], g["market"], g["original"])
                for g in combined["byMark"]]

    def test_disjoint_marks_pair_by_mark(self):
        detail = {"predictionMarks": [
            {"horseNumber": 1, "mark": "◎"},
            {"horseNumber": 2, "mark": "○"},
            {"horseNumber": 3, "mark": "▲"},
            {"horseNumber": 4, "mark": "△"},
            {"horseNumber": 5, "mark": "☆"}]}
        block = self._block({6: "◎", 7: "○", 8: "▲", 9: "△", 10: "☆"})
        combined = fp.build_combined_marks(detail, block)
        self.assertIsNotNone(combined)
        self.assertEqual(combined["version"], "combined-marks-v1")
        # Each mark keeps both forecasts' horses, unranked.
        self.assertEqual(self._pairs(combined), [
            ("◎", [1], [6]), ("○", [2], [7]), ("▲", [3], [8]),
            ("△", [4], [9]), ("☆", [5], [10])])
        by_no = {h["horseNumber"]: h for h in combined["horses"]}
        self.assertEqual(by_no[6]["marketMark"], "")
        self.assertEqual(by_no[6]["originalMark"], "◎")
        self.assertEqual(by_no[1]["marketMark"], "◎")
        self.assertEqual(by_no[1]["originalMark"], "")

    def test_horse_marked_by_both_keeps_both_marks(self):
        detail = {"predictionMarks": [
            {"horseNumber": 1, "mark": "◎"},
            {"horseNumber": 2, "mark": "○"}]}
        block = self._block({2: "◎", 3: "○"})
        combined = fp.build_combined_marks(detail, block)
        by_no = {h["horseNumber"]: h for h in combined["horses"]}
        # Horse 2 is ○ in the market and ◎ in the original —
        # both survive; nothing is merged into a new mark.
        self.assertEqual(by_no[2]["marketMark"], "○")
        self.assertEqual(by_no[2]["originalMark"], "◎")
        self.assertEqual(self._pairs(combined), [
            ("◎", [1], [2]), ("○", [2], [3])])

    def test_wider_original_marks_pass_through(self):
        detail = {"predictionMarks": [
            {"horseNumber": 1, "mark": "◎"},
            {"horseNumber": 2, "mark": "○"}]}
        block = self._block({3: "◎", 4: "○", 5: "▲",
                             6: "△", 7: "△", 8: "☆",
                             9: "注", 10: "押さえ"})
        combined = fp.build_combined_marks(detail, block)
        # Two △ in the original stay two; 注 and 押さえ get
        # their own groups after the classic five.
        self.assertEqual(self._pairs(combined), [
            ("◎", [1], [3]), ("○", [2], [4]), ("▲", [], [5]),
            ("△", [], [6, 7]), ("☆", [], [8]), ("注", [], [9]),
            ("押さえ", [], [10])])

    def test_no_marks_anywhere_is_none(self):
        self.assertIsNone(fp.build_combined_marks({}, {"horses": []}))
        self.assertIsNone(fp.build_combined_marks(None, None))

    def test_attach_adds_combined_marks_and_keeps_market(self):
        _, out_dir = AttachTest._setup(self, with_archive=False)
        horses = [_horse(1, _strong_runs())] + [
            _horse(i, _weak_runs()) for i in range(2, 7)]
        detail = _detail(horses)
        detail["predictionMarks"] = [
            {"horseNumber": 1, "mark": "◎"},
            {"horseNumber": 2, "mark": "○"}]
        detail["mixedMarks"] = [{"horseNumber": 9, "mark": "◎"}]
        before_marks = copy.deepcopy(detail["predictionMarks"])
        before_uf = copy.deepcopy(detail["unifiedForecast"])
        model = build_mod.DayModel(DATE)
        model.details[detail["id"]] = detail
        report = build_mod.attach_four_pillar(model, out_dir)
        self.assertEqual(report["combined"], 1)
        self.assertIn("combinedMarks", detail)
        # The retired scored blend is dropped, not carried over.
        self.assertNotIn("mixedMarks", detail)
        # Horse 1 is ◎ in both forecasts here (the original's
        # ability leader), so the ◎ group pairs it with itself.
        groups = {g["mark"]: g for g in detail["combinedMarks"]["byMark"]}
        self.assertEqual(groups["◎"]["market"], [1])
        self.assertEqual(groups["◎"]["original"], [1])
        self.assertEqual(detail["predictionMarks"], before_marks)
        self.assertEqual(detail["unifiedForecast"], before_uf)


class StableCommentGraftChainTest(TestCase):
    """2026-12-13: the collected stable comments reach the
    four-pillar evaluation through the pack graft — material file
    -> attach_stable_comments (on by default) -> evaluate_detail
    reads the detail horse's stableComment and cites it as a
    comment-step reason.  Before the graft was re-enabled, the
    evaluation ran on details whose horses never carried one."""

    def test_material_comment_reaches_four_pillar_reasons(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        mat = (root / "rewrite" / "data" / "nk_forward" / DATE
               / "jra" / "stable-comments.json")
        mat.parent.mkdir(parents=True)
        mat.write_text(json.dumps({"races": {"202606050201": {
            "published": True,
            "horses": {"1": {
                "comment": "前走から良化してきた。状態は良く絶好調。",
                "name": "H1"}}}}}, ensure_ascii=False),
            encoding="utf-8")
        out_dir = root / "arvexq" / "ui" / "static" / "api-static"
        out_dir.mkdir(parents=True)
        horses = [_horse(1, _strong_runs())] + [
            _horse(i, _weak_runs()) for i in range(2, 5)]
        detail = _detail(horses)
        detail["netkeibaRaceId"] = "202606050201"
        model = build_mod.DayModel(DATE)
        model.details[detail["id"]] = detail
        saved = os.environ.pop("ARVEXQ_PUBLISH_STABLE_COMMENTS", None)
        try:
            report = build_mod.attach_stable_comments(model, out_dir)
        finally:
            if saved is not None:
                os.environ["ARVEXQ_PUBLISH_STABLE_COMMENTS"] = saved
        self.assertEqual(report["horses"], 1)
        self.assertEqual(detail["horses"][0]["stableComment"],
                         {"text": "前走から良化してきた。状態は良く絶好調。",
                          "source": "netkeiba"})
        block = fp.evaluate_detail(detail, fp.build_aggregates([]))
        steps = [r["step"] for r in _by_no(block)[1]["reasons"]]
        self.assertIn("comment", steps)
