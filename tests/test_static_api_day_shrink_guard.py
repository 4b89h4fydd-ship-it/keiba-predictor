"""Day-listing shrink guard for the static API pack builder.

2026-12-03 incident: a day-ahead full build ran while only a fraction
of the day's official entries had been published (2 of 36 races) and
replaced the day listing with that partial set; the morning compose
then treated the partial day as the whole day.  The day listing must
never shrink: a smaller incoming full build keeps the existing larger
listing (and index entry) and reports the block, while still
refreshing the detail packs of the races it does carry.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts import arvexq_static_api_build as b

DATE = "2026-12-03"
RID1 = f"nar-{DATE}-大井-01"
RID2 = f"nar-{DATE}-園田-01"
RID3 = f"nar-{DATE}-笠松-01"


def detail(rid, track):
    return {
        "id": rid, "date": DATE, "track": track, "raceNumber": 1,
        "horses": [{"horseNumber": 1, "name": "甲"},
                   {"horseNumber": 2, "name": "乙"}],
        "predictionMarks": [{"mark": "◎", "horseNumber": 1}],
        "recommendedBets": [{"type": "単勝", "horseNumbers": [1]}],
        "preparedMeta": {"diagnosisReady": True},
    }


def summary(rid, track):
    return {"id": rid, "date": DATE, "circuit": "地方", "track": track,
            "raceNumber": 1, "startTime": "10:00", "title": "1R",
            "surface": "ダート", "distance": 1400, "weather": "晴",
            "condition": "良", "volatility": {"label": "", "score": None},
            "raceStatus": "", "updatedAtEpoch": 0}


def payload(rids):
    tracks = {RID1: "大井", RID2: "園田", RID3: "笠松"}
    return {
        "summaries": [summary(r, tracks[r]) for r in rids],
        "details": [detail(r, tracks[r]) for r in rids],
        "odds_current": [],
        "meta": {"race_count": len(rids), "sync_date": DATE},
    }


def build_to(pl, out):
    model = b.detect_model(pl)
    return b.build(model, Path(out), "2026-12-03T06:00:00+09:00")


class DayShrinkGuardTests(unittest.TestCase):
    def test_smaller_full_build_keeps_existing_listing(self):
        with tempfile.TemporaryDirectory() as td:
            first = build_to(payload([RID1, RID2, RID3]), td)
            self.assertFalse(first["shrinkBlocked"])
            second = build_to(payload([RID1]), td)
            self.assertTrue(second["shrinkBlocked"])
            day = json.loads((Path(td) / "day" / f"{DATE}.json").read_text())
            self.assertEqual(day["raceCount"], 3)
            self.assertEqual({r["id"] for r in day["races"]}, {RID1, RID2, RID3})
            index = json.loads((Path(td) / "index.json").read_text())
            self.assertEqual(index["dates"][DATE]["raceCount"], 3)

    def test_larger_build_still_replaces_listing(self):
        with tempfile.TemporaryDirectory() as td:
            build_to(payload([RID1]), td)
            result = build_to(payload([RID1, RID2, RID3]), td)
            self.assertFalse(result["shrinkBlocked"])
            day = json.loads((Path(td) / "day" / f"{DATE}.json").read_text())
            self.assertEqual(day["raceCount"], 3)
            self.assertEqual(day["venues"], ["園田", "大井", "笠松"])

    def test_first_build_of_a_date_is_not_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            result = build_to(payload([RID1]), td)
            self.assertFalse(result["shrinkBlocked"])
            day = json.loads((Path(td) / "day" / f"{DATE}.json").read_text())
            self.assertEqual(day["raceCount"], 1)


if __name__ == "__main__":
    unittest.main()
