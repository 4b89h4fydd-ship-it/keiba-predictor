#!/usr/bin/env python3
"""Researched original view — the owner's procedure, read horse
by horse.

User order (2026-12-06, ~/workspace/original-method/PROCEDURE.md):
the original (オリジナル) is not a formula.  The owner ran the
procedure by hand on the Champions Cup and the result — marks
with a reason per horse along the procedure's steps, the
eliminations named, the ticket in the step-7 shape — is the
acceptance standard ("一頭ずつやらな意味ないねん").  The
computed approximation in arvexq_four_pillar.py cannot read a
stable comment's content, knows nothing of a retirement race or
the training, and deals a fixed five marks; it stays on only as
the fallback for races the reading did not reach.

The reading itself is done on the Muse side every morning
after the packs are issued: every runner of every race is read
one by one (last five runs — who beat it by how much and in what
class — distance / course / going aptitude, the rider's form
and course record, the stable comment read for what it says,
retirement-race and training colour), the race is walked
through the procedure (shape from the horses that go for the
lead, the course bias, the per-horse diagnosis, the overlay,
the one-step fine adjustment), and the result is committed as
one data file per date:

    rewrite/data/original_researched/<date>.json
    {"date": "<date>", "version": "original-researched-v1",
     "races": {"<raceId>": <fourPillar block>, ...}}

This module is the build-side half.  At the same final point as
attach_four_pillar, right after it, every detail whose race id
has a researched block gets that block in place of the computed
one, and the derived views (おすすめ and the mixed marks) are
rebuilt from the researched marks so every original-derived
view on the card agrees.  A researched block carries
generation="researched" and method
"owner-procedure-researched-v1" on its face; every computed
block left in place is stamped generation="mechanical-fallback"
by this attach, so a reader of the pack can always tell which
of the two produced a race's original.  A block that claims
odds were used, or has no horses, is refused.

Odds are never an input to the reading.  The block is
display-only: it never feeds back into the issued forecast, the
marks, the bets or any post.  Fail-soft throughout: any problem
leaves the computed blocks untouched and never fails a build.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

DATA_VERSION = "original-researched-v1"


def _data_dir(out_dir: Path):
    here = out_dir.resolve()
    for cand in (here, *here.parents):
        res = cand / "rewrite" / "data" / "original_researched"
        if res.is_dir():
            return res
    return None


def _load_day(data_dir: Path, date: str) -> dict:
    try:
        d = json.loads((data_dir / f"{date}.json").read_text(
            encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(d, dict) or str(d.get("date") or "") != date:
        return {}
    races = d.get("races")
    return races if isinstance(races, dict) else {}


def _usable(block: Any) -> bool:
    """A researched block is used only if it is plainly what it
    claims to be: a full field of read horses, odds never used."""
    if not isinstance(block, dict):
        return False
    if block.get("oddsUsed") is not False:
        return False
    horses = block.get("horses")
    return isinstance(horses, list) and len(horses) >= 2


def attach_researched_original(model, out_dir: Path) -> dict:
    """Replace computed fourPillar blocks with researched ones.
    Fail-soft: any problem leaves the model untouched."""
    report = {"races": 0, "horses": 0}
    date = str(getattr(model, "date", "") or "")
    if not (len(date) == 10 and date[4] == "-" and date[7] == "-"):
        return report
    try:
        details = getattr(model, "details", None) or {}
        # Stamp every computed block first: even on a date with
        # no researched file at all, the pack says plainly that
        # its originals are the mechanical fallback.
        for detail in details.values():
            if not isinstance(detail, dict):
                continue
            current = detail.get("fourPillar")
            if isinstance(current, dict) and not current.get("generation"):
                current["generation"] = "mechanical-fallback"
        data_dir = _data_dir(out_dir)
        if data_dir is None:
            return report
        races = _load_day(data_dir, date)
        if not races:
            return report
        import arvexq_four_pillar as fp
        for rid, detail in details.items():
            if not isinstance(detail, dict):
                continue
            block = races.get(str(rid)) or races.get(
                str(detail.get("id") or ""))
            if not _usable(block):
                continue
            block = copy.deepcopy(block)
            detail["fourPillar"] = block
            report["races"] += 1
            report["horses"] += len(block["horses"])
            # The derived views were built from the computed
            # block a moment ago; rebuild them from the
            # researched marks so the card stays consistent.
            rec = fp.build_recommended(detail, block)
            if rec is not None:
                detail["recommended"] = rec
            combined = getattr(fp, "build_combined_marks", None)
            if combined is not None:
                cm = combined(detail, block)
                if cm is not None:
                    detail["combinedMarks"] = cm
            else:
                mixed = fp.build_mixed_marks(detail, block)
                if mixed is not None:
                    detail["mixedMarks"] = mixed
    except Exception as exc:  # the original view never blocks a build
        print("STATIC_API_RESEARCHED_ORIGINAL_WARN", repr(exc))
        return {"races": 0, "horses": 0}
    if report["races"]:
        print("STATIC_API_RESEARCHED_ORIGINAL", date,
              "races", report["races"], "horses", report["horses"])
    return report
