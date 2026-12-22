#!/usr/bin/env python3
"""Netkeiba-all original (オリジナル) — the original marks computed
automatically from every netkeiba material the collector saves.

Owner decision (2026-12-08): the original is no longer read horse
by horse by an AI every morning (that reading ran on the Muse side
and stopped when its tokens ran out).  It is now "ネット競馬のデータ
を全て分析したやつ", computed by a program, no AI cost:

  * marks (◎○▲△☆) = which horse is strongest, from the netkeiba
    materials ONLY.  Odds are never an input to the marks
    ("オッズは買い目のとこに入れる" — the owner, 2026-12-08).
    A market average of the dealt probability (owner
    2026-12-15) was reverted by owner decision 2026-12-20
    ("ネット競馬土台に戻して"): the marks are dealt from this
    model's probability alone again, and the win rate the app
    prints is that same model probability.
  * the bet decision keeps using odds downstream, as before:
    arvexq_original_scope.evaluate_seisen compares this view with
    the market (A: the standout is priced above its fair price,
    B: a weak favourite, C: a last-run excuse), and the posting
    lane buys only those.

Materials used (rewrite/data/nk_materials/<date>*.json, collected
nightly with the premium login) — the original index is a
numericisation of netkeiba's own contents ONLY, in six groups
(owner design 2026-12-20, confirmed with the app's screens):
  1. the netkeiba speed index (best / recent-5 average /
     distance / course / last run / trend);
  2. the netkeiba pace forecast (start / 3rd / 4th corner
     position) plus the running style;
  3. each horse's basic information (its past runs as netkeiba
     lists them: last finish, top-3 rate over the last five)
     and its pedigree (the sire's record on this course, the
     siblings' wins);
  4. each horse's data-analysis tab (the overall grade and the
     six section values — course / distance / pedigree /
     rotation / frame / other — read as the tab's numeric
     scores where the collection carries them, else its
     judgements);
  5. the race's data analysis / course analysis (the jockey's
     and trainer's records on this course from its persons
     tables, and the frame table's top-3 rate for the horse's
     own frame);
  6. pedigree is group 3/4's shared source, as on the screens.
Everything else stays out: newspaper marks, training grade,
stable comments, best time, head-to-head, form deviation and
the own-data model are NOT inputs, and the odds fields the
materials also carry (odds.*, oddsForecast) are NOT read.

Corrections to the index numbers move in 1% steps (owner
2026-12-20: "数字も1パーセントずつ補正していく").  Any
weight that scales a correction is applied in multiples of
CORRECTION_STEP (0.01) — a result-check adjustment never lands
in one large jump — and the probabilityMethod line on each
block carries the same note.

Output (owner 2026-12-20): the finished index deals every
horse a win probability and a top-3 probability (the top-3
one is a fitted monotone map of the win one, rescaled to the
three placed horses) and grades it S / A / B / C by the top-3
probability (S >= 60%, A >= 45%, B >= 30%, else C).  The
marks are then dealt on that result with the day's weather
and going taken in once more: the dealing order is the
top-3 order, moved by each horse's own record on today's
going group where it has one, and marks run ◎○▲△☆ from
the top of that order, one per type — at most six horses
(a smaller field simply runs out of horses).  Until
2026-12-21 the dealing stopped when the win probabilities
added up to 75%, which structurally capped the marks at
four and ☆ / 注 never appeared; the owner ordered the
types used up from the top instead.  注 is dealt apart
from the order (owner 2026-12-21): it marks the day's
期待値馬 — the validated signal horse (signals file,
arvexq_signals_build.py) highest in the order — and a
race with no signal horse gets no 注.  The 注 horse's
block entry also carries its signal role (signalRole:
"win" 単勝向き / "winPlace" 単勝・紐向き) so the app can
label the mark with the same role the 期待値馬 badges use.

Model: a logistic regression on within-race percentiles of those
signals (plus a missing flag per signal), trained walk-forward on
every settled race dated BEFORE the target date (labels: the
settled odds-free datasets rewrite/data/oddsfree_{nar,jra}/
dataset.json), with a softmax temperature fitted on the latest
dates of the training side only; a LightGBM lambdarank model over
the same signals, when it trains, supplies the dealt probability.
Scenario, bias and the ticket shape are the procedure's computed
steps from arvexq_four_pillar, carried for display only — the
scenario's pace points (computed from the horses' own past runs)
no longer enter the score; the pace in the score is netkeiba's
forecast above.  The nk_best context overlay stays: it is a
reading of the netkeiba index itself (the race the member-best
index was set in).

On top of that sits the tenkai overlay (owner 2026-12-21,
"データを元に展開出して照らし合わせて"): an own pace
projection from each horse's last five runs (corner positions),
cross-checked against netkeiba's AI diagram (paceLabel, start
ranks, style classes).  The projection's pace reading moves the
probability on the pace points' validated weight, halved where
the two readings part; the cross-check — own order, netkeiba's
call, the horses the two readings place differently — rides on
every block as "tenkai", and each horse's applied amount is its
tenkaiPoints, cited in its reasons under the step "tenkai".

Two repairs from the same day's audit (owner 2026-12-21,
"他もちゃんとみなおせや" -> "直して").  The pace forecast's
3rd / 4th corner positions reached only 14 of the day's 496
runners — the collection takes the AI diagram's start
positions but almost never its corner positions — so where
the diagram did not cover a corner, the horse's own recorded
corner positions (last five runs, pace_corner_hist_map) fill
the feature on the same scale; the block counts them under
"paceCornerHistoryHorses".  And the reasons now cite the
model that set the probability: on rank-model days they are
built from the booster's SHAP contributions (_rank_contrib),
not the logistic fallback's, which had left six features
uncited all day although the rank model uses them.

Output: rewrite/data/original_researched/<date>.json in the same
block shape the attach step (arvexq_researched_original) reads,
with generation="netkeiba-model" and method
"netkeiba-all-model-v1" on its face, oddsUsed=false.

The same model blocks are also written, on their own, to
rewrite/data/original_model/<date>.json (2026-12-21).  The day's
original_researched file can be a researched file instead - its
completeness then satisfies the morning gate and the model
generation is skipped, and carry_over_previous rightly keeps the
researched blocks over the model's - so the new-format block
(gradeRule / markRule / going, per-horse grade / probability /
top3Probability, marks at most six) used to reach no race at all
on such a day.  The model file is the attach step's source for
detail["originalModel"], which is attached to every race that
has a block there, in or out of the day's scope, read or not.

    python scripts/arvexq_netkeiba_original.py --date 2026-12-09
    python scripts/arvexq_netkeiba_original.py --eval --last 7
"""
from __future__ import annotations

import argparse
import bisect
import glob
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import arvexq_four_pillar as fp  # noqa: E402

DATA = ROOT / "rewrite" / "data"
MATERIALS = DATA / "nk_materials"
PACKS = ROOT / "arvexq" / "ui" / "static" / "api-static"
OUT_DIR = DATA / "original_researched"
MODEL_DIR = DATA / "original_model"
FOUNDATION_DIR = DATA / "original_foundation"
METHOD = "arvexq-original-model-v1"  # neutral name in public files (2026-12-09)
MARKS = ("◎", "○", "▲", "△", "☆", "注")
#: Marks are dealt from the top of the going-adjusted top-3
#: order, one per mark type, at most MARK_MAX horses (owner
#: 2026-12-20: 印は◎○▲△☆注で多くて6頭、該当がなければ
#: 頭数は合わせない; 2026-12-21: the old cumulative-75%
#: cutoff structurally stopped the dealing at four marks, so
#: ☆ and 注 never appeared — the types are now used up from
#: the top, and a field smaller than the sequence is never
#: padded).
#:
#: 注 is the exception (owner 2026-12-21, "連動させな意味
#: ない"): it is NOT the sixth mark of the order.  It belongs
#: to the day's 期待値馬 — the validated signals in
#: api-static/signals/<date>.json (arvexq_signals_build.py).
#: When a race carries signal horses, the one highest in the
#: dealing order takes 注 (see deal_marks); a race with no
#: signal horse deals no 注 at all.
MARK_MAX = 6
MARK_SEQUENCE = MARKS
MIN_TRAIN_RACES = 60
JST = timezone(timedelta(hours=9))

PRESS_POINTS = {"◎": 5, "○": 4, "◯": 4, "▲": 3, "△": 2, "☆": 1, "注": 1,
                "穴": 1, "✓": 0.5, "&#10003": 0.5}
GRADE_POINTS = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1, "E": 0}
SECTION_POINTS = {"◎": 3, "○": 2, "◯": 2, "△": 1, "×": 0, "✕": 0}
STYLE_ORD = {"逃げ": 0, "先行": 1, "差し": 2, "追込": 3, "追い込み": 3}

#: Feature name -> Japanese label used in the per-horse reasons.
#: The features are exactly the six netkeiba input groups of
#: the module docstring (owner design 2026-12-20): speed index,
#: pace forecast, per-horse basic information + pedigree,
#: per-horse data analysis, race course analysis.  Nothing
#: else is an input.
FEATURES = {
    # 1. netkeiba speed index
    "nk_best": "タイム指数（最高値）",
    "nk_avg5": "タイム指数（近5走平均）",
    "nk_dist": "タイム指数（同距離）",
    "nk_course": "タイム指数（同コース）",
    "nk_last": "タイム指数（前走）",
    "nk_trend": "タイム指数の上昇傾向",
    # 2. netkeiba pace forecast
    "pace_start": "スタートの位置取り予想",
    "pace_c3": "3コーナーの位置取り予想",
    "pace_c4": "4コーナーの位置取り予想",
    "style": "脚質",
    # 3. per-horse basic information (past runs) and pedigree
    "prev_fin": "前走の着順",
    "form_top3": "近5走の3着内率",
    "sire_course": "父の当コース成績",
    "siblings": "兄弟の勝ち数",
    # 4. per-horse data analysis (overall grade + section values)
    "ha_overall": "データ分析の総合評価",
    "ha_course": "データ分析（コース適性）",
    "ha_dist": "データ分析（距離適性）",
    "ha_blood": "データ分析（血統）",
    "ha_rota": "データ分析（ローテ）",
    "ha_frame": "データ分析（枠順）",
    "ha_other": "データ分析（その他）",
    # 5. race data analysis / course analysis
    "jockey_course": "コース分析（騎手のコース成績）",
    "trainer_course": "コース分析（調教師のコース成績）",
    "course_frame": "コース分析（枠順の3着内率）",
    # 競馬ブック features were removed on 2026-12-13 (owner
    # decision: 競馬ブックを外す).  Newspaper marks, training
    # grade, stable comments, best time, head-to-head and form
    # deviation are not among the owner's six input groups and
    # stay out of the index (they remain in the collected
    # materials for other uses).
}
#: The data-analysis tab's sections, by their page names, onto
#: this model's section features （産駒 is the tab's pedigree
#: section, as on the screens).
HA_SECTIONS = (("コース", "ha_course"), ("距離", "ha_dist"),
               ("産駒", "ha_blood"), ("ローテ", "ha_rota"),
               ("枠順", "ha_frame"), ("その他", "ha_other"))
#: Features where a SMALLER raw value is better (negated before
#: the percentile so that 1.0 always reads "best in the field").
LOWER_IS_BETTER = {"pace_start", "pace_c3", "pace_c4", "style"}
#: Features that are positions, not strengths: never cited as a
#: reason on their own.
NOT_A_REASON = {"pace_start", "pace_c3", "pace_c4", "style"}
FEATURE_NAMES = list(FEATURES)


# ---------------------------------------------------------------- io

def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def load_materials(date: str) -> dict:
    """All races of the date, merged from the combined and the
    per-circuit materials files."""
    races: dict = {}
    for name in (f"{date}.json", f"{date}-nar.json", f"{date}-jra.json"):
        d = _load_json(MATERIALS / name)
        if isinstance(d, dict) and isinstance(d.get("races"), dict):
            for rid, r in d["races"].items():
                if isinstance(r, dict) and isinstance(r.get("horses"), dict):
                    races.setdefault(rid, r)
    return races


def load_signals(date: str) -> dict:
    """The day's 期待値馬 (validated signals), by race id.

    The signals lane (arvexq_signals_build.py) writes
    api-static/signals/<date>.json: races -> [{number, name,
    winOdds, role}] with role "win" (S1, 単勝向き) or
    "winPlace" (S2, 単勝・紐向き).  A missing file simply
    means no signal horses were published when this ran —
    the 注 then stays undealt (deal_marks).  The signals
    file is rebuilt through the day (S2 joins once the
    venue's early races settle), so a later regeneration
    can add a 注 the morning run did not have.
    """
    body = _load_json(PACKS / "signals" / f"{date}.json")
    if not isinstance(body, dict):
        return {}
    out = {}
    for rid, rows in (body.get("races") or {}).items():
        if isinstance(rows, list):
            out[str(rid)] = [r for r in rows if isinstance(r, dict)]
    return out


def material_dates() -> list[str]:
    out = set()
    for fpth in glob.glob(str(MATERIALS / "*.json")):
        stem = Path(fpth).stem[:10]
        if len(stem) == 10 and stem[4] == "-":
            out.add(stem)
    return sorted(out)


def load_labels() -> dict:
    """race id -> {date, winner, field} from the settled datasets."""
    out = {}
    for c in ("nar", "jra"):
        d = _load_json(DATA / f"oddsfree_{c}" / "dataset.json")
        recs = d.get("records") if isinstance(d, dict) else d
        for r in recs or []:
            if not isinstance(r, dict) or not r.get("winner"):
                continue
            out[str(r["race_id"])] = {"date": str(r["date"]),
                                      "winner": int(r["winner"]),
                                      "field": [int(x) for x in r.get("field") or []]}
    # settled race packs fill in what the datasets have not caught
    # up with yet (labels only: the winner and the starting field)
    for fpth in glob.glob(str(PACKS / "race" / "*.json")):
        rid = Path(fpth).stem
        if rid in out or "帯広" in rid:
            continue
        det = _detail(rid)
        res = (det or {}).get("result") or {}
        fin = res.get("finishers") if isinstance(res, dict) else None
        if not det or res.get("status") != "確定" or not fin:
            continue
        win = [f.get("horseNumber") for f in fin if f.get("finish") == 1]
        field = sorted(int(h["horseNumber"]) for h in det.get("horses") or []
                       if isinstance(h, dict) and not h.get("scratched") and h.get("horseNumber"))
        if len(win) == 1 and win[0] in field:
            out[rid] = {"date": str(det.get("date") or rid.split("-", 1)[1][:10]),
                        "winner": int(win[0]), "field": field}
    return out


def pack_odds(rid: str) -> dict:
    """Final win odds from the settled race pack (evaluation only)."""
    det = _detail(rid) or {}
    out = {}
    for h in det.get("horses") or []:
        if isinstance(h, dict) and _num(h.get("winOdds")) and h.get("horseNumber"):
            out[int(h["horseNumber"])] = float(h["winOdds"])
    return out


# ---------------------------------------------------------- features

def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _shrunk(wins, starts, base, k=20.0):
    wins, starts = _num(wins), _num(starts)
    if wins is None or not starts:
        return None
    return (wins + base * k) / (starts + k)


def horse_raw(h: dict, race_distance) -> dict:
    """Raw signal values for one horse (None = not available).
    Odds fields are never read."""
    f = {k: None for k in FEATURE_NAMES}
    if not isinstance(h, dict):
        return f
    recent = [_num(x) for x in (h.get("nk_recent5") or h.get("nk_recent") or [])]
    vals = [v for v in recent if v is not None]
    f["nk_best"] = _num(h.get("nk_best"))
    f["nk_avg5"] = _num(h.get("nk_avg5"))
    if f["nk_avg5"] is None and vals:
        f["nk_avg5"] = sum(vals) / len(vals)
    f["nk_dist"] = _num(h.get("nk_dist"))
    f["nk_course"] = _num(h.get("nk_course"))
    if recent and recent[0] is not None:
        f["nk_last"] = recent[0]
    if len(vals) >= 3:
        newer = [v for v in recent[:2] if v is not None]
        older = [v for v in recent[2:] if v is not None]
        if newer and older:
            f["nk_trend"] = sum(newer) / len(newer) - sum(older) / len(older)
    ped = h.get("pedigree") or {}
    sc = ped.get("sireCourse") if isinstance(ped, dict) else None
    if isinstance(sc, dict):
        f["sire_course"] = _shrunk(sc.get("top3"), sc.get("starts"), 0.25, 30.0)
    sib = ped.get("siblings") if isinstance(ped, dict) else None
    if isinstance(sib, dict) and (sib.get("count") or 0) > 0:
        f["siblings"] = _shrunk(sib.get("wins"), sib.get("count"), 0.3, 3.0)
    pace = h.get("pace") or {}
    if isinstance(pace, dict):
        for key, name in (("start", "pace_start"), ("corner3", "pace_c3"),
                          ("corner4", "pace_c4")):
            p = pace.get(key)
            if isinstance(p, dict):
                f[name] = _num(p.get("pct"))
    # The forecast's corner positions are missing for almost
    # every race (see pace_corner_hist_map): where the diagram
    # did not cover a corner, the horse's own recorded corner
    # positions stand in, on the same field-fraction scale.
    if f["pace_c3"] is None:
        f["pace_c3"] = _num(h.get("_pace_c3_hist"))
    if f["pace_c4"] is None:
        f["pace_c4"] = _num(h.get("_pace_c4_hist"))
    st = h.get("styleClass")
    if st in STYLE_ORD:
        f["style"] = float(STYLE_ORD[st])
    ha = h.get("horseAnalysis") or {}
    if isinstance(ha, dict):
        ov = str(ha.get("overall") or "").strip()
        if ov in GRADE_POINTS:
            f["ha_overall"] = float(GRADE_POINTS[ov])
        secs = ha.get("sections") if isinstance(ha.get("sections"), dict) else {}
        scores = ha.get("scores") if isinstance(ha.get("scores"), dict) else {}
        for sec_name, feat in HA_SECTIONS:
            # The tab's numeric score (its radar value) is the
            # input where the collection carries it; the
            # judgement is the same tab's value in mark form
            # and maps onto the same 0-5 scale.
            v = _num(scores.get(sec_name))
            if v is None:
                mark = str((secs or {}).get(sec_name) or "").strip()
                if mark in SECTION_POINTS:
                    v = SECTION_POINTS[mark] * (5.0 / 3.0)
            f[feat] = v
    cp = h.get("coursePersons") or {}
    if isinstance(cp, dict):
        t = cp.get("trainer")
        if isinstance(t, dict):
            f["trainer_course"] = _shrunk(t.get("wins"), t.get("starts"), 0.08, 30.0)
        j = cp.get("jockey")
        if isinstance(j, dict):
            f["jockey_course"] = _shrunk(j.get("wins"), j.get("starts"), 0.08, 30.0)
    f["prev_fin"] = _num(h.get("_prev_fin"))
    f["form_top3"] = _num(h.get("_form_top3"))
    f["course_frame"] = _num(h.get("_course_frame"))
    return f


# ------------------------------------------------ last start (2026-12-10)
#: The last start's finish as a field percentile, higher = better
#: (1st = 0.0, last = -1.0). Owner question 2026-12-10 "前走掲示板、
#: 着差とか考慮してる？". Read from the race pack's past runs (before
#: the race date); older races without a pack fall back to the results
#: archive, which is complete through ARCHIVE_THROUGH. The margin
#: behind the winner and the board count over 3 starts were tested too
#: and added nothing on top of the finish.
ARCHIVE_THROUGH = "2026-11-30"
_ARCH: dict | None = None


def _archive():
    global _ARCH
    if _ARCH is None:
        runners, hist = {}, {}
        rdir = DATA / "research" / "results"
        for f in sorted(rdir.glob("*.json")) if rdir.is_dir() else []:
            day = f.name[:10]
            body = _load_json(f)
            races = body.get("races") if isinstance(body, dict) else None
            for rid, race in (races or {}).items():
                fins = [x for x in race.get("finishers") or [] if isinstance(x, dict)]
                n = len(fins)
                runners[rid] = {int(x["horseNumber"]): x["name"] for x in fins
                                if x.get("name") and x.get("horseNumber")}
                for x in fins:
                    fin = x.get("finish")
                    if isinstance(fin, int) and not isinstance(fin, bool) and x.get("name") and n > 1:
                        hist.setdefault(x["name"], []).append((day, -((fin - 1) / (n - 1))))
        for v in hist.values():
            v.sort()
        _ARCH = {"runners": runners, "hist": hist}
    return _ARCH


def prev_fin_map(rid: str) -> dict[int, float]:
    """{horse number: last-start finish percentile} for one race."""
    date = rid[4:14]
    out: dict[int, float] = {}
    det = _detail(rid)
    if isinstance(det, dict) and det.get("horses"):
        for h in det["horses"]:
            if not isinstance(h, dict) or not h.get("horseNumber"):
                continue
            runs = [x for x in (h.get("recentRaces") or []) + (h.get("allPastRuns") or [])
                    if isinstance(x, dict) and str(x.get("date") or "") < date
                    and isinstance(x.get("finish"), int) and not isinstance(x.get("finish"), bool)]
            if not runs:
                continue
            last = max(runs, key=lambda x: x["date"])
            fs = _num(last.get("fieldSize"))
            if fs and fs > 1:
                out[int(h["horseNumber"])] = -((last["finish"] - 1) / (fs - 1))
        return out
    if date <= ARCHIVE_THROUGH:
        arch = _archive()
        for num, name in (arch["runners"].get(rid) or {}).items():
            hs = arch["hist"].get(name) or []
            i = bisect.bisect_left([x[0] for x in hs], date) - 1
            if i >= 0:
                out[num] = hs[i][1]
    return out


def with_prev(rid: str, horses: dict) -> dict:
    """The material horses with "_prev_fin" stamped in (copies)."""
    pf = prev_fin_map(rid)
    if not pf:
        return horses
    out = dict(horses)
    for n, v in pf.items():
        key = str(n) if str(n) in out or n not in out else n
        h = dict(out.get(key) or {})
        h["_prev_fin"] = v
        out[key] = h
    return out


def form_top3_map(rid: str) -> dict[int, float]:
    """{horse number: share of top-3 finishes over the last
    five starts before this race}, from the pack detail's past
    runs (the horse's basic information as netkeiba lists it).
    Races without a pack detail yield nothing."""
    date = rid[4:14]
    out: dict[int, float] = {}
    det = _detail(rid)
    if isinstance(det, dict) and det.get("horses"):
        for h in det["horses"]:
            if not isinstance(h, dict) or not h.get("horseNumber"):
                continue
            runs = [x for x in _detail_runs(h)
                    if str(x.get("date") or "") < date
                    and isinstance(x.get("finish"), int)
                    and not isinstance(x.get("finish"), bool)]
            if not runs:
                continue
            last5 = runs[:5]
            out[int(h["horseNumber"])] = \
                sum(1 for x in last5 if x["finish"] <= 3) / len(last5)
    return out


def course_frame_map(rid: str, mat_race) -> dict[int, float]:
    """{horse number: shrunk top-3 rate of the horse's frame}
    from the race's netkeiba course-analysis table （有利な
    枠順）.  Its stats rows are keyed by frame ("1枠", ...);
    a table that carries only the entrant list (no stats rows)
    yields nothing, and the feature stays missing."""
    ca = (mat_race or {}).get("courseAnalysis") or {}
    table = ca.get("有利な枠順") or {}
    rows = table.get("行") or []
    frame_rate: dict[int, float] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 8:
            continue
        label = str(row[2]).strip()
        if not label.endswith("枠") or not label[:-1].isdigit():
            continue
        counts = [_num(row[i]) for i in (3, 4, 5, 7)]
        if any(v is None for v in counts):
            continue
        v = _shrunk(counts[0] + counts[1] + counts[2], counts[3],
                    0.25, 30.0)
        if v is not None:
            frame_rate[int(label[:-1])] = v
    if not frame_rate:
        return {}
    det = _detail(rid) or {}
    out: dict[int, float] = {}
    for h in det.get("horses") or []:
        if isinstance(h, dict) and h.get("horseNumber") \
                and _num(h.get("frameNumber")):
            v = frame_rate.get(int(h["frameNumber"]))
            if v is not None:
                out[int(h["horseNumber"])] = v
    return out


#: Going groups for the mark dealing's weather/going
#: re-check: a heavy surface （重・不良） is one group, the
#: others stand alone.
GOING_GROUPS = ({"良"}, {"稍重"}, {"重", "不良"})


def going_fit_map(rid: str, condition) -> dict[int, float]:
    """{horse number: top-3 rate over its past runs on
    today's going group}, from the pack detail's past runs
    (netkeiba's per-run going).  The marks are dealt on the
    index first and then re-adjusted by this record (owner
    2026-12-20: 当日の天候・馬場状態を再度加味して印を出す).
    A horse needs at least two past runs in the group to be
    adjusted at all; with no going on the detail, nothing is
    adjusted."""
    if not condition:
        return {}
    group = next((g for g in GOING_GROUPS if condition in g),
                 {condition})
    date = rid[4:14]
    det = _detail(rid) or {}
    out: dict[int, float] = {}
    for h in det.get("horses") or []:
        if not isinstance(h, dict) or not h.get("horseNumber"):
            continue
        runs = [x for x in _detail_runs(h)
                if str(x.get("date") or "") < date
                and isinstance(x.get("finish"), int)
                and not isinstance(x.get("finish"), bool)
                and str(x.get("condition") or "") in group]
        if len(runs) < 2:
            continue
        out[int(h["horseNumber"])] = \
            sum(1 for x in runs if x["finish"] <= 3) / len(runs)
    return out


def pace_corner_hist_map(rid: str) -> dict:
    """{horse number: {"c3": frac, "c4": frac}} — the horse's
    own corner positions over its last five past runs, as
    field fractions (position / field size, the same scale
    as the pace forecast's pct), medians over the runs that
    recorded the corner.  One usable run is enough — the
    value is a position, like the last run's speed index —
    but a horse with none (a debut runner, say) carries
    nothing: nothing is estimated for it.  (On 2026-12-21
    the two-run bar left 196 such one-run horses uncovered
    for no gain; zero-run horses stay missing.)

    This is the fallback for the pace forecast's corner3 /
    corner4 cells: the collection takes the AI diagram's
    start positions for almost every race but its 3rd / 4th
    corner positions for almost none (2026-12-21: 14 of 496
    runners), which left pace_c3 / pace_c4 a constant in the
    field.  The forecast still wins where it exists; the
    horse's own recorded corners fill only the races the
    diagram did not cover.

    A past run's cornerPositions list carries only the
    corners that race passed, in order — a short-distance
    race records just its 3rd and 4th corners — so the two
    corners read from the END of the list: the last value
    is the 4th corner, the second-to-last the 3rd."""
    det = _detail(rid) or {}
    out: dict[int, dict] = {}
    for h in det.get("horses") or []:
        if not isinstance(h, dict) or not h.get("horseNumber"):
            continue
        c3, c4 = [], []
        for r in _detail_runs(h)[:5]:
            fs = _num(r.get("fieldSize"))
            cp = [c for c in (r.get("cornerPositions") or [])
                  if isinstance(c, (int, float))
                  and not isinstance(c, bool)]
            if not fs or not cp:
                continue
            if len(cp) >= 2:
                c3.append(cp[-2] / fs)
            c4.append(cp[-1] / fs)
        e = {}
        if c3:
            e["c3"] = round(_median(c3), 4)
        if c4:
            e["c4"] = round(_median(c4), 4)
        if e:
            out[int(h["horseNumber"])] = e
    return out


def with_stamps(rid: str, horses: dict, mat_race=None) -> dict:
    """with_prev, plus the other derived stamps the features
    read: "_form_top3" （近走， group 3) and "_course_frame"
    （コース分析の枠順， group 5), and the pace corner
    history ("_pace_c3_hist" / "_pace_c4_hist") the pace
    features fall back on where the forecast's corner
    positions are missing."""
    out = with_prev(rid, horses)
    fm = form_top3_map(rid)
    cm = course_frame_map(rid, mat_race)
    pm = pace_corner_hist_map(rid)
    if not fm and not cm and not pm:
        return out
    out = dict(out)
    for src, stamp in ((fm, "_form_top3"), (cm, "_course_frame")):
        for n, v in src.items():
            key = str(n) if str(n) in out or n not in out else n
            h = dict(out.get(key) or {})
            h[stamp] = v
            out[key] = h
    for n, e in pm.items():
        key = str(n) if str(n) in out or n not in out else n
        h = dict(out.get(key) or {})
        if "c3" in e:
            h["_pace_c3_hist"] = e["c3"]
        if "c4" in e:
            h["_pace_c4_hist"] = e["c4"]
        out[key] = h
    return out


def race_matrix(horses: dict, field: list[int], race_distance):
    """Rows (one per horse in `field`) of within-race percentiles
    plus missing flags, and the raw values."""
    raws = {n: horse_raw(horses.get(str(n)) or horses.get(n) or {}, race_distance)
            for n in field}
    X, pcts = [], {n: {} for n in field}
    for name in FEATURE_NAMES:
        vals = {n: raws[n][name] for n in field if raws[n][name] is not None}
        if name in LOWER_IS_BETTER:
            vals = {n: -v for n, v in vals.items()}
        ordered = sorted(set(vals.values()))
        for n in field:
            if n in vals and len(ordered) > 1:
                pcts[n][name] = ordered.index(vals[n]) / (len(ordered) - 1)
            elif n in vals:
                pcts[n][name] = 0.5
            else:
                pcts[n][name] = None
    for n in field:
        row = []
        for name in FEATURE_NAMES:
            p = pcts[n][name]
            row.extend([0.5 if p is None else p, 1.0 if p is None else 0.0])
        X.append(row)
    return np.array(X, dtype=float), pcts, raws


def _race_distance(rid: str, mat_race: dict) -> float | None:
    det = _detail(rid)
    if det and det.get("distance"):
        return _num(det.get("distance"))
    return None


_DETAIL_CACHE: dict = {}


def _detail(rid: str):
    if rid not in _DETAIL_CACHE:
        body = _load_json(PACKS / "race" / f"{rid}.json")
        _DETAIL_CACHE[rid] = body.get("detail") if isinstance(body, dict) else None
    return _DETAIL_CACHE[rid]


# -------------------------------------------------------------- model

def _training_set(before: str, labels: dict):
    rows, ys, groups, dates = [], [], [], []
    group_races: dict = {}
    by_date: dict = {}
    for rid, lab in labels.items():
        if lab["date"] < before:
            by_date.setdefault(lab["date"], []).append(rid)
    for date in sorted(by_date):
        mats = load_materials(date)
        for rid in by_date[date]:
            mr = mats.get(rid)
            lab = labels[rid]
            if not mr or len(lab["field"]) < 3 or lab["winner"] not in lab["field"]:
                continue
            X, _, _ = race_matrix(with_stamps(rid, mr["horses"], mr), lab["field"], _race_distance(rid, mr))
            gid = len(groups)
            group_races[gid] = (rid, list(lab["field"]))
            for i, n in enumerate(lab["field"]):
                rows.append(X[i])
                ys.append(1 if n == lab["winner"] else 0)
                groups.append(gid)
                dates.append(date)
    if not rows:
        return None
    return np.array(rows), np.array(ys), np.array(groups), np.array(dates), group_races


def _fit_top3(model, T, X, g, group_races):
    """(a, b) of the win->top-3 mapping P(top3) = sigmoid(b +
    a * logit(win p)), fitted on the training races whose
    full finish order is on file; None when too few.  The
    index deals both probabilities (owner 2026-12-20), and
    the top-3 one is this monotone map of the win one,
    rescaled per race to sum to the number of placed horses."""
    fin = _finish_orders()
    probs = _race_softmax(model.decision_function(X), g, T)
    xs, ys = [], []
    used = 0
    for gid, (rid, field) in group_races.items():
        order = fin.get(rid)
        if not order or any(n not in order for n in field):
            continue
        used += 1
        m = g == gid
        for i, n in enumerate(field):
            p = float(probs[m][i])
            p = min(max(p, 1e-6), 1 - 1e-6)
            xs.append(math.log(p / (1 - p)))
            ys.append(1 if order[n] <= 3 else 0)
    if used < 30 or len(xs) < 300:
        return None
    clf = LogisticRegression(C=1000.0, max_iter=1000).fit(
        np.array(xs).reshape(-1, 1), np.array(ys))
    return float(clf.coef_[0][0]), float(clf.intercept_[0])


def _top3_probs(p: np.ndarray, fitted, field: list[int]) -> np.ndarray:
    """Per-horse top-3 probabilities from the dealt win
    probabilities, rescaled to sum to min(3, field size)."""
    ab = fitted.get("top3") if isinstance(fitted, dict) else None
    if ab:
        a, b = ab
        pc = np.clip(p, 1e-6, 1 - 1e-6)
        raw = 1.0 / (1.0 + np.exp(-(b + a * np.log(pc / (1 - pc)))))
    else:
        raw = 1.0 - (1.0 - p) ** 2.2
    target = min(3.0, float(len(field)))
    if raw.sum() > 0:
        raw = raw * (target / raw.sum())
    # Cap at 0.99, handing the capped excess back to the
    # horses still below the cap so the sum stays on target.
    # A capped horse never receives again.
    capped = np.zeros(len(raw), dtype=bool)
    for _ in range(len(raw) + 2):
        over = (raw > 0.99) & ~capped
        if not over.any():
            break
        excess = float((raw[over] - 0.99).sum())
        raw[over] = 0.99
        capped |= over
        rest = ~capped
        if not rest.any() or raw[rest].sum() <= 0:
            break
        raw[rest] += raw[rest] / raw[rest].sum() * excess
    return np.minimum(raw, 0.99)


#: Per-horse grades from the top-3 probability (owner
#: 2026-12-20: the finished index grades every horse S/A/B/C).
GRADE_RULE = (("S", 0.60), ("A", 0.45), ("B", 0.30))


def _grade(top3: float) -> str:
    for name, thr in GRADE_RULE:
        if top3 >= thr:
            return name
    return "C"


def _race_softmax(scores: np.ndarray, groups: np.ndarray, T: float) -> np.ndarray:
    out = np.zeros_like(scores)
    for g in np.unique(groups):
        m = groups == g
        z = scores[m] / T
        z = z - z.max()
        e = np.exp(z)
        out[m] = e / e.sum()
    return out


def _logloss(probs, ys, groups) -> float:
    tot, n = 0.0, 0
    for g in np.unique(groups):
        m = groups == g
        p = probs[m][ys[m] == 1]
        if len(p):
            tot += -math.log(max(float(p[0]), 1e-9))
            n += 1
    return tot / max(n, 1)



# ------------------------------------------------- saved backfill (2026-12-09)
#: The earlier engine's saved training set: netkeiba pre-race signals plus
#: the winner for past races (2026-08-01..11-15; JRA 824 races, NAR about
#: 4,200), in the private repo.  Added to the training rows: walk-forward
#: on JRA 11/28-12/06 log loss 2.198 -> 2.100 (◎ win 28.1% -> 28.9%), NAR
#: unchanged.  Its signals are mapped onto this model's features; the ones
#: it never had (train grade, head-to-head, comments...) stay missing.
BACKFILL_DIR = DATA / "research" / "backfill"
_BF_MAP = {"nk_best": "nk_best", "nk_avg5": "nk_avg5", "nk_dist": "nk_dist",
           "nk_course": "nk_course",
           "pace_start": "pace_start_pct", "pace_c3": "pace_c3_pct",
           "pace_c4": "pace_c4_pct", "style": "style_ord",
           "ha_overall": "ha_overall",
           "siblings": "siblings_wr", "sire_course": "sire_course_wr",
           "trainer_course": "course_trainer", "jockey_course": "course_jockey",
           "prev_fin": "prev_fin"}
_BF_CACHE: list | None = None


def _bf_matrix(rec: dict):
    field = [int(x) for x in rec.get("field") or []]
    raws = {}
    for n in field:
        sig = (rec.get("signals") or {}).get(str(n)) or {}
        r = {k: None for k in FEATURE_NAMES}
        for k, src in _BF_MAP.items():
            v = sig.get(src)
            r[k] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        raws[n] = r
    # 2026-12-12: the backfill never carried 前走 (0% of 23,841 JRA
    # runners); the results archive gives it for ~88%. Walk-forward on
    # 1,272 JRA races: log loss 2.226 -> 2.204.
    pf = prev_fin_map(str(rec.get("race_id") or ""))
    for n in field:
        if raws[n].get("prev_fin") is None and n in pf:
            raws[n]["prev_fin"] = float(pf[n])
    pcts = {n: {} for n in field}
    for name in FEATURE_NAMES:
        vals = {n: raws[n][name] for n in field if raws[n][name] is not None}
        if name in LOWER_IS_BETTER:
            vals = {n: -v for n, v in vals.items()}
        ordered = sorted(set(vals.values()))
        for n in field:
            if n in vals:
                pcts[n][name] = ordered.index(vals[n]) / (len(ordered) - 1) if len(ordered) > 1 else 0.5
            else:
                pcts[n][name] = None
    X = []
    for n in field:
        row = []
        for name in FEATURE_NAMES:
            p = pcts[n][name]
            row.extend([0.5 if p is None else p, 1.0 if p is None else 0.0])
        X.append(row)
    return np.array(X, dtype=float), field


_MATS_CACHE: dict = {}


def _bf_or_materials(rec: dict):
    """2026-12-12: the backfill keeps only part of the materials
    (父のコース成績・兄弟・調教評価・新聞の◎の数・前走の指数・指数の伸び・
    厩舎コメント were all 0%, 近5走平均 43% vs 91%). Where the full
    materials file of that day still has the race with every runner,
    build the row from it exactly as the live prediction does; else
    fall back to the backfill signals."""
    rid = str(rec.get("race_id") or "")
    date = str(rec.get("date") or rid[4:14])
    if date not in _MATS_CACHE:
        try:
            _MATS_CACHE[date] = load_materials(date)
        except Exception:
            _MATS_CACHE[date] = {}
    mr = _MATS_CACHE[date].get(rid)
    field = [int(x) for x in rec.get("field") or []]
    if mr and field and all(str(n) in mr["horses"] or n in mr["horses"] for n in field):
        X, _, _ = race_matrix(with_stamps(rid, mr["horses"], mr), field, _race_distance(rid, mr))
        return X, field
    return _bf_matrix(rec)


def _backfill_races() -> list:
    """[(date, X, y)] for every saved backfill race with a winner."""
    global _BF_CACHE
    if _BF_CACHE is None:
        out = []
        for circ in ("jra", "nar"):
            for f in sorted((BACKFILL_DIR / circ).glob("*.json")):
                body = _load_json(f)
                for rec in body if isinstance(body, list) else []:
                    if not isinstance(rec, dict) or rec.get("winner") is None:
                        continue
                    try:
                        X, field = _bf_or_materials(rec)
                    except Exception:
                        continue
                    w = int(rec["winner"])
                    if len(field) < 3 or w not in field:
                        continue
                    out.append((str(rec.get("date") or ""), X,
                                np.array([1 if n == w else 0 for n in field])))
        _BF_CACHE = out
    return _BF_CACHE


def fit(before: str, labels: dict):
    ts = _training_set(before, labels)
    if ts is None:
        return None
    X, y, g, d, group_races = ts
    if len(np.unique(g)) < MIN_TRAIN_RACES:
        return None
    # temperature on the latest ~20% of training dates, fitted by a
    # model that did not see them
    ud = sorted(set(d.tolist()))
    cut = ud[max(1, int(len(ud) * 0.8)) - 1] if len(ud) >= 5 else None
    T = 1.0
    if cut:
        tr, va = d <= cut, d > cut
        if len(np.unique(g[va])) >= 15:
            bx = [b for b in _backfill_races() if b[0] <= cut]
            Xt = np.vstack([X[tr]] + [b[1] for b in bx]) if bx else X[tr]
            yt = np.concatenate([y[tr]] + [b[2] for b in bx]) if bx else y[tr]
            m0 = LogisticRegression(C=0.3, max_iter=3000).fit(Xt, yt)
            s = m0.decision_function(X[va])
            best = None
            for t in np.arange(0.5, 2.51, 0.05):
                ll = _logloss(_race_softmax(s, g[va], t), y[va], g[va])
                if best is None or ll < best[0]:
                    best = (ll, float(t))
            T = best[1]
    bx = [b for b in _backfill_races() if b[0] < before]
    Xa = np.vstack([X] + [b[1] for b in bx]) if bx else X
    ya = np.concatenate([y] + [b[2] for b in bx]) if bx else y
    model = LogisticRegression(C=0.3, max_iter=3000).fit(Xa, ya)
    return {"model": model, "T": T, "races": int(len(np.unique(g))) + len(bx),
            "through": max(ud),
            "top3": _fit_top3(model, T, X, g, group_races)}


def predict(fitted, horses: dict, field: list[int], race_distance):
    X, pcts, raws = race_matrix(horses, field, race_distance)
    s = fitted["model"].decision_function(X)
    p = _race_softmax(s, np.zeros(len(field), dtype=int), fitted["T"])
    coefs = fitted["model"].coef_[0]
    contrib = {}
    for i, n in enumerate(field):
        c = {}
        for j, name in enumerate(FEATURE_NAMES):
            v = X[i, 2 * j]
            c[name] = coefs[2 * j] * (v - 0.5) if pcts[n][name] is not None else 0.0
        contrib[n] = c
    return s, p, pcts, raws, contrib


def _rank_contrib(Xr, field: list[int]):
    """{horse: {feature: contribution}} for the rank model,
    from the booster's SHAP contributions (pred_contrib)
    summed over each base feature's five rank-feature
    columns.  None when the booster cannot produce them.

    The reasons cite the model that set the probability.
    Until 2026-12-21 they were built from the logistic
    fallback's contributions even on days the rank model
    set the probabilities — and the six features the
    backfill does not carry （前走の指数， 兄弟の勝ち数，
    データ分析のコース適性・血統・ローテ・枠順） are
    exactly the ones the logistic side barely learns, so
    they were never cited once in the day's 496 runners
    although the rank model splits on all of them (gain
    shares 0.9-4.5%).  On the rank model's own scale the
    reasons' 0.05 bar works as before (measured 2026-12-21:
    the six are cited 14-117 times in 496 runners)."""
    if not RANK:
        return None
    try:
        shap = RANK["model"].predict(Xr, pred_contrib=True)
    except Exception as exc:
        print("NK_ORIGINAL_SHAP_WARN", repr(exc))
        return None
    F = len(FEATURE_NAMES)
    per = shap[:, :5 * F].reshape(len(field), F, 5).sum(axis=2)
    return {n: {name: float(per[i, j])
                for j, name in enumerate(FEATURE_NAMES)}
            for i, n in enumerate(field)}


# ------------------------------------------------------------- blocks

def _reasons(n, pcts, raws, contrib, field_size) -> list[dict]:
    out = []
    for name, c in sorted(contrib[n].items(), key=lambda kv: -kv[1]):
        if name in NOT_A_REASON or c <= 0.05 or pcts[n][name] is None:
            continue
        pct = pcts[n][name]
        place = "メンバー上位" if pct >= 0.75 else "メンバー中位以上"
        if pct >= 0.999:
            place = "メンバー1位"
        out.append({"step": "ability", "points": round(float(c), 2),
                    "label": f"{FEATURES[name]}が{place}"})
        if len(out) >= 3:
            break
    for name, c in sorted(contrib[n].items(), key=lambda kv: kv[1]):
        if name in NOT_A_REASON or c >= -0.05 or pcts[n][name] is None:
            continue
        out.append({"step": "ability", "points": round(float(c), 2),
                    "label": f"{FEATURES[name]}が下位"})
        break
    if not out:
        out.append({"step": "ability", "points": 0,
                    "label": "材料では目立つ点が少ない"})
    return out


#: The 地方 own-data blend (2026-12-09: log p = A*log p_netkeiba
#: + B*own score, fitted on 451 NAR races) was removed on
#: 2026-12-20 (owner design: the base is netkeiba's speed index
#: and pace forecast only — the own-data model is not part of
#: the base).  build_block still accepts an own_race argument
#: for call compatibility and ignores it; ownDataBlend is
#: always False now.


# ------------------------------------------- rank model (2026-12-12)
#: 補正の作り直し (owner 2026-12-12 "補正自体見直せよ" -> "はい" ->
#: "今日からな"). The marks' probability now comes from a LightGBM
#: lambdarank model that
#:   - reads each material as its margin (z vs the race mean, gap to the
#:     best) besides its rank in the race,
#:   - learns the whole finishing order (1st 3, 2nd 2, 3rd 1), not just
#:     the winner,
#:   - weighs recent races more (half-life 45 days),
#:   - keeps "this material is missing for the race" apart from
#:     "missing for this horse".
#: Walk-forward 10/1-12/11 (2,958 races) against the old logistic
#: model: 中央 ◎ 24.1% -> 28.2%, ◎ win return 70% -> 88%; 地方 ◎ 42.3%
#: -> 42.9%, return 82% -> 83%. No odds are used.
RANK_MINAMI = ("大井", "船橋", "川崎", "浦和")
RANK_HALF_LIFE = 45.0


def rank_features(rid: str, field: list[int], raws: dict) -> np.ndarray:
    n_f = len(field)
    rows = {n: [] for n in field}
    for f in FEATURE_NAMES:
        vals = {}
        for n in field:
            v = (raws.get(n) or {}).get(f)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                vals[n] = -float(v) if f in LOWER_IS_BETTER else float(v)
        have = len(vals) / n_f
        arr = np.array(list(vals.values())) if vals else np.array([])
        mu = float(arr.mean()) if len(arr) else 0.0
        sd = float(arr.std()) if len(arr) > 1 and arr.std() > 0 else 1.0
        best = float(arr.max()) if len(arr) else 0.0
        ordered = sorted(set(vals.values()))
        for n in field:
            v = vals.get(n)
            if v is None:
                rows[n] += [np.nan, np.nan, np.nan, 1.0, have]
            else:
                pct = ordered.index(v) / (len(ordered) - 1) if len(ordered) > 1 else 0.5
                rows[n] += [pct, (v - mu) / sd, (v - best) / sd, 0.0, have]
    trk = rid.split("-")[4] if rid.count("-") >= 4 else ""
    for n in field:
        rows[n] += [float(n_f), 1.0 if rid.startswith("jra") else 0.0,
                    1.0 if trk in RANK_MINAMI else 0.0]
    return np.array([rows[n] for n in field], dtype=float)


def _finish_orders() -> dict:
    out: dict = {}
    rdir = DATA / "research" / "results"
    for f in sorted(rdir.glob("2026-*.json")) if rdir.is_dir() else []:
        body = _load_json(f) or {}
        for rid, r in (body.get("races") or {}).items():
            fo = {int(x["horseNumber"]): x["finish"] for x in r.get("finishers") or []
                  if isinstance(x, dict) and isinstance(x.get("finish"), int) and x.get("horseNumber")}
            if fo:
                out[rid] = fo
    for f in sorted((PACKS / "race").glob("*-2026-*.json")):
        rid = f.name[:-5]
        if rid in out:
            continue
        d = (_load_json(f) or {}).get("detail") or {}
        fo = {int(x["horseNumber"]): x["finish"] for x in (d.get("result") or {}).get("finishers") or []
              if isinstance(x, dict) and isinstance(x.get("finish"), int) and x.get("horseNumber")}
        if fo:
            out[rid] = fo
    return out


def _rank_races(before: str, labels: dict) -> list:
    fin = _finish_orders()
    out, seen = [], set()
    for circ in ("jra", "nar"):
        for f in sorted((BACKFILL_DIR / circ).glob("*.json")):
            for rec in _load_json(f) or []:
                if not isinstance(rec, dict):
                    continue
                rid, date = str(rec.get("race_id") or ""), str(rec.get("date") or "")
                field = [int(x) for x in rec.get("field") or []]
                if date >= before or rid not in fin or len(field) < 5 or any(n not in fin[rid] for n in field):
                    continue
                raws = {}
                for n in field:
                    sig = (rec.get("signals") or {}).get(str(n)) or {}
                    r = {k: None for k in FEATURE_NAMES}
                    for k, src in _BF_MAP.items():
                        v = sig.get(src)
                        r[k] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
                    raws[n] = r
                out.append((date, rid, field, raws)); seen.add(rid)
    by_date: dict = {}
    for rid, lab in labels.items():
        if lab["date"] < before and rid not in seen:
            by_date.setdefault(lab["date"], []).append(rid)
    for date in sorted(by_date):
        mats = load_materials(date)
        for rid in by_date[date]:
            lab, mr = labels[rid], mats.get(rid)
            field = [int(n) for n in lab["field"]]
            if not mr or len(field) < 5 or rid not in fin or any(n not in fin[rid] for n in field):
                continue
            _, _, raws = race_matrix(with_stamps(rid, mr["horses"], mr), field, _race_distance(rid, mr))
            out.append((date, rid, field, {int(n): raws[n] for n in field}))
    return [(d, rid, field, rank_features(rid, field, raws), np.array([fin[rid][n] for n in field]))
            for d, rid, field, raws in sorted(out)]


def _rank_train(rows: list, ref_date: str):
    import lightgbm as lgb
    d0 = datetime.strptime(ref_date, "%Y-%m-%d")
    Xs, ys, gs, ws = [], [], [], []
    for d, _, field, X, fo in rows:
        Xs.append(X); ys.append(np.clip(4 - fo, 0, 3)); gs.append(len(field))
        age = (d0 - datetime.strptime(d, "%Y-%m-%d")).days
        ws += [0.5 ** (age / RANK_HALF_LIFE)] * len(field)
    ds = lgb.Dataset(np.vstack(Xs), np.concatenate(ys), group=gs, weight=np.array(ws))
    return lgb.train({"objective": "lambdarank", "lambdarank_truncation_level": 5,
                      "learning_rate": 0.03, "num_leaves": 15, "min_data_in_leaf": 80,
                      "feature_fraction": 0.7, "bagging_fraction": 0.8, "bagging_freq": 1,
                      "lambda_l2": 5.0, "verbose": -1, "seed": 1, "num_threads": 2},
                     ds, num_boost_round=300)


def _soft(s: np.ndarray, T: float) -> np.ndarray:
    z = s / T
    z = z - z.max()
    e = np.exp(z)
    return e / e.sum()


def fit_rank(before: str, labels: dict):
    """(model, temperature) or None; the temperature is fitted on the
    latest 20% of training dates by a model that did not see them."""
    try:
        rows = _rank_races(before, labels)
        if len(rows) < 300:
            return None
        ds = sorted({r[0] for r in rows})
        cut = ds[int(len(ds) * 0.8)]
        m0 = _rank_train([r for r in rows if r[0] < cut], cut)
        val = [r for r in rows if r[0] >= cut]
        best = None
        for T in np.arange(0.3, 3.01, 0.05):
            ll = float(np.mean([-math.log(max(_soft(m0.predict(r[3]), T)[int(np.argmin(r[4]))], 1e-9))
                                for r in val]))
            if best is None or ll < best[0]:
                best = (ll, float(T))
        return {"model": _rank_train(rows, before), "T": best[1], "races": len(rows)}
    except Exception as exc:  # the old model stays as the fallback
        print("NK_RANK_WARN", repr(exc))
        return None


RANK: dict | None = None


# --------------------------------------------------- adopted form
#: 採用形 (owner 2026-12-22): the own-data form measured in the
#: speed-index research chain (rank-sum of best52 / recent52 /
#: rate34 / [lastGood37] / nkBest / [prodTop3] over the cand37
#: candidate set; v52) deals the NAR marks instead of the
#: going-adjusted top-3 order — but only when the run opts in
#: (ARVEXQ_ORIGINAL_ADOPTED_MARKS=1) and a foundation file for
#: the date exists (scripts/arvexq_original_foundation.py
#: precomputes the member values from the official history,
#: which this lane does not read).  prodTop3 is the two-stage
#: member: it is taken live from this block's own first-stage
#: top-3 probabilities, exactly as v48 measured it against the
#: saved production output.  linkProb is not part of the wiring
#: (owner: not this time).  JRA races are never touched.
ADOPTED: dict = {}


def adopted_marks_enabled() -> bool:
    return os.environ.get("ARVEXQ_ORIGINAL_ADOPTED_MARKS") == "1"


def load_adopted_foundation(date: str) -> dict:
    """{race id: foundation entry} for the date, or {} when the
    switch is off or no foundation was precomputed."""
    if not adopted_marks_enabled():
        return {}
    d = _load_json(FOUNDATION_DIR / f"{date}.json")
    if isinstance(d, dict) and isinstance(d.get("races"), dict):
        return d["races"]
    return {}


def _ranks_desc(vals: dict) -> dict:
    """{num: value} -> {num: rank (1 = best, ties averaged)} —
    the measurement chain's v12_lib.ranks_desc, verbatim."""
    order = sorted(vals.items(), key=lambda kv: -kv[1])
    out = {}
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and order[j + 1][1] == order[i][1]:
            j += 1
        avg = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            out[order[k][0]] = avg
        i = j + 1
    return out


def _adopted_order(entry: dict, field: list[int],
                   top3_by: dict) -> tuple | None:
    """The adopted form's order for one race: (ordered candidate
    numbers, member keys used), or None when the foundation
    entry cannot be dealt on today's field (a candidate is not
    running, or a member value is missing) — the caller then
    keeps the standard dealing."""
    cand = entry.get("candidates") or []
    nums = [int(c["num"]) for c in cand
            if isinstance(c, dict) and c.get("num")]
    if len(nums) < 2 or not set(nums) <= set(field):
        return None
    keys = ["best52", "recent52", "rate34"]
    if entry.get("useLastGood"):
        keys.append("lastGood37")
    keys.append("nkBest")
    vals = {}
    for c in cand:
        n = int(c["num"])
        row = {}
        for k in keys:
            v = c.get(k)
            if v is None:
                return None
            row[k] = float(v)
        vals[n] = row
    if entry.get("hasProdTop3") and all(n in top3_by for n in nums):
        keys.append("prodTop3")
        for n in nums:
            vals[n]["prodTop3"] = float(top3_by[n])
    rs = {n: 0.0 for n in nums}
    for k in keys:
        rk = _ranks_desc({n: vals[n][k] for n in nums})
        for n in nums:
            rs[n] += rk[n]
    return sorted(nums, key=lambda n: (rs[n], n)), keys


#: 材料チェック (owner 2026-12-12 "今からなおせ", after 中央 lost money on
#: days whose materials were missing: 12/5-12/6 had no 騎手 data, 12/12
#: lost every 競馬ブック table). A race is withheld - no marks, no
#: tickets - unless every required group below has a value for at least
#: half of the runners. Groups are the ones that are normally present
#: (measured 12/5-12/12); a group that is routinely absent (地方の調教)
#: is not required, so the gate fires on breakage, not on what the
#: source never had. 競馬ブック was a required JRA group until
#: 2026-12-13, when the owner dropped the source entirely
#: (競馬ブックを外す): it is no longer collected, so it is neither
#: an input nor a gate requirement, and its absence is not a defect.
#: 2026-12-20 (owner design: base = netkeiba index + pace
#: forecast only): the gate follows the base.  The newspaper
#: marks, jockey and last-finish groups are no longer inputs,
#: so their absence no longer withholds a race; only the speed
#: index group — the base itself — is required.
GATE_GROUPS = {
    "タイム指数": ("nk_best", "nk_avg5", "nk_dist", "nk_course", "nk_last"),
}
GATE_REQUIRED = {
    "jra": ("タイム指数",),
    "nar": ("タイム指数",),
}
GATE_MIN_SHARE = 0.5
#: Day-level alarm: this share of a circuit's races withheld means a
#: source broke, not that a few races are thin.
GATE_DAY_ALARM = 0.3


def material_gate(rid: str, field: list[int], pcts: dict) -> list[str]:
    """Names of the required material groups that fewer than half the
    runners have. Empty list = the race may be published.
    ARVEXQ_MATERIAL_GATE=off turns the check off (emergency only)."""
    if os.environ.get("ARVEXQ_MATERIAL_GATE", "").lower() == "off":
        return []
    req = GATE_REQUIRED.get(rid[:3], ())
    out = []
    for g in req:
        feats = GATE_GROUPS[g]
        have = sum(1 for n in field
                   if any((pcts.get(n) or {}).get(f) is not None for f in feats))
        if not field or have / len(field) < GATE_MIN_SHARE:
            out.append(g)
    return out


#: Weight of the pace （展開） points in the score (owner 2026-12-13
#: "加えよ").  Validated on the settled races of 2026-12-08..12
#: (231 races, order metrics) and on 2026-12-12 alone (54 races,
#: the exact current dealing rule): 0.25 left every yardstick
#: within noise and tilted the 地方 ◎ win rate up, while >= 0.5
#: cost winner coverage (-9pt on the exact mirror) and hurt 中央.
#: 2026-12-20 (owner design: 展開はネット競馬のやつを見る): the
#: default is 0 again — these pace points are computed from the
#: horses' own past runs, not from netkeiba, so they no longer
#: enter the score.  Pace enters through the netkeiba pace
#: forecast features instead, and the scenario stays display
#: only.  A positive ARVEXQ_ORIGINAL_PACE_WEIGHT restores the
#: 2026-12-13 wiring per run.
PACE_WEIGHT = 0.0


#: Corrections to the index numbers move in 1% steps (owner
#: 2026-12-20: "数字も1パーセントずつ補正していく").  Every
#: weight that scales a correction to the index — the pace
#: points weight and the nk_best context weight below — is
#: applied in multiples of this step, so an adjustment made
#: from a result check is a 1%-grid move, never one large
#: jump.  The probabilityMethod line on each block states the
#: same rule.
CORRECTION_STEP = 0.01


def _stepped(w: float) -> float:
    """A correction weight on the 1% grid."""
    return round(w / CORRECTION_STEP) * CORRECTION_STEP


def pace_weight() -> float:
    """PACE_WEIGHT, overridable per run with
    ARVEXQ_ORIGINAL_PACE_WEIGHT (a positive value restores the
    2026-12-13 behaviour: the scenario's pace points enter the
    score; the default 0 keeps the scenario display-only).
    The applied weight is stepped to the 1% grid."""
    raw = os.environ.get("ARVEXQ_ORIGINAL_PACE_WEIGHT")
    if not raw:
        return PACE_WEIGHT
    try:
        return _stepped(float(raw))
    except ValueError:
        return PACE_WEIGHT


def _pace_points(base: dict) -> tuple[dict, dict]:
    """({horse: pace points}, {horse: [pace reasons]}) from a
    four-pillar evaluation block.  Only the pace step counts: the
    bias steps stay display-only (the intraday bias refresh has
    never fed the marks, by design), and the fine step's signals
    (jockey form, rest, comments) are already regression features
    here, which is why finePoints stays 0.0 in this model."""
    pts, reasons = {}, {}
    for h in (base or {}).get("horses") or []:
        if not isinstance(h, dict) or not h.get("horseNumber"):
            continue
        rs = [r for r in h.get("reasons") or []
              if isinstance(r, dict) and r.get("step") == "pace"]
        if rs:
            n = int(h["horseNumber"])
            pts[n] = sum(float(r.get("points") or 0) for r in rs)
            reasons[n] = rs
    return pts, reasons


#: Points for the nk_best context overlay (owner-approved
#: 2026-12-13: "タイム指数の最高値は、出したレースの文脈で
#: 出し分けろ").  The investigation behind it (2026-12-05..12,
#: the 132 member-#1 horses whose best race could be traced):
#: a best set in a JRA race the horse LOST, brought into a NAR
#: race, won at O/E 1.53 (the <=1.0s losses alone: O/E 1.87);
#: a best set in a WIN was O/E 0.44; a best set inside the same
#: circuit was O/E 1.03 — the uniform credit the features give
#: a member-#1 nk_best mixes a real signal with two dead ones.
#: Validated as this overlay on 250 settled NAR races of
#: 2026-12-07..12 (front 143 / back 107), against the same
#: probabilities re-dealt with no overlay: no yardstick moved
#: beyond noise in either half (full: ◎ win 0.388 -> 0.392,
#: ◎ top-3 0.704 -> 0.704, marked top-5 0.711 -> 0.716,
#: winner coverage 0.784 -> 0.784; back half ◎ win / top-3 /
#: marked top-5 all up, front half within -0.007).
#:
#: Revision (2026-12-13, owner-approved): the "JRA loss" tiers
#: are split by finish.  The enlarged re-measurement (subset
#: n=124) showed the signal lives in horses that finished
#: 4th or worse in the JRA best race (win O/E 1.65, front
#: 1.63 / back 1.67, ROI 134%), while horses that finished
#: 2nd-3rd were a reverse effect (n=19, O/E 0.93, ROI 40%)
#: yet still received +0.8/+0.4 as "losses".  2nd-3rd now
#: gets no credit (BESTCTX_JRA_PLACED = 0).  Four designs
#: were compared on the 248 settled NAR races of
#: 2026-12-07..12 with the overlay re-dealt per design
#: (front 142 / back 106; 78 traced JRA-best horses, 9 of
#: them 2nd-3rd): the no-credit design did not degrade any
#: yardstick in either half (front ◎ top-3 0.669 -> 0.676,
#: marked top-5 0.697 -> 0.695, coverage 0.754 -> 0.754;
#: back ◎ top-3 0.689 -> 0.689, marked top-5 0.775 ->
#: 0.773, coverage 0.736 -> 0.736); a -0.3 penalty design
#: was indistinguishable on marks and is not supported by
#: the near-1.0 O/E, so it was not adopted.
BESTCTX_CLOSE = 0.8     # JRA best, finished 4th or worse by <= 1.0s
BESTCTX_JRA_LOSS = 0.4  # JRA best, finished 4th or worse (other margin)
BESTCTX_JRA_PLACED = 0.0  # JRA best, finished 2nd-3rd: no credit
BESTCTX_JRA_UNKNOWN = 0.2  # JRA best, finish not established
BESTCTX_WON = -0.4      # best set in a race the horse won (JRA)
BESTCTX_SAME = -0.6     # best set inside the same circuit
BESTCTX_UNKNOWN = -0.3  # best's origin not traced at all


def bestctx_weight() -> float:
    """Scale for the nk_best context points (1.0 = as validated;
    ARVEXQ_ORIGINAL_BESTCTX_WEIGHT=0 turns the overlay off).
    The applied scale is stepped to the 1% grid
    (CORRECTION_STEP): corrections move 1% at a time."""
    raw = os.environ.get("ARVEXQ_ORIGINAL_BESTCTX_WEIGHT")
    if not raw:
        return 1.0
    try:
        return _stepped(float(raw))
    except ValueError:
        return 1.0


_BESTCTX_RESULT_CACHE: dict = {}


def _best_margin_from_results(run: dict, horse_name) -> float | None:
    """Seconds behind the winner in a past race, from the
    settled pack of that race (globbed by date + track, the
    finisher matched by name and time).  The materials cannot
    carry JRA margins (the race-details past runs have none),
    so the close-loss tier stands on this lookup.  Fail-soft:
    None whenever anything is missing."""
    try:
        date = str(run.get("date") or "")
        track = str(run.get("track") or "")
        if not date or not track or not horse_name:
            return None
        key = (date, track)
        if key not in _BESTCTX_RESULT_CACHE:
            found = []
            for path in sorted(
                    PACKS.glob(f"race/jra-{date}-{track}-*.json")):
                det = (_load_json(path) or {}).get("detail") or {}
                fins = (det.get("result") or {}).get(
                    "finishers") or []
                if fins:
                    found.append(fins)
            _BESTCTX_RESULT_CACHE[key] = found
        own_time = _num(run.get("timeSeconds"))
        for fins in _BESTCTX_RESULT_CACHE[key]:
            winner = next(
                (f for f in fins if f.get("finish") == 1), None)
            wt = _num((winner or {}).get("timeSeconds"))
            if wt is None:
                continue
            for f in fins:
                if not str(f.get("name") or "").startswith(
                        str(horse_name)):
                    continue
                t = _num(f.get("timeSeconds"))
                if t is None or (own_time is not None
                                 and abs(t - own_time) > 0.051):
                    continue
                return round(t - wt, 2)
        return None
    except Exception:
        return None


def _detail_runs(horse: dict) -> list:
    """A pack-detail horse's past runs, newest first (the
    tab's allPastRuns + recentRaces merge)."""
    seen, out = set(), []
    for run in list(horse.get("allPastRuns") or []) \
            + list(horse.get("recentRaces") or []):
        if not isinstance(run, dict):
            continue
        key = (str(run.get("date") or ""), str(run.get("track")
               or ""), str(run.get("distance") or ""),
               str(run.get("raceId") or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(run)
    out.sort(key=lambda r: str(r.get("date") or ""), reverse=True)
    return out


def _best_context_points(detail: dict, horses: dict,
                         field: list[int], raws: dict):
    """({horse: points}, {horse: [reasons]}) for the nk_best
    context overlay — member-#1 nk_best horses only; the caller
    applies it to NAR races only.  The materials' context names
    the best race by runs-ago; where it could not carry the
    finish / margin (JRA past runs in the race-details have
    neither), the pack detail's own past runs fill the finish
    and the settled pack of that race fills the margin."""
    bests = {}
    for n in field:
        v = (raws.get(n) or {}).get("nk_best")
        if v is not None:
            bests[n] = v
    if not bests:
        return {}, {}
    top = max(bests.values())
    det_horses = {}
    for h in (detail or {}).get("horses") or []:
        if isinstance(h, dict) and h.get("horseNumber"):
            det_horses[int(h["horseNumber"])] = h
    pts, reasons = {}, {}
    for n in field:
        if bests.get(n) != top:
            continue
        mat = horses.get(str(n)) or {}
        ctx = mat.get("nk_best_context") \
            if isinstance(mat, dict) else None
        if not isinstance(ctx, dict) or not ctx.get("circuit"):
            pts[n] = BESTCTX_UNKNOWN
            reasons[n] = [{"step": "ability",
                           "points": round(BESTCTX_UNKNOWN, 2),
                           "label": "タイム指数（最高値）の"
                                    "出所は特定できず"}]
            continue
        finish = ctx.get("finish")
        margin = ctx.get("marginSeconds")
        if ctx.get("identified") and ctx.get("runsAgo") \
                and (finish is None or margin is None):
            dh = det_horses.get(n) or {}
            runs = _detail_runs(dh)
            k = int(ctx["runsAgo"]) - 1
            if 0 <= k < len(runs) and (
                    not ctx.get("track")
                    or runs[k].get("track") == ctx.get("track")):
                run = runs[k]
                if finish is None:
                    fin = _num(run.get("finish"))
                    finish = int(fin) if fin is not None else None
                if margin is None:
                    mt = run.get("marginText")
                    if isinstance(mt, (int, float)) \
                            and not isinstance(mt, bool):
                        margin = float(mt)
                    elif isinstance(mt, str):
                        try:
                            margin = float(mt.strip())
                        except ValueError:
                            margin = None
                if margin is None and ctx.get("circuit") == "jra" \
                        and finish is not None and finish >= 2:
                    margin = _best_margin_from_results(
                        run, dh.get("name"))
        circuit = ctx.get("circuit")
        if circuit == "nar":
            p, label = BESTCTX_SAME, \
                "タイム指数（最高値）は地方のレースで記録"
        elif finish is not None and int(finish) == 1:
            p, label = BESTCTX_WON, \
                "タイム指数（最高値）は中央で勝ったレースで記録"
        elif finish is not None and int(finish) in (2, 3):
            p, label = BESTCTX_JRA_PLACED, \
                "タイム指数（最高値）は中央で2〜3着のレースで記録"
        elif finish is not None and int(finish) >= 4:
            if margin is not None and margin <= 1.0:
                p, label = BESTCTX_CLOSE, \
                    "タイム指数（最高値）は中央の惜敗" \
                    "（1秒差以内）で記録"
            else:
                p, label = BESTCTX_JRA_LOSS, \
                    "タイム指数（最高値）は中央で負けたレースで記録"
        else:
            p, label = BESTCTX_JRA_UNKNOWN, \
                "タイム指数（最高値）は中央のレースで記録"
        pts[n] = p
        if p:
            reasons[n] = [{"step": "ability",
                           "points": round(p, 2), "label": label}]
    return pts, reasons


# ---------------------------------------------------------- tenkai

#: Own pace projection, cross-checked against netkeiba's
#: (owner 2026-12-21: "データを元に展開出して照らし合わせて").
#: Until now the model's pace inputs were netkeiba's forecast
#: percentiles — features the reasons never cite — and the
#: procedure's own scenario, whose pace points the 2026-12-20
#: design zeroed (PACE_WEIGHT) because that reading never met
#: netkeiba's.  This overlay builds the projection from the
#: horses' own last five runs (the corner positions the pack
#: carries), lays it against netkeiba's AI diagram as the
#: materials carry it (the race's paceLabel and each horse's
#: start rank / style class), and lets the reading move the
#: probability in the same log-space form as the other
#: overlays — moderated by the cross-check: a pace call the
#: two readings disagree on halves every point, and a horse
#: whose own style group contradicts netkeiba's class is
#: halved again.  The cross-check itself rides on the block
#: ("tenkai") whether or not it moves anything, so a race
#: where the pace reading does nothing shows exactly that.
#: The weight takes the pace points' 2026-12-13 validation
#: (0.25 moved no yardstick beyond noise; >= 0.5 cost winner
#: coverage) and moves on the 1% grid like every correction.
TENKAI_WEIGHT = 0.25
#: Median first-corner field fractions that bound the front /
#: back groups — the procedure's own style thresholds.
TENKAI_FRONT = 0.34
TENKAI_BACK = 0.67
NK_PACE_LABELS = {"H": "ハイ", "M": "平均", "S": "スロー"}
NK_STYLE_GROUP = {"逃げ": "front", "先行": "front",
                  "差し": "back", "追込": "back"}


def tenkai_weight() -> float:
    """Scale for the tenkai points (1.0-grid steps only;
    ARVEXQ_ORIGINAL_TENKAI_WEIGHT=0 turns the overlay's
    effect off — the cross-check block is still carried)."""
    raw = os.environ.get("ARVEXQ_ORIGINAL_TENKAI_WEIGHT")
    if not raw:
        return TENKAI_WEIGHT
    try:
        return _stepped(float(raw))
    except ValueError:
        return TENKAI_WEIGHT


def _median(xs: list) -> float:
    xs = sorted(xs)
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2.0


def _own_pace_projection(detail: dict, field: list[int]) -> dict:
    """The race's development, read off the runners' own last
    five runs: each horse's median first-corner field fraction
    (early) and last-corner fraction (late), the share of its
    recorded runs it led, and the group those put it in.  The
    projected start order is the early order; the front group
    (early <= TENKAI_FRONT) sets the pace call on the
    procedure's thresholds (<=1 スロー / 2-3 平均 / >=4 ハイ),
    and two or more regular leaders (led in at least a third
    of their recorded runs) make a contest.  A horse with
    fewer than two recorded runs carries no group and no
    projected place — nothing is estimated for it."""
    det = {}
    for h in (detail or {}).get("horses") or []:
        if isinstance(h, dict) and h.get("horseNumber"):
            det[int(h["horseNumber"])] = h
    per = {}
    for n in field:
        raw = [r for r in (det.get(n) or {}).get("recentRaces") or []
               if isinstance(r, dict)]
        raw.sort(key=lambda r: str(r.get("date") or ""), reverse=True)
        runs = []
        for r in raw[:5]:
            n_field = _num(r.get("fieldSize"))
            cp = [c for c in (r.get("cornerPositions") or [])
                  if isinstance(c, (int, float))
                  and not isinstance(c, bool)]
            if not cp or not n_field:
                continue
            runs.append((cp[0] / n_field, cp[-1] / n_field,
                         1 if cp[0] == 1 else 0))
        if len(runs) < 2:
            continue
        early = _median([r[0] for r in runs])
        group = "front" if early <= TENKAI_FRONT else (
            "back" if early >= TENKAI_BACK else "mid")
        per[n] = {"early": round(early, 3),
                  "late": round(_median([r[1] for r in runs]), 3),
                  "ledRate": round(sum(r[2] for r in runs)
                                   / len(runs), 2),
                  "runs": len(runs), "group": group}
    order = sorted(per, key=lambda n: (per[n]["early"], n))
    for i, n in enumerate(order):
        per[n]["startRank"] = i + 1
    front = [n for n in order if per[n]["group"] == "front"]
    pace = None
    if per:
        pace = "スロー" if len(front) <= 1 else (
            "平均" if len(front) <= 3 else "ハイ")
    contest = sum(1 for n in per
                  if per[n]["ledRate"] >= 1 / 3) >= 2
    return {"pace": pace, "frontCount": len(front),
            "contest": contest, "order": order, "horses": per}


def _tenkai_overlay(detail: dict, mat_race: dict,
                    field: list[int]) -> tuple:
    """(raw points, reasons, cross-check block) for the
    tenkai overlay.  The points are the OWN projection's
    reading, on the procedure's pace-point scale; the caller
    scales them by tenkai_weight().  Netkeiba's diagram
    moderates, never replaces: where its pace label parts
    from the own call every point is halved, and a horse
    whose own group contradicts netkeiba's style class is
    halved again.  Both kinds of parting — and a projected
    start position a third of the field or more away from
    netkeiba's — are named in the block's mismatches."""
    proj = _own_pace_projection(detail, field)
    own = proj["horses"]
    mats = (mat_race or {}).get("horses") or {}
    nk_label = (mat_race or {}).get("paceLabel")
    if not isinstance(nk_label, str):
        nk_label = None
    nk_pace = NK_PACE_LABELS.get(nk_label) if nk_label else None
    agreement = None
    if nk_pace is not None and proj["pace"] is not None:
        agreement = nk_pace == proj["pace"]
    pace_factor = 0.5 if agreement is False else 1.0
    mismatches, pts, reasons = [], {}, {}
    for n in field:
        o = own.get(n)
        mat = mats.get(str(n)) or {}
        if not isinstance(mat, dict):
            mat = {}
        nk_style = mat.get("styleClass")
        nk_group = NK_STYLE_GROUP.get(nk_style) \
            if isinstance(nk_style, str) else None
        pace = mat.get("pace") or {}
        start = pace.get("start") if isinstance(pace, dict) else None
        nk_pct = _num(start.get("pct")) \
            if isinstance(start, dict) else None
        factor = pace_factor
        if o is not None:
            if nk_group and o["group"] in ("front", "back") \
                    and nk_group != o["group"]:
                factor *= 0.5
                mismatches.append({
                    "horseNumber": n, "kind": "style",
                    "own": o["group"], "netkeiba": nk_style,
                    "note": "自前の脚質（近5走の位置取り）と"
                            "ネット競馬の脚質分類が食い違う"})
            # Positions are compared as field fractions: the
            # horse's own early fraction (its median first-
            # corner place over the field it ran in) against
            # netkeiba's start pct (its diagram rank over the
            # field).  Raw ranks are not on the same scale —
            # the own order runs over the covered horses only.
            if nk_pct is not None and abs(
                    o["early"] - nk_pct) >= 1 / 3:
                mismatches.append({
                    "horseNumber": n, "kind": "position",
                    "own": o["early"], "netkeiba": nk_pct,
                    "note": "スタート位置の見立てが食い違う"})
        if o is None or proj["pace"] is None:
            continue
        raw, label = 0.0, None
        if o["group"] == "front":
            if proj["pace"] == "スロー":
                raw, label = 1.0, "単独先行が見込める展開"
            elif proj["pace"] == "ハイ":
                if proj["contest"]:
                    raw, label = -1.0, \
                        "先行馬が多く競り合い必至で展開は不利"
                else:
                    raw, label = -0.5, "先行馬が多く展開は不利"
        elif o["group"] == "back":
            if proj["pace"] == "ハイ":
                raw, label = 1.0, \
                    "ハイペース想定で差し・追込が届く展開"
            elif proj["pace"] == "スロー":
                raw, label = -1.0, \
                    "スロー想定で後方は届きにくい展開"
        if raw:
            v = raw * factor
            pts[n] = v
            if factor < 1.0:
                label += "（ネット競馬の見立てと食い違うため補正は割引）"
            reasons[n] = [{"step": "tenkai",
                           "points": round(v, 2), "label": label}]
    block = {
        "own": {"pace": proj["pace"],
                "frontCount": proj["frontCount"],
                "contest": proj["contest"],
                "covered": len(proj["order"]),
                "order": proj["order"],
                "horses": {str(n): own[n] for n in proj["order"]}},
        "netkeiba": {"paceLabel": nk_label, "pace": nk_pace},
        "paceAgreement": agreement,
        "mismatches": mismatches,
    }
    return pts, reasons, block


def deal_marks(mark_order: list, signal_entries) -> tuple:
    """Deal the marks on the going-adjusted top-3 order.

    ◎○▲△☆ run from the top of the order, one per type.
    注 belongs to the day's 期待値馬 (owner 2026-12-21,
    "連動させな意味ない"): when the race carries signal
    horses, the one highest in this order takes 注 — ahead
    of any sequence mark it would otherwise have taken, the
    sequence filling in behind it — and a race with no
    signal horse deals no 注 at all (the sixth place is
    never padded with one).  Returns (marks by horse
    number, the 注 horse's signal entry or None).
    """
    sig: dict[int, dict] = {}
    for e in signal_entries or []:
        if not isinstance(e, dict):
            continue
        try:
            sig[int(e.get("number"))] = e
        except (TypeError, ValueError):
            continue
    chu = next((n for n in mark_order if n in sig), None)
    marks: dict[int, str] = {}
    if chu is not None:
        marks[chu] = "注"
    pos = 0
    for n in mark_order:
        if n == chu:
            continue
        if pos >= MARK_MAX - 1:
            break
        marks[n] = MARK_SEQUENCE[pos]
        pos += 1
    return marks, (sig.get(chu) if chu is not None else None)


def build_block(rid: str, detail: dict, mat_race: dict, fitted, agg, details,
                own_race: dict | None = None,
                signal_entries=None) -> dict | None:
    # A pack detail can list the same horseNumber twice (2026-12-13
    # 中京12: two different horses both numbered 14); the field is a
    # set of runners, so dedupe or rank_features crashes on the
    # doubled row and takes the whole day down with it.
    field = sorted({int(h["horseNumber"]) for h in detail.get("horses") or []
                    if isinstance(h, dict) and not h.get("scratched")
                    and h.get("horseNumber")})
    horses = (mat_race or {}).get("horses") or {}
    # 取消・除外 seen on netkeiba's entry table (it can come before
    # the official feed marks it): not a runner, no mark.
    field = [n for n in field
             if not (isinstance(horses.get(str(n)), dict)
                     and horses[str(n)].get("scratched"))]
    if len(field) < 2:
        return None
    s, p, pcts, raws, contrib = predict(fitted, with_stamps(rid, horses, mat_race), field, _num(detail.get("distance")))
    missing = material_gate(rid, field, pcts)
    if missing:
        return {"_withheld": missing}
    # scenario / bias: the procedure's computed steps (no odds).
    # The evaluation runs BEFORE the marks are dealt because its
    # pace points now enter the score (below); the bias stays
    # display-only, as the intraday refresh lane treats it.
    scenario, bias = {}, {}
    pace_pts, pace_reasons = {}, {}
    try:
        tb = fp._today_bias(details, detail.get("track"), detail.get("surface"), rid)
        base = fp.evaluate_detail(detail, agg, tb)
        if base:
            scenario, bias = base.get("scenario") or {}, base.get("bias") or {}
            pace_pts, pace_reasons = _pace_points(base)
    except Exception as exc:  # an overlay; never blocks the race
        print("NK_ORIGINAL_SCENARIO_WARN", rid, repr(exc))
    rank_contrib = None
    if RANK:
        Xr = rank_features(rid, field, raws)
        p = _soft(RANK["model"].predict(Xr), RANK["T"])
        rank_contrib = _rank_contrib(Xr, field)
    # (2026-12-20: no own-data blend — see the note at BLEND's
    # former home.  own_race is ignored.)
    # --- pace （展開）: the scenario's pace points enter the
    # probability in log space, p' ∝ p * exp(W * pace / T) -- for
    # the base model exactly "add W * pace to the score before its
    # softmax".  Until now the scenario was computed after the
    # marks were dealt and used for display only, so
    # positionPoints was a constant 0.0 and a horse the procedure
    # itself read as the lone front-runner of a slow pace (the
    # 2026-12-12 高知12R winner) got no credit for it.
    w_pace = pace_weight()
    pos_pts = {n: w_pace * pace_pts.get(n, 0.0) for n in field}
    pace_applied = bool(w_pace and any(pos_pts.values()))
    if pace_applied:
        adj = np.exp(np.array([pos_pts[n] for n in field]) / fitted["T"])
        p = p * adj
        p = p / p.sum()
    # --- nk_best context （最高値の文脈）: the credit a
    # member-#1 speed index gets depends on the race that
    # produced it (see BESTCTX_* above).  NAR races only — the
    # JRA side had too few traced bests to judge (n=30), so
    # 中央 is left exactly as it was.  Same log-space form as
    # the pace points; bestContextPoints carries the amount.
    ctx_pts, ctx_reasons = {}, {}
    if rid.startswith("nar-"):
        ctx_pts, ctx_reasons = _best_context_points(
            detail, horses, field, raws)
    w_ctx = bestctx_weight()
    best_pts = {n: w_ctx * ctx_pts.get(n, 0.0) for n in field}
    ctx_applied = bool(w_ctx and any(best_pts.values()))
    if ctx_applied:
        adj = np.exp(np.array([best_pts[n] for n in field])
                     / fitted["T"])
        p = p * adj
        p = p / p.sum()
    # --- tenkai （展開）: the own pace projection from the
    # horses' last five runs, cross-checked against netkeiba's
    # AI diagram (see _tenkai_overlay).  Same log-space form
    # as the overlays above; tenkaiPoints carries the applied
    # amount per horse, and the cross-check block rides on the
    # race block whether or not the weight lets it move
    # anything, so a race the pace reading leaves alone shows
    # that on its face.
    tk_raw, tk_reasons, tk_block = {}, {}, None
    try:
        tk_raw, tk_reasons, tk_block = _tenkai_overlay(
            detail, mat_race, field)
    except Exception as exc:  # an overlay; never blocks the race
        print("NK_ORIGINAL_TENKAI_WARN", rid, repr(exc))
    w_tk = tenkai_weight()
    tk_pts = {n: w_tk * tk_raw.get(n, 0.0) for n in field}
    tk_applied = bool(w_tk and any(tk_pts.values()))
    if tk_applied:
        adj = np.exp(np.array([tk_pts[n] for n in field])
                     / fitted["T"])
        p = p * adj
        p = p / p.sum()
    if tk_block is not None:
        tk_block["weight"] = w_tk
        tk_block["applied"] = sum(1 for v in tk_pts.values() if v)
    order = sorted(range(len(field)), key=lambda i: (-p[i], field[i]))
    rank = {field[i]: r + 1 for r, i in enumerate(order)}
    # Each horse gets a win probability and a top-3
    # probability from the finished index, and an S/A/B/C
    # grade from the top-3 probability (owner 2026-12-20).
    top3_arr = _top3_probs(p, fitted, field)
    top3_by = {field[i]: float(top3_arr[i]) for i in range(len(field))}
    # 印は、そのうえで当日の天候・馬場状態を再度加味して出す
    # (owner 2026-12-20): the dealing order is the top-3
    # order, with a horse that has a record on today's going
    # group moved by that record (factor 0.85..1.15); horses
    # without such a record are not adjusted.  Marks run
    # ◎○▲△☆ from the top of that order, one per type, at
    # most 6 horses in all; a field smaller than the sequence
    # simply runs out of horses — never padded to a number.
    # 注 is dealt apart from the order: it is the day's
    # 期待値馬 mark (deal_marks).
    going = going_fit_map(rid, detail.get("condition"))
    adj = {n: top3_by[n] * (0.85 + 0.30 * going[n]) if n in going
           else top3_by[n] for n in field}
    mark_order = sorted(field,
                        key=lambda n: (-adj[n], -top3_by[n], n))
    # 採用形 (owner 2026-12-22): on an opted-in run with a
    # foundation entry for this NAR race, the dealing order is
    # the adopted form's rank-sum order (candidates first, the
    # rest of the field behind them in the standard order).
    # The probabilities, grades and reasons stay the model's;
    # only the marks move.  Any gap in the foundation falls
    # back to the standard dealing above, never to a guess.
    adopted_info = None
    if rid.startswith("nar-") and ADOPTED:
        entry = ADOPTED.get(rid)
        if entry is not None:
            dealt = _adopted_order(entry, field, top3_by)
            if dealt is not None:
                a_order, a_keys = dealt
                rest = [n for n in mark_order if n not in set(a_order)]
                mark_order = list(a_order) + rest
                adopted_info = {"form": "adopted-v52",
                                "members": a_keys,
                                "order": list(a_order)}
    marks_assigned, chu_entry = deal_marks(mark_order, signal_entries)
    chu_number = next((n for n, m in marks_assigned.items()
                       if m == "注"), None)
    horses_out = []
    for i, n in enumerate(field):
        reasons = _reasons(n, pcts, raws,
                           rank_contrib or contrib, len(field))
        if pace_applied:
            for r in pace_reasons.get(n, []):
                reasons.append({"step": "pace",
                                "points": round(w_pace * float(r.get("points") or 0), 2),
                                "label": r.get("label")})
        if ctx_applied:
            reasons.extend(ctx_reasons.get(n, []))
        if tk_applied:
            for r in tk_reasons.get(n, []):
                reasons.append({"step": "tenkai",
                                "points": round(w_tk * float(r.get("points") or 0), 2),
                                "label": r.get("label")})
        entry = {
            "horseNumber": n,
            "abilityScore": round(float(s[i]), 3),
            "abilityRank": rank[n],
            "positionPoints": round(pos_pts[n], 2),
            "bestContextPoints": round(best_pts[n], 2),
            "tenkaiPoints": round(tk_pts[n], 2),
            "finePoints": 0.0,
            "score": round(float(s[i]) + pos_pts[n]
                           + best_pts[n] + tk_pts[n], 3),
            "probability": round(float(p[i]), 4),
            "top3Probability": round(top3_by[n], 4),
            "grade": _grade(top3_by[n]),
            "mark": marks_assigned.get(n, ""),
            "reasons": reasons,
        }
        if chu_entry is not None and n == chu_number:
            # The 注 horse's signal role, in the signals
            # file's own terms ("win" 単勝向き / "winPlace"
            # 単勝・紐向き), so the app can label the mark
            # with the same role as the 期待値馬 badges.
            entry["signalRole"] = chu_entry.get("role") or "win"
        horses_out.append(entry)
    ranked = sorted(horses_out, key=lambda h: h["abilityRank"])
    covered = sum(1 for n in field if str(n) in horses or n in horses)
    # How many runners' corner features stand on their own
    # recorded corners because the forecast diagram did not
    # cover that corner (see pace_corner_hist_map).
    hist_fill = {"corner3": 0, "corner4": 0}
    for n in field:
        mp = (horses.get(str(n)) or {}).get("pace")
        mp = mp if isinstance(mp, dict) else {}
        for key, feat in (("corner3", "pace_c3"),
                          ("corner4", "pace_c4")):
            cell = mp.get(key)
            if not (isinstance(cell, dict)
                    and _num(cell.get("pct")) is not None) \
                    and (raws.get(n) or {}).get(feat) is not None:
                hist_fill[key] += 1
    block = {
        "version": "original-v2",
        "rankModel": bool(RANK),
        "label": "オリジナル",
        "method": METHOD,
        "generation": "model",
        "oddsUsed": False,
        "probabilityMethod": (f"original index from netkeiba materials only — speed "
                              f"index, pace forecast, per-horse form and pedigree, "
                              f"data-analysis grades and sections, course-analysis "
                              f"records (within-race percentiles, softmax "
                              f"T={fitted['T']:.2f}); no odds, no market, no own-data "
                              f"model; corrections in 1% steps"
                              + (f"; pace position points x{w_pace:g} in the score"
                                 if pace_applied else "")
                              + (f"; nk_best context points x{w_ctx:g} in the score"
                                 if ctx_applied else "")
                              + (f"; tenkai (own pace projection, "
                                 f"cross-checked with netkeiba) points "
                                 f"x{w_tk:g} in the score"
                                 if tk_applied else "")
                              + "; win and top-3 probabilities dealt per horse, "
                                "graded S/A/B/C by the top-3 probability; marks "
                                "re-adjusted for today's weather/going, at most 6"),
        "gradeRule": ("S: 3着内率60%以上 / A: 45%以上 / "
                      "B: 30%以上 / C: 30%未満"),
        "markRule": ("印は3着内率の順（当日の天候・馬場状態で再度補正）"
                     "に上位から◎○▲△☆を1頭ずつ。注は期待値馬（信号）の"
                     "馬に付ける（複数いれば順位が上の馬。いないレース"
                     "には付けない）。最大6頭"
                     "（出走頭数が足りなければそこまで）。"
                     "使う印は◎○▲△☆注"),
        "going": {"condition": detail.get("condition"),
                  "weather": detail.get("weather"),
                  "adjustedHorses": len(going)},
        "ownDataBlend": False,
        "aggregateThrough": fitted["through"],
        "trainRaces": fitted["races"],
        "materialsCoverage": f"{covered}/{len(field)}",
        "paceCornerHistoryHorses": hist_fill,
        "scenario": scenario,
        "bias": bias,
        "tenkai": tk_block,
        "horses": horses_out,
        "ticketPlan": fp._ticket_plan(ranked, {
            int(h["horseNumber"]): float(h["winOdds"]) for h in detail.get("horses") or []
            if isinstance(h, dict) and h.get("horseNumber") and h.get("winOdds")
            and not h.get("scratched")}),
        "researchedAt": datetime.now(JST).isoformat(timespec="seconds"),
    }
    if adopted_info is not None:
        block["marksForm"] = "adopted-v52"
        block["adoptedForm"] = adopted_info
        block["markRule"] = (
            "印は採用形（自前指数の順位和：best/recent/rate"
            "＋nkBest＋本番3着内率）の順に上位から◎○▲△☆を"
            "1頭ずつ。注は期待値馬（信号）の馬に付ける"
            "（複数いれば順位が上の馬。いないレースには"
            "付けない）。最大6頭")
    return block


def build_day(date: str) -> dict:
    labels = load_labels()
    fitted = fit(date, labels)
    if fitted is None:
        raise SystemExit(f"not enough settled races before {date} to train")
    global RANK
    RANK = fit_rank(date, labels)
    print("NK_RANK", date, "races", RANK["races"] if RANK else 0, "T", round(RANK["T"], 2) if RANK else None)
    global ADOPTED
    ADOPTED = load_adopted_foundation(date)
    if adopted_marks_enabled():
        print("NK_ADOPTED", date, "foundation races", len(ADOPTED))
    day = _load_json(PACKS / "day" / f"{date}.json")
    if not isinstance(day, dict):
        raise SystemExit(f"no day pack for {date}")
    mats = load_materials(date)
    signals = load_signals(date)
    results_dir = DATA / "research" / "results"
    agg = fp._load_aggregates(results_dir, date) if results_dir.is_dir() else None
    details = {}
    for row in day.get("races") or []:
        rid = str(row.get("id") or "")
        det = _detail(rid)
        if isinstance(det, dict):
            details[rid] = det
    races, skipped, withheld = {}, [], {}
    for rid, det in details.items():
        if det.get("surface") == "障害" or "帯広" in rid:
            skipped.append(rid)
            continue
        mr = mats.get(rid)
        if not mr:
            skipped.append(rid)
            continue
        try:
            blk = build_block(rid, det, mr, fitted, agg, details, None,
                              signals.get(rid))
        except Exception as exc:  # one broken race must not kill the day
            withheld[rid] = {"missing": ["生成エラー"]}
            print("NK_ORIGINAL_RACE_ERROR", rid, repr(exc))
            continue
        if blk and blk.get("_withheld"):
            withheld[rid] = {"missing": blk["_withheld"]}
            print("NK_GATE_WITHHELD", rid, "材料不足:", "・".join(blk["_withheld"]))
        elif blk:
            races[rid] = blk
    for c, name in (("jra", "中央"), ("nar", "地方")):
        held = [r for r in withheld if r.startswith(c)]
        total = len(held) + sum(1 for r in races if r.startswith(c))
        if total and len(held) / total >= GATE_DAY_ALARM:
            groups = sorted({g for r in held for g in withheld[r]["missing"]})
            print(f"::error::{name}の材料が足りません：{len(held)}/{total}レースを見送り"
                  f"（欠けている材料：{'・'.join(groups)}）。収集を確認してください")
    attempted = [rid for rid, det in details.items()
                 if det.get("surface") != "障害" and "帯広" not in rid]
    if attempted and not races and not withheld:
        # 2026-12-22: the day's nk materials file was an empty
        # build (the collection's targets file was missing), so
        # every race was silently skipped and this generator
        # wrote - and the workflow committed - an empty original
        # file; the morning gate then read the day as done and
        # nothing was ever generated.  A day pack with races but
        # zero generated and zero withheld is a broken input, not
        # an empty day: fail instead of writing the empty file.
        raise SystemExit(
            f"no race generated for {date}: all {len(attempted)} "
            "races were skipped (no nk materials) - refusing to "
            "write an empty original file")
    print("NK_ORIGINAL", date, "races", len(races), "withheld", len(withheld), "skipped", len(skipped),
          "ownBlend", sum(1 for b in races.values() if b.get("ownDataBlend")),
          "chu", sum(1 for b in races.values() for h in b.get("horses") or []
                     if h.get("mark") == "注"),
          "trainRaces", fitted["races"], "T", round(fitted["T"], 2))
    return {"date": date, "version": "original-researched-v1",
            "generator": METHOD, "races": races, "withheld": withheld}


# --------------------------------------------------------- evaluation

def evaluate(last: int) -> dict:
    """Walk-forward: for each of the last `last` labelled dates,
    train on earlier dates only and score that date.  The market
    favourite (materials' final win odds) is the yardstick."""
    labels = load_labels()
    dates = sorted({v["date"] for v in labels.values()})[-last:]
    tot = {"races": 0, "top1": 0, "ll": 0.0, "fav_top1": 0, "fav_races": 0,
           "uniform_ll": 0.0, "top1_roi_back": 0.0, "top1_roi_n": 0}
    by_c = {}
    for date in dates:
        fitted = fit(date, labels)
        if fitted is None:
            continue
        mats = load_materials(date)
        for rid, lab in labels.items():
            if lab["date"] != date or rid not in mats:
                continue
            field = lab["field"]
            if len(field) < 3 or lab["winner"] not in field:
                continue
            mr = mats[rid]
            _, p, _, _, _ = predict(fitted, with_prev(rid, mr["horses"]), field, _race_distance(rid, mr))
            c = by_c.setdefault(rid[:3], {"races": 0, "top1": 0, "ll": 0.0,
                                         "fav_top1": 0, "fav_races": 0,
                                         "top1_roi_back": 0.0, "top1_roi_n": 0})
            w = field.index(lab["winner"])
            top = field[int(np.argmax(p))]
            for t in (tot, c):
                t["races"] += 1
                t["top1"] += int(top == lab["winner"])
                t["ll"] += -math.log(max(float(p[w]), 1e-9))
            tot["uniform_ll"] += math.log(len(field))
            odds = pack_odds(rid)
            if all(n in odds for n in field):
                fav = min(odds, key=odds.get)
                for t in (tot, c):
                    t["fav_races"] += 1
                    t["fav_top1"] += int(fav == lab["winner"])
                    t["top1_roi_n"] += 1
                    t["top1_roi_back"] += odds[top] if top == lab["winner"] else 0.0
    def summ(t):
        n = max(t["races"], 1)
        return {"races": t["races"],
                "honmeiWinRate": round(t["top1"] / n, 3),
                "logLoss": round(t["ll"] / n, 3),
                "favouriteWinRate": round(t["fav_top1"] / max(t["fav_races"], 1), 3),
                "honmeiWinROI": round(t["top1_roi_back"] / max(t["top1_roi_n"], 1), 3)}
    out = {"dates": dates, "all": {**summ(tot), "uniformLogLoss": round(tot["uniform_ll"] / max(tot["races"], 1), 3)},
           "byCircuit": {k: summ(v) for k, v in by_c.items()}}
    return out


def carry_over_previous(body: dict, out: Path) -> dict:
    """Never let a regeneration un-generate a race.

    On 2026-12-13 an emergency gate-off run produced the day's only
    complete file (every JRA race generated), and a later gate-on
    force run - meaning only to refresh the NAR context points -
    overwrote it with a partial file that withheld all of JRA again;
    the packs rebuilt from it then lost the JRA original.  So a race
    the previous file has and the new run did not generate (withheld
    for missing materials, or errored) is carried over from the
    previous file: a regeneration can add and refresh races, never
    remove them.  Races the new run did generate always win - their
    values are the fresh ones.
    """
    try:
        prev = json.loads(out.read_text(encoding="utf-8"))
    except Exception:
        return body
    if not isinstance(prev, dict) or prev.get("date") != body.get("date"):
        return body
    carried = []
    kept = []
    for rid, blk in (prev.get("races") or {}).items():
        if not isinstance(blk, dict):
            continue
        if rid not in body["races"]:
            body["races"][rid] = blk
            body["withheld"].pop(rid, None)
            carried.append(rid)
        elif blk.get("generation") == "researched":
            # A researched reading (the owner's procedure, read horse by
            # horse) is never overwritten by a model regeneration
            # (2026-12-18: the researched lane was restored by owner
            # order; this generator refreshes the file intraday and
            # must not un-read a race the reading has covered).
            body["races"][rid] = blk
            kept.append(rid)
    if carried:
        print("NK_ORIGINAL_CARRYOVER", body.get("date"),
              "carried", len(carried), "races from the previous file:",
              ",".join(sorted(carried)))
    if kept:
        print("NK_ORIGINAL_RESEARCHED_KEPT", body.get("date"),
              "kept", len(kept), "researched races over regeneration:",
              ",".join(sorted(kept)))
    return body


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--out", default="")
    ap.add_argument("--eval", action="store_true")
    ap.add_argument("--last", type=int, default=7)
    args = ap.parse_args()
    if args.eval:
        print(json.dumps(evaluate(args.last), ensure_ascii=False, indent=1))
        return 0
    if not args.date:
        ap.error("--date is required")
    body = build_day(args.date)
    # The model-only file first, from this run's own blocks (plus
    # whatever the previous model file had that this run did not
    # regenerate): it must exist even on a day whose
    # original_researched file is a researched file, so the
    # new-format block is never held hostage to the reading.
    model_out = MODEL_DIR / f"{args.date}.json"
    model_body = carry_over_previous(
        json.loads(json.dumps(body)), model_out)
    model_out.parent.mkdir(parents=True, exist_ok=True)
    model_out.write_text(json.dumps(model_body, ensure_ascii=False,
                                    indent=1), encoding="utf-8")
    print("NK_ORIGINAL_MODEL_FILE", args.date, "races",
          len(model_body.get("races") or {}), "withheld",
          len(model_body.get("withheld") or {}))
    out = Path(args.out) if args.out else OUT_DIR / f"{args.date}.json"
    body = carry_over_previous(body, out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
