"""Researched original is the only original (2026-12-06).

User order, same night the researched reading landed: the
computed four-pillar approximation is abolished as a fallback
("機械版はいらん。調べた版だけでいい").  A race the morning's
horse-by-horse reading has covered carries that reading as its
original; a race it has not covered carries NO original at all
— and any original-shaped keys that arrive on a detail are
stripped, so a computed block can never reach a pack as a
stand-in.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

# The build wrapper puts scripts/ on sys.path before importing
# the researched module (its four-pillar import is top-level).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]
                       / "scripts"))

from scripts import arvexq_researched_original as ro

DATE = "2026-12-07"
RID = "nar-2026-12-07-名古屋-09"


def _block():
    return {
        "version": "original-v1",
        "label": "オリジナル",
        "method": "owner-procedure-researched-v1",
        "generation": "researched",
        "oddsUsed": False,
        "horses": [
            {"horseNumber": 1, "mark": "○"},
            {"horseNumber": 2, "mark": "△"},
            {"horseNumber": 3, "mark": "◎"},
            {"horseNumber": 4, "mark": ""},
        ],
        "ticketPlan": {"type": "3連複流し"},
    }


def _detail(rid=RID):
    return {
        "id": rid,
        "date": DATE,
        "horses": [{"horseNumber": i} for i in range(1, 5)],
        "predictionMarks": [
            {"horseNumber": 3, "mark": "◎"},
            {"horseNumber": 1, "mark": "▲"},
        ],
    }


def _model(details):
    return SimpleNamespace(date=DATE, details=details)


def _out_dir(root: Path) -> Path:
    out = root / "arvexq" / "ui" / "static" / "api-static"
    out.mkdir(parents=True)
    return out


def _write_day(root: Path, races: dict):
    d = root / "rewrite" / "data" / "original_researched"
    d.mkdir(parents=True)
    (d / f"{DATE}.json").write_text(json.dumps(
        {"date": DATE, "version": ro.DATA_VERSION, "races": races},
        ensure_ascii=False), encoding="utf-8")


class ResearchedOnlyTest(TestCase):
    def test_no_reading_no_original_and_stale_keys_stripped(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            detail = _detail()
            # A computed block arriving on the payload must not
            # survive as the race's original.
            detail["fourPillar"] = {"generation": "mechanical-fallback",
                                    "horses": [{}, {}]}
            detail["recommended"] = {"version": "recommended-v1"}
            detail["combinedMarks"] = {"version": "combined-marks-v1"}
            report = ro.attach_researched_original(
                _model({RID: detail}), out)
            self.assertEqual(report["races"], 0)
            for key in ro.ORIGINAL_KEYS:
                self.assertNotIn(key, detail)

    def test_published_original_carried_over_when_no_reading(self):
        # 2026-12-13 flip: a build whose checkout lacks the day's
        # reading file stripped the original the packs already
        # carried; the next graft restored it.  A published
        # (stamped, usable) block must survive such a build.
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            detail = _detail()
            published = _block()
            published["generation"] = "model"
            published["method"] = "arvexq-original-model-v1"
            detail["fourPillar"] = published
            detail["recommended"] = {"version": "recommended-v1"}
            detail["combinedMarks"] = {"version": "combined-marks-v1"}
            report = ro.attach_researched_original(
                _model({RID: detail}), out)
            self.assertEqual(report["carriedOver"], 1)
            self.assertEqual(report["stripped"], 0)
            for key in ro.ORIGINAL_KEYS:
                if key != "mixedMarks":
                    self.assertIn(key, detail)
            self.assertIs(detail["fourPillar"], published)

    def test_unstamped_block_is_not_a_carryover_source(self):
        # The computed approximation carries no generator stamp:
        # it is still stripped, never carried over.
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            detail = _detail()
            detail["fourPillar"] = {
                "method": "owner-procedure-2026-12-06",
                "oddsUsed": False,
                "horses": [{"horseNumber": 1}, {"horseNumber": 2}]}
            report = ro.attach_researched_original(
                _model({RID: detail}), out)
            self.assertEqual(report["carriedOver"], 0)
            self.assertNotIn("fourPillar", detail)

    def test_reading_attaches_with_derived_views(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            _write_day(root, {RID: _block()})
            detail = _detail()
            report = ro.attach_researched_original(
                _model({RID: detail}), out)
            self.assertEqual(report["races"], 1)
            self.assertEqual(detail["fourPillar"]["generation"],
                             "researched")
            self.assertIn("recommended", detail)
            self.assertIn("combinedMarks", detail)
            by_mark = {e["mark"]: e
                       for e in detail["combinedMarks"]["byMark"]}
            self.assertEqual(by_mark["◎"]["original"], [3])
            self.assertEqual(by_mark["◎"]["market"], [3])

    def test_odds_claiming_block_is_refused(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            bad = _block()
            bad["oddsUsed"] = True
            _write_day(root, {RID: bad})
            detail = _detail()
            report = ro.attach_researched_original(
                _model({RID: detail}), out)
            self.assertEqual(report["races"], 0)
            self.assertNotIn("fourPillar", detail)


def _block8(marks):
    return {
        "version": "original-v1", "label": "オリジナル",
        "method": "owner-procedure-researched-v1",
        "generation": "researched", "oddsUsed": False,
        "horses": [{"horseNumber": no, "mark": marks.get(no, "")}
                   for no in range(1, 9)],
        "ticketPlan": {"type": "3連複流し"},
    }


_TOP3 = {1: 0.30, 2: 0.55, 3: 0.20, 4: 0.15, 5: 0.10,
         6: 0.08, 7: 0.05, 8: 0.02}


def _detail8(top3=None):
    top3 = top3 or _TOP3
    return {
        "id": RID, "date": DATE,
        "horses": [{"horseNumber": no, "top3Probability": top3[no]}
                   for no in range(1, 9)],
        "predictionMarks": [{"horseNumber": 2, "mark": "◎"}],
    }


def _attach(root, block, detail):
    out = _out_dir(root)
    _write_day(root, {RID: block})
    return ro.attach_researched_original(_model({RID: detail}), out)


def _marks(detail):
    return {h["horseNumber"]: h.get("mark")
            for h in detail["fourPillar"]["horses"]}


class MarkMeasuresTest(TestCase):
    """印の処置 1 and 2 (2026-12-13, owner-approved)."""

    def test_honmei_swaps_to_strongest_marked_top3(self):
        with TemporaryDirectory() as td:
            detail = _detail8()
            _attach(Path(td), _block8({1: "◎", 2: "○", 3: "▲",
                                       4: "△", 5: "△", 6: "△"}),
                    detail)
            marks = _marks(detail)
            self.assertEqual(marks[2], "◎")
            self.assertEqual(marks[1], "○")
            guard = detail["fourPillar"]["honmeiTop3Guard"]
            self.assertTrue(guard["applied"])
            self.assertEqual((guard["from"], guard["to"]), (1, 2))

    def test_honmei_kept_within_band(self):
        with TemporaryDirectory() as td:
            top3 = {**_TOP3, 1: 0.50, 2: 0.53}
            detail = _detail8(top3)
            _attach(Path(td), _block8({1: "◎", 2: "○", 3: "▲"}),
                    detail)
            self.assertEqual(_marks(detail)[1], "◎")
            self.assertNotIn("honmeiTop3Guard", detail["fourPillar"])

    def test_insert_cap_keeps_two_and_demotes_the_rest(self):
        with TemporaryDirectory() as td:
            detail = _detail8()
            _attach(Path(td), _block8({1: "◎", 2: "○", 3: "▲",
                                       4: "△", 5: "△", 6: "△",
                                       7: "△", 8: "△"}), detail)
            horses = {h["horseNumber"]: h
                      for h in detail["fourPillar"]["horses"]}
            # Base by top3 is {2,1,3,4,5}; 6,7,8 are inserts.
            self.assertTrue(horses[6]["materialInsert"])
            self.assertTrue(horses[7]["materialInsert"])
            self.assertEqual(horses[8]["mark"], "押")
            self.assertTrue(horses[8]["materialInsertDemoted"])
            cap = detail["fourPillar"]["materialInsertCap"]
            self.assertEqual(cap["keptInserts"], [6, 7])
            self.assertEqual(cap["demoted"], [8])
            self.assertEqual(cap["droppedBase"], [])

    def test_no_top3_data_no_guard(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            _write_day(root, {RID: _block()})
            detail = _detail()  # horses carry no top3Probability
            ro.attach_researched_original(_model({RID: detail}), out)
            self.assertNotIn("honmeiTop3Guard", detail["fourPillar"])
            self.assertNotIn("materialInsertCap", detail["fourPillar"])
