"""Kochi keshi guard (2026-12-13).

Owner: "消しと判定した馬に、なぜ○の印が入っているのか" —
the Kochi 「消し」 flag (arvexq_kochi_flags.py: the rider ran
the horse down in the official post-race comment at its last
Kochi start) and the marks were dealt by separate lanes that
never met, so a flagged runner could still carry a mark.  At
attach time the two are reconciled: a flagged runner keeps
no mark in either forecast, its mark passes to the next
runner in that forecast's own probability order, and no
probability ever changes.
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

DATE = "2026-12-13"
RID = "nar-2026-12-13-高知-12"


def _block():
    return {
        "version": "original-v2",
        "label": "オリジナル",
        "method": "arvexq-original-model-v1",
        "generation": "model",
        "oddsUsed": False,
        "horses": [
            {"horseNumber": 1, "probability": 0.11, "mark": "▲"},
            {"horseNumber": 2, "probability": 0.10, "mark": "△"},
            {"horseNumber": 3, "probability": 0.09, "mark": "△"},
            {"horseNumber": 4, "probability": 0.26, "mark": "○"},
            {"horseNumber": 5, "probability": 0.27, "mark": "◎"},
            {"horseNumber": 6, "probability": 0.06, "mark": ""},
            {"horseNumber": 12, "probability": 0.01, "mark": ""},
        ],
        "ticketPlan": {"type": "本線＋穴"},
    }


def _detail():
    win = {"1": 0.097, "2": 0.1784, "3": 0.0778, "4": 0.1345,
           "5": 0.2977, "6": 0.0709, "12": 0.0125}
    top3 = {"1": 0.3166, "2": 0.4684, "3": 0.2723, "4": 0.3929,
            "5": 0.621, "6": 0.2552, "12": 0.0735}
    return {
        "id": RID,
        "date": DATE,
        "horses": [{"horseNumber": n} for n in (1, 2, 3, 4, 5, 6, 12)],
        "predictionMarks": [
            {"horseNumber": 5, "mark": "◎", "winProbability": 0.2977,
             "attention": True},
            {"horseNumber": 2, "mark": "○", "winProbability": 0.1784},
            {"horseNumber": 4, "mark": "▲", "winProbability": 0.1345,
             "attention": True},
            {"horseNumber": 1, "mark": "△", "winProbability": 0.097},
            {"horseNumber": 3, "mark": "☆", "winProbability": 0.0778},
        ],
        "prediction": {
            "stages": {
                "probability": {"value": {"win": win, "top3": top3}},
                "marks": {"value": {"orderedWinCandidates": [5, 2, 4, 1, 3]}},
            },
            "predictionMarks": [
                {"horseNumber": 5, "mark": "◎", "winProbability": 0.2977,
                 "attention": True},
                {"horseNumber": 2, "mark": "○", "winProbability": 0.1784},
                {"horseNumber": 4, "mark": "▲", "winProbability": 0.1345,
                 "attention": True},
                {"horseNumber": 1, "mark": "△", "winProbability": 0.097},
                {"horseNumber": 3, "mark": "☆", "winProbability": 0.0778},
            ],
        },
        "unifiedForecast": {
            "marks": [
                {"horseNumber": 5, "markSymbol": "◎",
                 "winProbability": 0.2977, "top3Probability": 0.621,
                 "reason": "勝率推定29.8%・3着内推定62.1%（未校正）",
                 "attention": True},
                {"horseNumber": 2, "markSymbol": "○",
                 "winProbability": 0.1784, "top3Probability": 0.4684,
                 "reason": "勝率推定17.8%・3着内推定46.8%（未校正）"},
                {"horseNumber": 4, "markSymbol": "▲",
                 "winProbability": 0.1345, "top3Probability": 0.3929,
                 "reason": "勝率推定13.5%・3着内推定39.3%（未校正）",
                 "attention": True},
                {"horseNumber": 1, "markSymbol": "△",
                 "winProbability": 0.097, "top3Probability": 0.3166,
                 "reason": "勝率推定9.7%・3着内推定31.7%（未校正）"},
                {"horseNumber": 3, "markSymbol": "☆",
                 "winProbability": 0.0778, "top3Probability": 0.2723,
                 "reason": "勝率推定7.8%・3着内推定27.2%（未校正）"},
            ],
        },
    }


class KeshiBlockGuardTest(TestCase):
    def test_flagged_runner_loses_mark_and_next_is_promoted(self):
        block = _block()
        stripped = ro._apply_keshi_guard_block(block, {4, 12})
        self.assertEqual(stripped, [4])
        marks = {h["horseNumber"]: h["mark"] for h in block["horses"]
                 if h["mark"]}
        # ○ passes 4 -> 1, ▲ 1 -> 2, △ stays with 3 and reaches 6;
        # the dealt pattern (◎○▲△△) is preserved, #4/#12 bare.
        self.assertEqual(marks, {5: "◎", 1: "○", 2: "▲", 3: "△",
                                 6: "△"})
        self.assertEqual(block["keshiGuard"]["stripped"], [4])

    def test_probabilities_never_change(self):
        block = _block()
        before = {h["horseNumber"]: h["probability"]
                  for h in block["horses"]}
        ro._apply_keshi_guard_block(block, {4, 12})
        after = {h["horseNumber"]: h["probability"]
                 for h in block["horses"]}
        self.assertEqual(before, after)

    def test_no_flagged_mark_no_change(self):
        block = _block()
        self.assertEqual(ro._apply_keshi_guard_block(block, {12}), [])
        self.assertNotIn("keshiGuard", block)


class KeshiPredictionGuardTest(TestCase):
    def test_flagged_runner_loses_mark_and_views_sync(self):
        detail = _detail()
        stripped = ro._apply_keshi_guard_prediction(detail, {4, 12})
        self.assertEqual(stripped, [4])
        pm = [(m["horseNumber"], m["mark"])
              for m in detail["predictionMarks"]]
        self.assertEqual(pm, [(5, "◎"), (2, "○"), (1, "▲"),
                              (3, "△"), (6, "☆")])
        self.assertEqual(detail["prediction"]["predictionMarks"],
                         detail["predictionMarks"])
        self.assertEqual(
            detail["prediction"]["stages"]["marks"]["value"]
            ["orderedWinCandidates"], [5, 2, 1, 3, 6])
        uf = [(m["horseNumber"], m["markSymbol"])
              for m in detail["unifiedForecast"]["marks"]]
        self.assertEqual(uf, pm)
        # The promoted #6 carries its own probabilities.
        six = next(m for m in detail["unifiedForecast"]["marks"]
                   if m["horseNumber"] == 6)
        self.assertEqual(six["winProbability"], 0.0709)
        self.assertEqual(six["top3Probability"], 0.2552)


class KeshiAttachTest(TestCase):
    def test_attach_reconciles_flags_and_marks(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            out = root / "arvexq" / "ui" / "static" / "api-static"
            out.mkdir(parents=True)
            data = root / "rewrite" / "data" / "original_researched"
            data.mkdir(parents=True)
            (data / f"{DATE}.json").write_text(json.dumps(
                {"date": DATE, "version": "original-researched-v1",
                 "races": {RID: _block()}}), encoding="utf-8")
            flags = out / "kochi-flags"
            flags.mkdir()
            (flags / f"{DATE}.json").write_text(json.dumps(
                {"date": DATE, "races": {RID: {
                    "4": {"flag": "消し",
                          "reason": "前走で騎手がダメ出し"}}}}),
                encoding="utf-8")
            detail = _detail()
            model = SimpleNamespace(date=DATE, details={RID: detail})
            report = ro.attach_researched_original(model, out)
            self.assertEqual(report["keshiOriginal"], 1)
            self.assertEqual(report["keshiPrediction"], 1)
            original = {h["horseNumber"]: h["mark"]
                        for h in detail["fourPillar"]["horses"]
                        if h["mark"]}
            self.assertEqual(original, {5: "◎", 1: "○", 2: "▲",
                                        3: "△", 6: "△"})
            combined = {e["horseNumber"]: e
                        for e in detail["combinedMarks"]["horses"]}
            self.assertNotIn(4, combined)
            self.assertEqual(combined[1]["originalMark"], "○")
            self.assertEqual(combined[1]["marketMark"], "▲")
            self.assertEqual(combined[6]["marketMark"], "☆")
