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
