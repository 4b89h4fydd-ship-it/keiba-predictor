"""Researched original view (2026-12-06).

The original forecast is read horse by horse on the Muse side
each morning and committed as rewrite/data/
original_researched/<date>.json; the build then swaps the
computed block for the researched one wherever a reading
exists, and rebuilds the derived views (おすすめ / mixed) from
the researched marks.  The computed block stays as the fallback
and carries generation="mechanical-fallback" on its face.

These tests pin: the swap (matching race only), the derived-view
refresh, the refusal of a block that claims odds were used, the
fallback stamp on the computed block, and the nightly review's
handling of the newspaper-style marks the reading deals (△ on
several horses, 注 below ☆).
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import arvexq_four_pillar as fp
import arvexq_original_review as rev
import arvexq_researched_original as ro

DATE = "2026-12-07"
RID = "nar-2026-12-07-佐賀-01"


class _Model:
    def __init__(self, date, details):
        self.date = date
        self.details = details


def _block(marks, generation="researched", odds_used=False):
    horses = [{"horseNumber": no, "abilityRank": i + 1,
               "abilityScore": 0.0, "positionPoints": 0.0,
               "finePoints": 0.0, "score": 0.0, "probability": 0.1,
               "mark": mark, "reasons": []}
              for i, (no, mark) in enumerate(sorted(marks.items()))]
    return {"version": "original-v2", "label": "オリジナル",
            "method": "owner-procedure-researched-v1",
            "generation": generation, "oddsUsed": odds_used,
            "probabilityMethod": "softmax over final-rank steps",
            "scenario": {"pace": "平均", "leadCount": 2,
                         "leadHorses": [1, 2]},
            "bias": {"frontBack": "neutral", "frontBackSource": "history",
                     "innerOuter": "neutral",
                     "innerOuterSource": "history", "todayRaces": 0},
            "horses": horses,
            "ticketPlan": {"type": "見送り", "axis": [], "partners": [],
                           "combos": [], "note": ""}}


def _detail(rid, fp_block):
    return {"id": rid, "date": DATE, "track": "佐賀", "surface": "ダート",
            "distance": 1400, "condition": "良", "circuit": "地方",
            "horses": [{"horseNumber": n, "winOdds": 5.0}
                       for n in range(1, 7)],
            "predictionMarks": [{"horseNumber": 1, "mark": "◎"},
                                {"horseNumber": 2, "mark": "○"}],
            "fourPillar": fp_block}


class AttachTests(unittest.TestCase):
    def _model_and_out(self, races):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        data_dir = root / "rewrite" / "data" / "original_researched"
        data_dir.mkdir(parents=True)
        (data_dir / f"{DATE}.json").write_text(json.dumps(
            {"date": DATE, "version": "original-researched-v1",
             "races": races}, ensure_ascii=False), encoding="utf-8")
        out_dir = root / "arvexq" / "ui" / "static" / "api-static"
        out_dir.mkdir(parents=True)
        mech = _block({1: "◎", 2: "○", 3: "▲"},
                      generation="mechanical-fallback")
        details = {RID: _detail(RID, copy.deepcopy(mech)),
                   "nar-2026-12-07-佐賀-02": _detail(
                       "nar-2026-12-07-佐賀-02", copy.deepcopy(mech))}
        return tmp, _Model(DATE, details), out_dir

    def test_researched_replaces_matching_race_only(self):
        researched = _block({3: "◎", 4: "○", 5: "▲", 6: "△", 2: "△"})
        tmp, model, out_dir = self._model_and_out({RID: researched})
        with tmp:
            report = ro.attach_researched_original(model, out_dir)
            self.assertEqual(report["races"], 1)
            got = model.details[RID]["fourPillar"]
            self.assertEqual(got["generation"], "researched")
            other = model.details["nar-2026-12-07-佐賀-02"]["fourPillar"]
            self.assertEqual(other["generation"], "mechanical-fallback")
            # Derived views follow the researched marks: the
            # おすすめ pool sees ◎ on 3, not on the computed 1.
            rec = model.details[RID].get("recommended") or {}
            by_no = {h["horseNumber"]: h for h in rec.get("horses") or []}
            self.assertEqual(by_no[3]["originalMark"], "◎")
            self.assertEqual(by_no[1]["originalMark"], "")

    def test_odds_claiming_block_is_refused(self):
        bad = _block({3: "◎", 4: "○", 5: "▲"}, odds_used=True)
        tmp, model, out_dir = self._model_and_out({RID: bad})
        with tmp:
            report = ro.attach_researched_original(model, out_dir)
            self.assertEqual(report["races"], 0)
            got = model.details[RID]["fourPillar"]
            self.assertEqual(got["generation"], "mechanical-fallback")

    def test_missing_file_leaves_model_untouched(self):
        tmp = tempfile.TemporaryDirectory()
        with tmp:
            root = Path(tmp.name)
            out_dir = root / "out"
            out_dir.mkdir()
            mech = _block({1: "◎"}, generation="mechanical-fallback")
            model = _Model(DATE, {RID: _detail(RID, mech)})
            report = ro.attach_researched_original(model, out_dir)
            self.assertEqual(report["races"], 0)


class FallbackStampTests(unittest.TestCase):
    def test_computed_block_carries_fallback_stamp(self):
        def run(finish, margin):
            return {"date": "2026-11-01", "finish": finish,
                    "fieldSize": 8,
                    "cornerPositions": [3, 3, 3, 3],
                    "marginSeconds": margin, "opponentLevel": None,
                    "track": "佐賀", "surface": "ダート",
                    "distance": 1400, "condition": "良"}
        horses = []
        for no in (1, 2, 3):
            horses.append({"horseNumber": no, "jockey": "騎手",
                           "recentRaces": [run(2, 0.3), run(3, 0.5)]})
        detail = {"id": RID, "date": DATE, "track": "佐賀",
                  "surface": "ダート", "distance": 1400,
                  "condition": "良", "circuit": "地方",
                  "horses": horses}
        with tempfile.TemporaryDirectory() as tmp:
            model = _Model(DATE, {RID: detail})
            report = fp.attach_four_pillar(model, Path(tmp))
            self.assertEqual(report["races"], 1)
            block = detail["fourPillar"]
            self.assertEqual(block["generation"], "mechanical-fallback")


def _rev_detail(fp_horses, fins):
    return {
        "id": "jra-2026-01-01-中山-01", "date": "2026-01-01",
        "circuit": "中央", "track": "中山", "raceNumber": 1,
        "title": "テスト",
        "horses": [{"horseNumber": h["horseNumber"], "winOdds": 5.0}
                   for h in fp_horses],
        "predictionMarks": [],
        "fourPillar": {
            "version": "original-v2",
            "scenario": {"pace": "平均", "leadHorses": []},
            "bias": {"frontBack": "neutral", "innerOuter": "neutral"},
            "horses": fp_horses,
            "ticketPlan": {"type": "見送り", "axis": [], "partners": [],
                           "combos": []}},
        "result": {"status": "確定", "finishers": fins},
    }


def _fp_horse(no, rank, mark=""):
    return {"horseNumber": no, "abilityRank": rank, "abilityScore": 0.0,
            "positionPoints": 0.0, "finePoints": 0.0, "score": 0.0,
            "probability": 0.1, "mark": mark, "reasons": []}


def _fin(finish, no):
    return {"finish": finish, "horseNumber": no, "cornerPositions": []}


class ReviewVocabularyTests(unittest.TestCase):
    def test_second_triangle_counts_in_top5(self):
        marks = {1: "◎", 2: "○", 3: "▲", 4: "△", 5: "△", 6: "☆"}
        horses = [_fp_horse(no, no, marks.get(no, ""))
                  for no in range(1, 9)]
        fins = [_fin(1, 4), _fin(2, 1), _fin(3, 2)]
        row, pending = rev.review_race(_rev_detail(horses, fins))
        self.assertFalse(pending)
        self.assertTrue(row["original"]["winnerInTop5"])
        self.assertTrue(row["original"]["winnerInMarked"])

    def test_chu_counts_as_marked_not_top5(self):
        marks = {1: "◎", 2: "○", 3: "▲", 4: "△", 5: "☆", 6: "注"}
        horses = [_fp_horse(no, no, marks.get(no, ""))
                  for no in range(1, 9)]
        fins = [_fin(1, 6), _fin(2, 1), _fin(3, 2)]
        row, pending = rev.review_race(_rev_detail(horses, fins))
        self.assertFalse(pending)
        self.assertFalse(row["original"]["winnerInTop5"])
        self.assertTrue(row["original"]["winnerInMarked"])


if __name__ == "__main__":
    unittest.main()
