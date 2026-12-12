"""Intraday bias refresh (2026-12-13).

The morning original generation is gated to once per date, so
its step-3 bias call (today's same-course results first) froze
at generation time — on 2026-12-12, 11:27 — and afternoon
races never saw the bias measured from the races run after
that.  ``arvexq_original_bias_refresh`` recomputes ONLY the
bias of races that have not started yet, from the results the
packs carry now, and grafts the updated blocks onto the packs.
These tests pin the safety shape: started and resulted races
keep the bias they were published with, empty-bias blocks are
left alone, marks and horses are never touched, and a second
pass changes nothing.
"""
from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import arvexq_original_bias_refresh as refresh

JST = timezone(timedelta(hours=9))
DATE = "2026-12-12"
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=JST)

HIST_BIAS = {"frontBack": "neutral", "frontBackSource": "history",
             "innerOuter": "neutral", "innerOuterSource": "history",
             "todayRaces": 0}


def _rid(n):
    return f"jra-{DATE}-東京-{n:02d}"


def _finishers_front():
    """Eight finishers; the top 3 all led early (front bias),
    drawn 1 / 4 / 7 so neither inner nor outer reaches a call."""
    fins = []
    for fin in range(1, 9):
        no = (1, 4, 7, 2, 3, 5, 6, 8)[fin - 1]
        cp = 1 if fin <= 3 else 6
        fins.append({"finish": fin, "horseNumber": no,
                     "cornerPositions": [cp, cp, cp, cp]})
    return fins


def _detail(rid, start, resulted=False):
    det = {"id": rid, "circuit": "中央", "track": "東京",
           "surface": "芝", "distance": 1600, "date": DATE,
           "startTime": start,
           "horses": [{"horseNumber": 1}, {"horseNumber": 2}]}
    if resulted:
        det["result"] = {"status": "確定",
                         "finishers": _finishers_front()}
    return det


def _block(bias):
    return {"version": "original-v2", "label": "オリジナル",
            "method": "arvexq-original-model-v1",
            "generation": "model", "oddsUsed": False,
            "bias": copy.deepcopy(bias),
            "scenario": {}, "ticketPlan": {},
            "horses": [
                {"horseNumber": 1, "mark": "◎", "abilityRank": 1,
                 "probability": 0.4, "reasons": []},
                {"horseNumber": 2, "mark": "○", "abilityRank": 2,
                 "probability": 0.3, "reasons": []},
                {"horseNumber": 3, "mark": "▲", "abilityRank": 3,
                 "probability": 0.2, "reasons": []}]}


class BiasRefreshTest(TestCase):
    def _setup(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        res_dir = root / "rewrite" / "data" / "original_researched"
        res_dir.mkdir(parents=True)
        (root / "rewrite" / "data" / "research" / "results").mkdir(
            parents=True)
        out_dir = root / "arvexq" / "ui" / "static" / "api-static"
        race_dir = out_dir / "race"
        race_dir.mkdir(parents=True)
        # Two resulted feeders at the same course/surface, plus
        # the four researched races in four different states.
        details = {
            _rid(1): _detail(_rid(1), "10:00", resulted=True),
            _rid(2): _detail(_rid(2), "10:30", resulted=True),
            _rid(3): _detail(_rid(3), "14:00"),   # target
            _rid(4): _detail(_rid(4), "11:00"),   # already started
            _rid(5): _detail(_rid(5), "09:00", resulted=True),
            _rid(6): _detail(_rid(6), "15:00"),   # empty bias
        }
        for rid, det in details.items():
            (race_dir / f"{rid}.json").write_text(
                json.dumps({"detail": det}, ensure_ascii=False),
                encoding="utf-8")
        body = {"date": DATE, "version": "original-researched-v1",
                "generator": "arvexq-original-model-v1",
                "races": {_rid(3): _block(HIST_BIAS),
                          _rid(4): _block(HIST_BIAS),
                          _rid(5): _block(HIST_BIAS),
                          _rid(6): _block({})}}
        (res_dir / f"{DATE}.json").write_text(
            json.dumps(body, ensure_ascii=False, indent=1),
            encoding="utf-8")
        return root, res_dir, race_dir

    def _researched(self, res_dir):
        return json.loads((res_dir / f"{DATE}.json").read_text(
            encoding="utf-8"))

    def test_refresh_updates_only_the_unstarted_race(self):
        root, res_dir, race_dir = self._setup()
        before = self._researched(res_dir)["races"]
        report = refresh.refresh_day(DATE, root=root, now=NOW)
        self.assertEqual(report["updated"], 1)
        races = self._researched(res_dir)["races"]
        target = races[_rid(3)]
        self.assertEqual(target["bias"]["frontBack"], "front")
        self.assertEqual(target["bias"]["frontBackSource"], "today")
        self.assertEqual(target["bias"]["todayRaces"], 3)
        self.assertEqual(target["bias"]["innerOuter"], "neutral")
        self.assertEqual(target["bias"]["innerOuterSource"], "history")
        self.assertEqual(target["biasRefreshedAt"],
                         NOW.isoformat(timespec="seconds"))
        # Everything but the bias is byte-identical in the block.
        for key in ("horses", "scenario", "ticketPlan", "method"):
            self.assertEqual(target[key], before[_rid(3)][key])
        # Started, resulted and empty-bias races are untouched.
        for rid in (_rid(4), _rid(5), _rid(6)):
            self.assertEqual(races[rid], before[rid])
        # The graft carried the new bias onto the target pack.
        pack = json.loads((race_dir / f"{_rid(3)}.json").read_text(
            encoding="utf-8"))
        self.assertEqual(pack["detail"]["fourPillar"]["bias"],
                         target["bias"])

    def test_second_pass_is_a_no_op(self):
        root, res_dir, _ = self._setup()
        refresh.refresh_day(DATE, root=root, now=NOW)
        report = refresh.refresh_day(DATE, root=root, now=NOW)
        self.assertEqual(report["updated"], 0)

    def test_missing_researched_file_is_quiet(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        report = refresh.refresh_day(DATE, root=Path(tmp.name),
                                     now=NOW)
        self.assertEqual(report["updated"], 0)
        self.assertEqual(report["races"], 0)
