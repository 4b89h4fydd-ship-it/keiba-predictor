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
claims odds were used outside the one stamped model form
(marketBlend, owner 2026-12-15), or has no horses, is refused.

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

The new-format model block (2026-12-21) is separate from all of
the above: the model generator also writes its blocks to
rewrite/data/original_model/<date>.json, and every race with a
block there gets it as detail["originalModel"] — in or out of
scope, read or not — so the graded block (gradeRule / markRule /
going, per-horse grade / probability / top3Probability, marks
at most six) reaches the packs even on a day whose
original_researched file is a researched file.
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
# 1. Honmei top-3 guard (HONMEI_TOP3_BAND).  A researched
#    reading stays odds-free: for it, oddsUsed=False is still
#    required and still means the reading never saw odds.  A
#    model block may carry the stamped market average since
#    2026-12-15 (see _usable); the guard is unaffected either
#    way.  The guard only reads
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


def _model_dir(out_dir: Path):
    """The model original's own directory (rewrite/data/
    original_model), sibling of the researched one.  The
    new-format model block lives there so it exists even on a
    day whose original_researched file is a researched file."""
    here = out_dir.resolve()
    for cand in (here, *here.parents):
        res = cand / "rewrite" / "data" / "original_model"
        if res.is_dir():
            return res
    return None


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
    claims to be: a full field of read horses, and odds used
    only in the one stamped way (below)."""
    if not isinstance(block, dict):
        return False
    if block.get("oddsUsed") is not False:
        # 2026-12-15 (owner): the model original's marks are
        # dealt from the average of the market probability and
        # the model's own, so a model block stamped
        # marketBlend legitimately carries oddsUsed=True.  A
        # researched reading (the owner's procedure) still may
        # never use odds, and any other odds claim is refused.
        if not (block.get("marketBlend") is True
                and block.get("method") in PUBLISHED_ORIGINAL_METHODS):
            return False
    horses = block.get("horses")
    return isinstance(horses, list) and len(horses) >= 2


# Generation / method stamps of an original block that was
# actually generated and published (the researched reading or
# the netkeiba-model original).  A block carrying neither stamp
# is the abolished computed approximation (or a test stand-in)
# and is never a carry-over source.
PUBLISHED_ORIGINAL_GENERATIONS = ("researched", "model",
                                   "netkeiba-model")
PUBLISHED_ORIGINAL_METHODS = ("arvexq-original-model-v1",)


def _is_published_original(block: Any) -> bool:
    """True when a detail's existing fourPillar is a published
    original (usable, odds-free, and stamped by a real generator)."""
    if not _usable(block):
        return False
    return (block.get("generation") in PUBLISHED_ORIGINAL_GENERATIONS
            or block.get("method") in PUBLISHED_ORIGINAL_METHODS)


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


# ------------------------------------------------------------------
# Kochi keshi guard (2026-12-13, owner: "消しと判定した馬に、
# なぜ○の印が入っているのか").
#
# The Kochi 「消し」 flag (scripts/arvexq_kochi_flags.py — a
# runner whose rider ran it down in the official post-race
# comment at its last Kochi start) is published beside the
# packs (api-static/kochi-flags/<date>.json) and shown in the
# app, and it already keeps a runner out of the app's 狙い.
# But the flags and the marks were dealt by separate lanes
# that never met, so a flagged runner could still carry a
# mark (高知12R, 2026-12-13: ダノンファスト 「消し」 with
# original ○ / market ▲).  At attach time the two are
# reconciled, in the same spirit as 印の処置 1 and 2: a
# flagged runner keeps NO mark in either forecast; its mark
# passes to the next runner in that forecast's own
# probability order, preserving the exact mark pattern the
# forecast dealt.  Probabilities are never changed, and the
# reading itself is never edited — the guard runs on the
# attached copy only.  Fail-soft: no flags file, no change.
# ------------------------------------------------------------------

KESHI_FLAG = "消し"


def _kochi_flags_dir(out_dir: Path):
    here = out_dir.resolve()
    cands = [here / "kochi-flags", here / "api-static" / "kochi-flags"]
    cands += [cand / "arvexq" / "ui" / "static" / "api-static"
              / "kochi-flags" for cand in (here, *here.parents)]
    for cand in cands:
        if cand.is_dir():
            return cand
    return None


def _load_kochi_flags(out_dir: Path, date: str) -> dict:
    """{raceId: {horseNumber, ...}} from the day's published
    kochi-flags file; {} when there is none."""
    flags_dir = _kochi_flags_dir(out_dir)
    if flags_dir is None:
        return {}
    try:
        body = json.loads((flags_dir / f"{date}.json").read_text(
            encoding="utf-8"))
    except Exception:
        return {}
    races = body.get("races") if isinstance(body, dict) else None
    out: dict = {}
    if isinstance(races, dict):
        for rid, flags in races.items():
            if isinstance(flags, dict):
                nos = {no for no in (_no(k) for k in flags)
                       if no is not None}
                if nos:
                    out[str(rid)] = nos
    return out


def _prob_of(entry: dict) -> float:
    value = entry.get("probability")
    if not isinstance(value, (int, float)):
        value = entry.get("score")
    return float(value) if isinstance(value, (int, float)) else 0.0


def _apply_keshi_guard_block(block: dict, flagged: set) -> list:
    """Strip the original marks off flagged runners and pass
    them down the block's own probability order.  Returns the
    horse numbers whose marks were stripped."""
    horses = [h for h in (block.get("horses") or [])
              if isinstance(h, dict)]
    marked = [h for h in horses if str(h.get("mark") or "")]
    stripped = sorted({no for h in marked
                       if (no := _no(h.get("horseNumber"))) in flagged})
    if not stripped:
        return []
    pattern = [str(h["mark"]) for h in sorted(
        marked, key=lambda h: (-_prob_of(h),
                               _no(h.get("horseNumber")) or 0))]
    for h in marked:
        h["mark"] = ""
    pool = sorted(
        (h for h in horses
         if _no(h.get("horseNumber")) not in flagged),
        key=lambda h: (-_prob_of(h), _no(h.get("horseNumber")) or 0))
    for h, mark in zip(pool, pattern):
        h["mark"] = mark
    block["keshiGuard"] = {"flag": KESHI_FLAG, "stripped": stripped}
    return stripped


def _apply_keshi_guard_prediction(detail: dict, flagged: set) -> list:
    """Strip the issued forecast's marks off flagged runners
    and pass them down the issued win-probability order.
    predictionMarks (both copies), unifiedForecast.marks and
    the ordered candidates are kept in step.  Returns the
    horse numbers whose marks were stripped."""
    pm = [m for m in (detail.get("predictionMarks") or [])
          if isinstance(m, dict)
          and _no(m.get("horseNumber")) is not None]
    stripped = sorted({no for m in pm
                       if (no := _no(m.get("horseNumber"))) in flagged})
    if not stripped:
        return []
    pred = detail.get("prediction") or {}
    stages = pred.get("stages") or {}
    prob = ((stages.get("probability") or {}).get("value") or {})
    win = {no: float(v) for k, v in (prob.get("win") or {}).items()
           if (no := _no(k)) is not None
           and isinstance(v, (int, float))}
    if not win:
        return []
    top3 = {no: float(v) for k, v in (prob.get("top3") or {}).items()
            if (no := _no(k)) is not None
            and isinstance(v, (int, float))}
    ranked = sorted(pm, key=lambda m: (
        -(m.get("winProbability") or win.get(
            _no(m.get("horseNumber")), 0.0)),
        _no(m.get("horseNumber"))))
    pattern = [(str(m.get("mark") or ""), bool(m.get("attention")))
               for m in ranked]
    pool = sorted((no for no in win if no not in flagged),
                  key=lambda no: (-win[no], no))
    dealt = []
    for no, (mark, attention) in zip(pool, pattern):
        entry = {"horseNumber": no, "mark": mark,
                 "winProbability": win[no]}
        if attention:
            entry["attention"] = True
        dealt.append(entry)
    detail["predictionMarks"] = copy.deepcopy(dealt)
    if isinstance(pred.get("predictionMarks"), list):
        pred["predictionMarks"] = copy.deepcopy(dealt)
    marks_stage = ((stages.get("marks") or {}).get("value") or {})
    if isinstance(marks_stage, dict) \
            and isinstance(marks_stage.get("orderedWinCandidates"), list):
        marks_stage["orderedWinCandidates"] = [
            e["horseNumber"] for e in dealt]
    uf = detail.get("unifiedForecast") or {}
    if isinstance(uf.get("marks"), list):
        old = {_no(m.get("horseNumber")): m
               for m in uf["marks"] if isinstance(m, dict)}
        synced = []
        for e in dealt:
            no = e["horseNumber"]
            base = old.get(no)
            if base is not None:
                base = copy.deepcopy(base)
                base["markSymbol"] = e["mark"]
                if e.get("attention"):
                    base["attention"] = True
                else:
                    base.pop("attention", None)
                synced.append(base)
            else:
                entry = {"horseNumber": no, "markSymbol": e["mark"],
                         "winProbabilityRange": None,
                         "top3ProbabilityRange": None,
                         "winProbability": win[no],
                         "top3Probability": top3.get(no),
                         "reason": (f"勝率推定{win[no] * 100:.1f}%・"
                                    f"3着内推定"
                                    f"{(top3.get(no) or 0) * 100:.1f}%"
                                    f"（未校正）")}
                if e.get("attention"):
                    entry["attention"] = True
                synced.append(entry)
        uf["marks"] = synced
    return stripped


def attach_researched_original(model, out_dir: Path) -> dict:
    """Attach the researched reading as the race's original —
    and nothing else.  Races without a reading end up with no
    original keys at all.  Fail-soft: any problem leaves the
    model untouched."""
    report = {"races": 0, "horses": 0, "stripped": 0, "outOfScope": 0,
              "honmeiSwaps": 0, "insertDemotions": 0,
              "keshiOriginal": 0, "keshiPrediction": 0,
              "carriedOver": 0, "modelRaces": 0, "modelCarried": 0}
    date = str(getattr(model, "date", "") or "")
    if not (len(date) == 10 and date[4] == "-" and date[7] == "-"):
        return report
    try:
        details = getattr(model, "details", None) or {}
        data_dir = _data_dir(out_dir)
        races = _load_day(data_dir, date) if data_dir else {}
        model_dir = _model_dir(out_dir)
        model_races = _load_day(model_dir, date) if model_dir else {}
        scope_dir = _scope_dir(out_dir)
        scope = _load_scope(scope_dir, date) if scope_dir else None
        kochi_flags = _load_kochi_flags(out_dir, date)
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
            flagged = kochi_flags.get(str(rid)) or kochi_flags.get(
                str(detail.get("id") or ""))
            if flagged:
                # Kochi keshi guard (2026-12-13): the issued
                # forecast's marks are reconciled with the
                # 「消し」 flags for every race, read or not.
                report["keshiPrediction"] += len(
                    _apply_keshi_guard_prediction(detail, flagged))
            if not _usable(block):
                if _is_published_original(detail.get("fourPillar")):
                    # Carry-over guard (2026-12-14): a build whose
                    # checkout lacks the day's reading file (a lane
                    # that started before the original was committed,
                    # or a payload rebuilt from a pre-original bundle)
                    # must not un-publish an original the packs
                    # already carry — 2026-12-13 中京1R: grafted
                    # 11:22, stripped by the 11:44 result-ingest
                    # build, re-grafted 12:25, flipping all day.
                    # The published block and its derived views stay
                    # exactly as published; the next build with the
                    # reading file present re-attaches it fresh.
                    report["carriedOver"] += 1
                    continue
                # No reading for this race: no original.  Strip
                # anything original-shaped so a computed block
                # can never reach the pack as a stand-in.
                for key in ORIGINAL_KEYS:
                    if key in detail:
                        detail.pop(key, None)
                        report["stripped"] += 1
                continue
            block = copy.deepcopy(block)
            if flagged:
                report["keshiOriginal"] += len(
                    _apply_keshi_guard_block(block, flagged))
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
        # The new-format model block (2026-12-21): attached as
        # detail["originalModel"] to every race the model
        # generated, whether the race is in the day's scope or
        # carries a researched reading as its fourPillar or not.
        # Until now the block only existed inside the
        # original_researched file, so a day whose file was a
        # complete researched file (which satisfies the morning
        # gate and keeps the model out) published no gradeRule
        # anywhere.  Only a plainly new-format block (gradeRule
        # on its face, usable like any original) attaches; a
        # race with no block keeps a published one it already
        # carries, like the fourPillar carry-over above.
        for rid, detail in details.items():
            if not isinstance(detail, dict):
                continue
            mblock = model_races.get(str(rid)) or model_races.get(
                str(detail.get("id") or ""))
            if (isinstance(mblock, dict) and mblock.get("gradeRule")
                    and _usable(mblock)):
                detail["originalModel"] = copy.deepcopy(mblock)
                report["modelRaces"] += 1
            elif _is_published_original(detail.get("originalModel")):
                report["modelCarried"] += 1
    except Exception as exc:  # the original view never blocks a build
        print("STATIC_API_RESEARCHED_ORIGINAL_WARN", repr(exc))
        return {"races": 0, "horses": 0, "stripped": 0, "outOfScope": 0,
                "honmeiSwaps": 0, "insertDemotions": 0,
                "keshiOriginal": 0, "keshiPrediction": 0,
                "carriedOver": 0, "modelRaces": 0, "modelCarried": 0}
    if (report["races"] or report["stripped"] or report["outOfScope"]
            or report["keshiOriginal"] or report["keshiPrediction"]
            or report["carriedOver"] or report["modelRaces"]
            or report["modelCarried"]):
        print("STATIC_API_RESEARCHED_ORIGINAL", date,
              "races", report["races"], "horses", report["horses"],
              "stripped", report["stripped"],
              "outOfScope", report["outOfScope"],
              "honmeiSwaps", report["honmeiSwaps"],
              "insertDemotions", report["insertDemotions"],
              "keshiOriginal", report["keshiOriginal"],
              "keshiPrediction", report["keshiPrediction"],
              "carriedOver", report["carriedOver"],
              "modelRaces", report["modelRaces"],
              "modelCarried", report["modelCarried"])
    return report
