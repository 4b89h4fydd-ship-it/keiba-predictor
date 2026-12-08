#!/usr/bin/env python3
"""Researched original view — the owner's procedure, read horse
by horse.  This is the ONLY original the packs carry.

User order (2026-12-06, ~/workspace/original-method/PROCEDURE.md):
the original (オリジナル) is not a formula.  The owner ran the
procedure by hand on the Champions Cup and the result — marks
with a reason per horse along the procedure's steps, the
eliminations named, the ticket in the step-7 shape — is the
acceptance standard ("一頭ずつやらな意味ないねん").  The
computed approximation in arvexq_four_pillar.py cannot read a
stable comment's content, knows nothing of a retirement race or
the training, and deals a fixed five marks.

Later the same night the owner abolished that approximation as
a fallback ("機械版はいらん。調べた版だけでいい"): a race the
reading has not covered carries NO original at all — the block
is absent, never filled in by the computed version — and the
reading itself is expected to cover every race ("そんなんない
やろ": a missing race is a gap in the morning's generation, to
be reported and retried there, not papered over here).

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

This module is the build-side half.  At the final point of the
static build, every detail whose race id has a researched block
gets that block as its fourPillar, and the derived views
(おすすめ and the combined marks) are rebuilt from the
researched marks so every original-derived view on the card
agrees.  Every other detail has any original-shaped keys
removed, so no computed block can reach a pack even if one
arrives on an input payload.  A researched block carries
generation="researched" and method
"owner-procedure-researched-v1" on its face.  A block that
claims odds were used, or has no horses, is refused.

Odds are never an input to the reading.  The block is
display-only: it never feeds back into the issued forecast, the
marks, the bets or any post.  Fail-soft throughout: any problem
leaves the model untouched and never fails a build.

Scope gate (2026-12-07, owner decision): the original is now
generated only for the day's target races — JRA: 厳選 / 重賞 /
WIN5 targets; NAR: 厳選 / 高知ファイナル / 重賞 / トリプル馬単
targets on carryover days only (see
scripts/arvexq_original_scope.py).  When a scope file exists
for the date (rewrite/data/original_scope/<date>.json), a
researched block for an out-of-scope race is NOT attached —
the race is stripped like an unread one, so the published
scope is exactly the decided scope even if a reading was
committed for a wider set.  When no scope file exists the
previous behaviour is kept (every usable reading attaches),
so a day whose scope generation failed still publishes its
originals rather than none.  Attached races also carry their
scope categories as detail["originalScope"].
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

DATA_VERSION = "original-researched-v1"

# Keys that make up the original and everything derived from it.
# A race with no researched reading carries none of them.
ORIGINAL_KEYS = ("fourPillar", "recommended", "combinedMarks",
                 "mixedMarks")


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


def _scope_dir(out_dir: Path):
    here = out_dir.resolve()
    for cand in (here, *here.parents):
        res = cand / "rewrite" / "data" / "original_scope"
        if res.is_dir():
            return res
    return None


def _load_scope(scope_dir: Path, date: str) -> dict | None:
    """The day's scope races, or None when no scope file exists
    (the caller then keeps the pre-2026-12-07 behaviour)."""
    try:
        d = json.loads((scope_dir / f"{date}.json").read_text(
            encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(d, dict) or str(d.get("date") or "") != date:
        return None
    races = d.get("races")
    return races if isinstance(races, dict) else None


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
    """Attach the researched reading as the race's original —
    and nothing else.  Races without a reading end up with no
    original keys at all.  Fail-soft: any problem leaves the
    model untouched."""
    report = {"races": 0, "horses": 0, "stripped": 0, "outOfScope": 0}
    date = str(getattr(model, "date", "") or "")
    if not (len(date) == 10 and date[4] == "-" and date[7] == "-"):
        return report
    try:
        details = getattr(model, "details", None) or {}
        data_dir = _data_dir(out_dir)
        races = _load_day(data_dir, date) if data_dir else {}
        scope_dir = _scope_dir(out_dir)
        scope = _load_scope(scope_dir, date) if scope_dir else None
        import arvexq_four_pillar as fp
        for rid, detail in details.items():
            if not isinstance(detail, dict):
                continue
            block = races.get(str(rid)) or races.get(
                str(detail.get("id") or ""))
            scope_info = None
            if scope is not None:
                scope_info = scope.get(str(rid)) or scope.get(
                    str(detail.get("id") or ""))
                if not (isinstance(scope_info, dict)
                        and scope_info.get("inScope")):
                    # Out of the day's scope: since 2026-12-08 (owner:
                    # the app shows every race, original only) the
                    # original is attached to every race it was
                    # computed for; the scope still decides what is
                    # posted, and out-of-scope races carry no
                    # originalScope categories.
                    scope_info = None
                    report["outOfScope"] += 1
            if not _usable(block):
                # No reading for this race: no original.  Strip
                # anything original-shaped so a computed block
                # can never reach the pack as a stand-in.
                for key in ORIGINAL_KEYS:
                    if key in detail:
                        detail.pop(key, None)
                        report["stripped"] += 1
                continue
            block = copy.deepcopy(block)
            detail["fourPillar"] = block
            if isinstance(scope_info, dict):
                detail["originalScope"] = scope_info.get("categories") or []
            report["races"] += 1
            report["horses"] += len(block["horses"])
            # The derived views are built from the researched
            # marks so the card stays consistent; if one cannot
            # be built, the stale copy goes too.
            rec = fp.build_recommended(detail, block)
            if rec is not None:
                detail["recommended"] = rec
            else:
                detail.pop("recommended", None)
            combined = fp.build_combined_marks(detail, block)
            if combined is not None:
                detail["combinedMarks"] = combined
            else:
                detail.pop("combinedMarks", None)
            detail.pop("mixedMarks", None)
    except Exception as exc:  # the original view never blocks a build
        print("STATIC_API_RESEARCHED_ORIGINAL_WARN", repr(exc))
        return {"races": 0, "horses": 0, "stripped": 0, "outOfScope": 0}
    if report["races"] or report["stripped"] or report["outOfScope"]:
        print("STATIC_API_RESEARCHED_ORIGINAL", date,
              "races", report["races"], "horses", report["horses"],
              "stripped", report["stripped"],
              "outOfScope", report["outOfScope"])
    return report
