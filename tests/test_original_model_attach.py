"""The new-format model block reaches every race it was
generated for (2026-12-21).

The model generator (arvexq_netkeiba_original) also writes its
blocks to rewrite/data/original_model/<date>.json, and the
attach step puts such a block on the race detail as
detail["originalModel"] — in or out of the day's scope, and
whether the race's fourPillar is a researched reading or
nothing at all.  Before this, the graded block only existed
inside the original_researched file, so a day whose file was
a complete researched file published no gradeRule anywhere.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1]
                       / "scripts"))

from scripts import arvexq_researched_original as ro

DATE = "2026-12-21"
RID = "nar-2026-12-21-佐賀-01"


def _model_block():
    return {
        "version": "original-v2",
        "label": "オリジナル",
        "method": "arvexq-original-model-v1",
        "generation": "model",
        "oddsUsed": False,
        "gradeRule": "S: 3着内率60%以上 / A: 45%以上 / "
                     "B: 30%以上 / C: 30%未満",
        "markRule": "印は3着内率の順に勝率の累積75%まで。最大6頭",
        "going": {"condition": "不良", "weather": "雨",
                  "adjustedHorses": 2},
        "horses": [
            {"horseNumber": 1, "mark": "○", "grade": "A",
             "probability": 0.21, "top3Probability": 0.52},
            {"horseNumber": 2, "mark": "", "grade": "C",
             "probability": 0.05, "top3Probability": 0.18},
            {"horseNumber": 3, "mark": "◎", "grade": "S",
             "probability": 0.34, "top3Probability": 0.66},
            {"horseNumber": 4, "mark": "", "grade": "B",
             "probability": 0.12, "top3Probability": 0.31},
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


def _write_model_day(root: Path, races: dict):
    d = root / "rewrite" / "data" / "original_model"
    d.mkdir(parents=True)
    (d / f"{DATE}.json").write_text(json.dumps(
        {"date": DATE, "version": "original-researched-v1",
         "races": races, "withheld": {}},
        ensure_ascii=False), encoding="utf-8")


class OriginalModelAttachTest(TestCase):
    def test_model_block_attaches_without_any_reading(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            _write_model_day(root, {RID: _model_block()})
            detail = _detail()
            report = ro.attach_researched_original(
                _model({RID: detail}), out)
            self.assertEqual(report["modelRaces"], 1)
            self.assertEqual(report["races"], 0)
            self.assertNotIn("fourPillar", detail)
            self.assertEqual(
                detail["originalModel"]["gradeRule"],
                _model_block()["gradeRule"])
            grades = {h["horseNumber"]: h["grade"]
                      for h in detail["originalModel"]["horses"]}
            self.assertEqual(grades[3], "S")

    def test_model_block_attaches_alongside_researched(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            _write_model_day(root, {RID: _model_block()})
            d = root / "rewrite" / "data" / "original_researched"
            d.mkdir(parents=True)
            reading = {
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
            (d / f"{DATE}.json").write_text(json.dumps(
                {"date": DATE, "version": ro.DATA_VERSION,
                 "races": {RID: reading}},
                ensure_ascii=False), encoding="utf-8")
            detail = _detail()
            report = ro.attach_researched_original(
                _model({RID: detail}), out)
            self.assertEqual(report["races"], 1)
            self.assertEqual(report["modelRaces"], 1)
            self.assertEqual(detail["fourPillar"]["generation"],
                             "researched")
            self.assertIn("gradeRule", detail["originalModel"])

    def test_no_model_file_no_original_model(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            detail = _detail()
            report = ro.attach_researched_original(
                _model({RID: detail}), out)
            self.assertEqual(report["modelRaces"], 0)
            self.assertNotIn("originalModel", detail)

    def test_published_model_block_carried_over(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            detail = _detail()
            detail["originalModel"] = _model_block()
            report = ro.attach_researched_original(
                _model({RID: detail}), out)
            self.assertEqual(report["modelRaces"], 0)
            self.assertEqual(report["modelCarried"], 1)
            self.assertIn("gradeRule", detail["originalModel"])

    def test_block_without_graderule_does_not_attach(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            out = _out_dir(root)
            block = _model_block()
            block.pop("gradeRule")
            _write_model_day(root, {RID: block})
            detail = _detail()
            report = ro.attach_researched_original(
                _model({RID: detail}), out)
            self.assertEqual(report["modelRaces"], 0)
            self.assertNotIn("originalModel", detail)


if __name__ == "__main__":
    import unittest
    unittest.main()
