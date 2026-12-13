"""Static API pack builder: original carry-over guard.

Regression for 2026-12-13: the day's original was grafted onto
the packs at 11:22 JST, the 11:44 result-ingest build stripped
it again (its model carried the race without an original and
the researched attach deletes original keys for races its
reading file does not cover in that run), and the 12:25
original lane re-grafted it — the app flipped between original
and no-original on every pack update.  Every other published
block type already had a carry-over guard; the original now
has one too.  Only a stamped, usable published block is a
source: the abolished computed approximation never qualifies,
and a race never published gains nothing.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts import arvexq_static_api_build as b

DATE = "2026-12-13"
RID = f"jra-{DATE}-中京-01"
RID2 = f"jra-{DATE}-中京-02"


def summary(rid):
    return {"id": rid, "date": DATE, "circuit": "中央", "track": "中京",
            "raceNumber": 1, "startTime": "09:40", "title": "2歳未勝利",
            "surface": "ダート", "distance": 1800, "weather": "曇",
            "condition": "稍重",
            "volatility": {"label": "", "score": None},
            "raceStatus": "", "updatedAtEpoch": 0}


def published_block():
    return {"version": "original-v2", "label": "オリジナル",
            "method": "arvexq-original-model-v1", "generation": "model",
            "oddsUsed": False,
            "horses": [{"horseNumber": 1, "mark": "◎"},
                       {"horseNumber": 2, "mark": "○"}],
            "ticketPlan": {"type": "複勝"}}


def write_pack(out_dir: Path, rid, detail):
    (out_dir / "day").mkdir(parents=True, exist_ok=True)
    (out_dir / "race").mkdir(parents=True, exist_ok=True)
    day_path = out_dir / "day" / f"{DATE}.json"
    day = {"date": DATE, "races": [summary(rid)]}
    if day_path.exists():
        day = json.loads(day_path.read_text(encoding="utf-8"))
        if rid not in [r["id"] for r in day["races"]]:
            day["races"].append(summary(rid))
    day_path.write_text(json.dumps(day, ensure_ascii=False),
                        encoding="utf-8")
    (out_dir / "race" / f"{rid}.json").write_text(
        json.dumps({"detail": detail}, ensure_ascii=False),
        encoding="utf-8")


def bare_detail(rid):
    return {"id": rid, "date": DATE, "track": "中京", "raceNumber": 1,
            "horses": [{"horseNumber": 1}, {"horseNumber": 2}]}


class OriginalCarryoverTest(unittest.TestCase):
    def test_published_original_grafted_onto_bare_incoming(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "api-static"
            prior = bare_detail(RID)
            prior["fourPillar"] = published_block()
            prior["recommended"] = {"version": "recommended-v1"}
            write_pack(out, RID, prior)
            model = b.DayModel(DATE)
            incoming = bare_detail(RID)
            model.details[RID] = incoming
            healed = b.carry_over_original_blocks(model, out)
            self.assertEqual(healed, [RID])
            self.assertEqual(incoming["fourPillar"], published_block())
            self.assertEqual(incoming["recommended"],
                             {"version": "recommended-v1"})

    def test_computed_block_is_never_a_source(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "api-static"
            prior = bare_detail(RID)
            prior["fourPillar"] = {
                "method": "owner-procedure-2026-12-06",
                "oddsUsed": False,
                "horses": [{"horseNumber": 1}, {"horseNumber": 2}]}
            write_pack(out, RID, prior)
            model = b.DayModel(DATE)
            incoming = bare_detail(RID)
            model.details[RID] = incoming
            self.assertEqual(b.carry_over_original_blocks(model, out), [])
            self.assertNotIn("fourPillar", incoming)

    def test_race_never_published_gains_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "api-static"
            prior = bare_detail(RID)
            prior["fourPillar"] = published_block()
            write_pack(out, RID, prior)
            model = b.DayModel(DATE)
            incoming = bare_detail(RID2)
            model.details[RID2] = incoming
            self.assertEqual(b.carry_over_original_blocks(model, out), [])
            self.assertNotIn("fourPillar", incoming)


if __name__ == "__main__":
    unittest.main()
