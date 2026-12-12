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

# ------------------------------------------------------------------
# Owner-approved mark measures (2026-12-13, 印の処置 1 and 2).
#
# The owner's mark standard: ◎ is the horse most certain to
# finish in the top 3; the other marks belong on horses that
# finish on the board (top 5).  Verified on 12,076 NAR races:
# a materials-only ◎ reached the top 3 at 55.0% against 74.6%
# for the market favourite, and a materials-only top-5 frame
# hit the board at 66.1% against 70.4% for the odds frame.
# So at attach time — never inside the reading itself, and
# never by changing any probability — two build-side guards
# keep the researched marks honest to that standard:
#
# 1. Honmei top-3 guard (HONMEI_TOP3_BAND).  The reading stays
#    odds-free: oddsUsed=False is still required and still
#    means the reading never saw odds.  The guard only reads
#    the pack horses' top3Probability field — the issued top-3
#    rate, NOT raw odds (where that rate is engine-derived it
#    stays stamped uncalibrated upstream; the guard reads the
#    field and changes no number).  If a horse carrying a
#    top-5 mark beats the ◎'s top3Probability by more than
#    the band, the two swap marks: the materials reading may
#    reorder near-equals — that is what the band is for — but
#    may not lift a longshot to ◎ on materials alone.  A top-3
#    leader carrying no top-5 mark is never given one here;
#    the gap is recorded on the block as honmeiTop3Guard and
#    left to the reading side.
#
# 2. Material-insert cap (MAX_MATERIAL_INSERTS).  A "material
#    insert" is a horse carrying a top-5 mark (○▲△☆; the ◎ is
#    guard 1's business) that sits outside the field's top
#    MATERIAL_INSERT_BASE by top3Probability.  At most
#    MAX_MATERIAL_INSERTS inserts keep a top-5 mark and carry
#    materialInsert=True; the rest are demoted to 押 (still
#    marked, outside the top-5 frame).  The base horses the
#    inserts displaced are recorded on the block as
#    materialInsertCap.droppedBase, so the nightly review can
#    score inserts against the base horses they kept out.
#
# Both guards fail soft: without a usable top3Probability for
# the horses involved they change nothing.
HONMEI_TOP3_BAND = 0.05
MAX_MATERIAL_INSERTS = 2
MATERIAL_INSERT_BASE = 5
GUARD_TOP5_MARKS = ("○", "▲", "△", "☆")
INSERT_DEMOTED_MARK = "押"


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


def _no(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _top3_by_no(detail: dict) -> dict:
    """horseNumber -> the pack's issued top3Probability.

    This reads the probability field only; raw odds are never
    an input to anything in this module."""
    out = {}
    for h in detail.get("horses") or []:
        if not isinstance(h, dict):
            continue
        no = _no(h.get("horseNumber"))
        v = h.get("top3Probability")
        if no is not None and isinstance(v, (int, float)) \
                and 0 < v <= 1:
            out[no] = float(v)
    return out


def _apply_honmei_top3_guard(block: dict, top3: dict) -> bool:
    """印の処置1: swap ◎ onto the strongest marked top-3 horse
    when it beats the reading's ◎ by more than the band.
    Returns True when a swap happened."""
    horses = [h for h in (block.get("horses") or [])
              if isinstance(h, dict)]
    honmei = next((h for h in horses if h.get("mark") == "◎"), None)
    if honmei is None:
        return False
    hno = _no(honmei.get("horseNumber"))
    if hno is None or hno not in top3:
        return False
    marked = [(top3[_no(h.get("horseNumber"))], _no(h.get("horseNumber")), h)
              for h in horses
              if h is not honmei and h.get("mark") in GUARD_TOP5_MARKS
              and _no(h.get("horseNumber")) in top3]
    if marked:
        _, bno, brow = max(marked)
        if top3[bno] - top3[hno] > HONMEI_TOP3_BAND:
            brow["mark"], honmei["mark"] = "◎", brow["mark"]
            block["honmeiTop3Guard"] = {
                "applied": True, "basis": "pack-top3Probability",
                "band": HONMEI_TOP3_BAND, "from": hno, "to": bno,
                "top3From": round(top3[hno], 4),
                "top3To": round(top3[bno], 4)}
            return True
    # No swap: if the field's outright top-3 leader is an
    # unmarked longshot the reading lifted nothing — record
    # the gap instead of inventing a mark for it.
    leader = max(top3, key=lambda no: (top3[no], -no))
    if leader != hno and top3[leader] - top3[hno] > HONMEI_TOP3_BAND:
        block["honmeiTop3Guard"] = {
            "applied": False, "basis": "pack-top3Probability",
            "band": HONMEI_TOP3_BAND, "from": hno, "leader": leader,
            "top3From": round(top3[hno], 4),
            "top3Leader": round(top3[leader], 4),
            "reason": "top-3 leader carries no top-5 mark; "
                      "left to the reading"}
    return False


def _apply_material_insert_cap(block: dict, top3: dict) -> int:
    """印の処置2: cap material inserts at MAX_MATERIAL_INSERTS.
    Returns the number of demoted inserts."""
    if len(top3) <= MATERIAL_INSERT_BASE:
        return 0
    horses = [h for h in (block.get("horses") or [])
              if isinstance(h, dict)]
    ranked = sorted(top3, key=lambda no: (-top3[no], no))
    base = set(ranked[:MATERIAL_INSERT_BASE])
    inserts = [h for h in horses
               if h.get("mark") in GUARD_TOP5_MARKS
               and _no(h.get("horseNumber")) in top3
               and _no(h.get("horseNumber")) not in base]
    inserts.sort(key=lambda h: -top3[_no(h.get("horseNumber"))])
    kept, excess = inserts[:MAX_MATERIAL_INSERTS], \
        inserts[MAX_MATERIAL_INSERTS:]
    for h in kept:
        h["materialInsert"] = True
    for h in excess:
        h["mark"] = INSERT_DEMOTED_MARK
        h["materialInsertDemoted"] = True
    marked_nos = {_no(h.get("horseNumber")) for h in horses
                  if h.get("mark") in GUARD_TOP5_MARKS + ("◎",)}
    block["materialInsertCap"] = {
        "maxInserts": MAX_MATERIAL_INSERTS,
        "baseSize": MATERIAL_INSERT_BASE,
        "keptInserts": [_no(h.get("horseNumber")) for h in kept],
        "demoted": [_no(h.get("horseNumber")) for h in excess],
        "droppedBase": [no for no in ranked[:MATERIAL_INSERT_BASE]
                        if no not in marked_nos]}
    return len(excess)


def attach_researched_original(model, out_dir: Path) -> dict:
    """Attach the researched reading as the race's original —
    and nothing else.  Races without a reading end up with no
    original keys at all.  Fail-soft: any problem leaves the
    model untouched."""
    report = {"races": 0, "horses": 0, "stripped": 0, "outOfScope": 0,
              "honmeiSwaps": 0, "insertDemotions": 0}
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
            # 印の処置 1 and 2 (2026-12-13): the honmei top-3
            # guard and the material-insert cap run on the
            # block before the derived views are built, so
            # every original-derived view agrees with the
            # guarded marks.  Probabilities are never changed.
            top3 = _top3_by_no(detail)
            if top3:
                if _apply_honmei_top3_guard(block, top3):
                    report["honmeiSwaps"] += 1
                report["insertDemotions"] += \
                    _apply_material_insert_cap(block, top3)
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
        return {"races": 0, "horses": 0, "stripped": 0, "outOfScope": 0,
                "honmeiSwaps": 0, "insertDemotions": 0}
    if report["races"] or report["stripped"] or report["outOfScope"]:
        print("STATIC_API_RESEARCHED_ORIGINAL", date,
              "races", report["races"], "horses", report["horses"],
              "stripped", report["stripped"],
              "outOfScope", report["outOfScope"],
              "honmeiSwaps", report["honmeiSwaps"],
              "insertDemotions", report["insertDemotions"])
    return report
