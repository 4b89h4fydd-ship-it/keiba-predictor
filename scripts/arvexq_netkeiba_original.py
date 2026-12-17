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
    Revision (owner, 2026-12-15): the probability the marks are
    dealt from is now the average of this model's probability and
    the market's (normalised inverse win odds from the pack);
    netkeiba's index stays out of the marks and feeds only the
    期待値馬 (注) side.  Races whose pack odds do not cover every
    runner keep the model probability alone (marketBlend=false).
  * the bet decision keeps using odds downstream, as before:
    arvexq_original_scope.evaluate_seisen compares this view with
    the market (A: the standout is priced above its fair price,
    B: a weak favourite, C: a last-run excuse), and the posting
    lane buys only those.

Materials used (rewrite/data/nk_materials/<date>*.json, collected
nightly with the premium login): time index (best / recent-5
average / distance / course / last run / trend), best time at the
race distance, head-to-head record, sire course record, siblings,
newspaper marks, training grade, the netkeiba pace forecast
(start / 3rd / 4th corner position), running style, the horse
analysis grades, course jockey / trainer records, the form
deviation, and the stable comment's tone.  The odds fields the
materials also carry (odds.*, oddsForecast) are NOT read.

Model: a logistic regression on within-race percentiles of those
signals (plus a missing flag per signal), trained walk-forward on
every settled race dated BEFORE the target date (labels: the
settled odds-free datasets rewrite/data/oddsfree_{nar,jra}/
dataset.json), with a softmax temperature fitted on the latest
dates of the training side only.  Scenario, bias and the ticket
shape are the procedure's computed steps from arvexq_four_pillar;
the scenario's pace points also enter the score (x0.25, owner
2026-12-13) — the bias does not.

Output: rewrite/data/original_researched/<date>.json in the same
block shape the attach step (arvexq_researched_original) reads,
with generation="netkeiba-model" and method
"netkeiba-all-model-v1" on its face; oddsUsed=true and
marketBlend=true on races where the market average was applied.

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
METHOD = "arvexq-original-model-v1"  # neutral name in public files (2026-12-09)
MARKS = ("◎", "○", "▲", "△", "☆")
MARK_CUMULATIVE, MARK_MIN, MARK_MAX = 0.75, 2, 8
MIN_TRAIN_RACES = 60
JST = timezone(timedelta(hours=9))

PRESS_POINTS = {"◎": 5, "○": 4, "◯": 4, "▲": 3, "△": 2, "☆": 1, "注": 1,
                "穴": 1, "✓": 0.5, "&#10003": 0.5}
GRADE_POINTS = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1, "E": 0}
SECTION_POINTS = {"◎": 3, "○": 2, "◯": 2, "△": 1, "×": 0, "✕": 0}
STYLE_ORD = {"逃げ": 0, "先行": 1, "差し": 2, "追込": 3, "追い込み": 3}

#: Feature name -> Japanese label used in the per-horse reasons.
FEATURES = {
    "nk_best": "タイム指数（最高値）",
    "nk_avg5": "タイム指数（近5走平均）",
    "nk_dist": "タイム指数（同距離）",
    "nk_course": "タイム指数（同コース）",
    "nk_last": "タイム指数（前走）",
    "nk_trend": "タイム指数の上昇傾向",
    "best_time": "この距離の持ち時計",
    "h2h": "対戦成績",
    "sire_course": "父のこのコース成績",
    "siblings": "兄弟の勝ち上がり",
    "press": "新聞の印",
    "press_top": "新聞の◎の数",
    "train_grade": "調教評価",
    "pace_start": "スタートの位置取り予想",
    "pace_c3": "3コーナーの位置取り予想",
    "pace_c4": "4コーナーの位置取り予想",
    "style": "脚質",
    "ha_overall": "馬分析の総合評価",
    "ha_sections": "馬分析の項目評価",
    "trainer_course": "調教師のこのコース成績",
    "jockey_course": "騎手のこのコース成績",
    "form_dev": "調子の偏差値",
    "comment": "厩舎コメント",
    "prev_fin": "前走の着順",
    # 競馬ブック features (kb_press / kb_press_top / kb_cpu /
    # kb_danwa / kb_arrow) were removed on 2026-12-13 (owner
    # decision: 競馬ブックを外す). The source is no longer
    # collected, and its materials are no longer inputs here.
}
#: Features where a SMALLER raw value is better (negated before
#: the percentile so that 1.0 always reads "best in the field").
LOWER_IS_BETTER = {"best_time", "pace_start", "pace_c3", "pace_c4", "style"}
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


def market_probability(detail: dict, field: list[int]):
    """The market probability vector aligned with `field`
    (normalised inverse win odds from the pack detail), or None
    when any runner lacks odds — the caller then keeps the
    model's probability alone."""
    odds = {}
    for h in (detail or {}).get("horses") or []:
        if isinstance(h, dict) and h.get("horseNumber") \
                and not h.get("scratched"):
            v = _num(h.get("winOdds"))
            if v and v > 0:
                odds[int(h["horseNumber"])] = float(v)
    if any(n not in odds for n in field):
        return None
    inv = np.array([1.0 / odds[n] for n in field], dtype=float)
    return inv / inv.sum()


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
    bt = h.get("bestTime") or {}
    if isinstance(bt, dict) and race_distance and _num(bt.get("distance")) == _num(race_distance):
        f["best_time"] = _num(bt.get("seconds"))
    hh = h.get("headToHead") or {}
    if isinstance(hh, dict) and (hh.get("duels") or 0) > 0:
        f["h2h"] = _shrunk(hh.get("ahead"), hh.get("duels"), 0.5, 3.0)
    ped = h.get("pedigree") or {}
    sc = ped.get("sireCourse") if isinstance(ped, dict) else None
    if isinstance(sc, dict):
        f["sire_course"] = _shrunk(sc.get("top3"), sc.get("starts"), 0.25, 30.0)
    sib = ped.get("siblings") if isinstance(ped, dict) else None
    if isinstance(sib, dict) and (sib.get("count") or 0) > 0:
        f["siblings"] = _shrunk(sib.get("wins"), sib.get("count"), 0.3, 3.0)
    press = h.get("press") or {}
    marks = press.get("marks") if isinstance(press, dict) else None
    if isinstance(marks, dict):
        pts = [PRESS_POINTS.get(str(m).strip(), 0) for m in marks.values()]
        f["press"] = float(sum(pts))
        f["press_top"] = float(sum(1 for m in marks.values() if str(m).strip() == "◎"))
    g = h.get("grade")
    if g is None and isinstance(press, dict) and press.get("chokyo"):
        tail = str(press["chokyo"]).strip()[-1:]
        g = tail if tail in GRADE_POINTS else None
    if g is not None and str(g).strip() in GRADE_POINTS:
        f["train_grade"] = float(GRADE_POINTS[str(g).strip()])
    pace = h.get("pace") or {}
    if isinstance(pace, dict):
        for key, name in (("start", "pace_start"), ("corner3", "pace_c3"),
                          ("corner4", "pace_c4")):
            p = pace.get(key)
            if isinstance(p, dict):
                f[name] = _num(p.get("pct"))
    st = h.get("styleClass")
    if st in STYLE_ORD:
        f["style"] = float(STYLE_ORD[st])
    ha = h.get("horseAnalysis") or {}
    if isinstance(ha, dict):
        ov = str(ha.get("overall") or "").strip()
        if ov in GRADE_POINTS:
            f["ha_overall"] = float(GRADE_POINTS[ov])
        secs = ha.get("sections")
        if isinstance(secs, dict):
            pts = [SECTION_POINTS[str(v).strip()] for v in secs.values()
                   if str(v).strip() in SECTION_POINTS]
            if pts:
                f["ha_sections"] = sum(pts) / len(pts)
    cp = h.get("coursePersons") or {}
    if isinstance(cp, dict):
        t = cp.get("trainer")
        if isinstance(t, dict):
            f["trainer_course"] = _shrunk(t.get("wins"), t.get("starts"), 0.08, 30.0)
        j = cp.get("jockey")
        if isinstance(j, dict):
            f["jockey_course"] = _shrunk(j.get("wins"), j.get("starts"), 0.08, 30.0)
    f["form_dev"] = _num(h.get("nkFormDev"))
    f["prev_fin"] = _num(h.get("_prev_fin"))
    text = h.get("stableComment") or h.get("comment_text")
    if isinstance(text, dict):
        text = text.get("text") or text.get("comment")
    if text:
        f["comment"] = float(fp._comment_points(str(text)))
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
            X, _, _ = race_matrix(with_prev(rid, mr["horses"]), lab["field"], _race_distance(rid, mr))
            gid = len(groups)
            for i, n in enumerate(lab["field"]):
                rows.append(X[i])
                ys.append(1 if n == lab["winner"] else 0)
                groups.append(gid)
                dates.append(date)
    if not rows:
        return None
    return np.array(rows), np.array(ys), np.array(groups), np.array(dates)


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
           "nk_course": "nk_course", "press": "press_all",
           "pace_start": "pace_start_pct", "pace_c3": "pace_c3_pct",
           "pace_c4": "pace_c4_pct", "style": "style_ord",
           "ha_overall": "ha_overall", "ha_sections": "ha_sections",
           "siblings": "siblings_wr", "sire_course": "sire_course_wr",
           "trainer_course": "course_trainer", "jockey_course": "course_jockey",
           "form_dev": "form_dev", "prev_fin": "prev_fin"}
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
        v = sig.get("best_time")  # stored higher-is-better; ours is seconds
        r["best_time"] = -float(v) if isinstance(v, (int, float)) else None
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
        X, _, _ = race_matrix(with_prev(rid, mr["horses"]), field, _race_distance(rid, mr))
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
    X, y, g, d = ts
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
            "through": max(ud)}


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


#: 地方の合体版 (2026-12-09): log p = A*log p_netkeiba + B*own score,
#: fitted on 451 NAR races (11/19-12/08, walk-forward predictions).
BLEND_A, BLEND_B = 0.60, 0.89
OWN_DIR = DATA / "owndata_scores"


def load_own(date: str) -> dict:
    d = _load_json(OWN_DIR / f"{date}.json")
    return (d or {}).get("races") or {} if isinstance(d, dict) else {}


def blend_own(p: np.ndarray, field: list[int], own_race: dict | None):
    """NAR only: mix in the own-data model when it scored every runner."""
    if not own_race or any(str(n) not in own_race for n in field):
        return p, False
    z = BLEND_A * np.log(np.maximum(p, 1e-9)) + BLEND_B * np.array(
        [float(own_race[str(n)]) for n in field])
    z -= z.max()
    q = np.exp(z)
    return q / q.sum(), True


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
                    v = sig.get("best_time")
                    r["best_time"] = -float(v) if isinstance(v, (int, float)) else None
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
            _, _, raws = race_matrix(with_prev(rid, mr["horses"]), field, _race_distance(rid, mr))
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
GATE_GROUPS = {
    "タイム指数": ("nk_best",),
    "新聞の印": ("press",),
    "騎手": ("jockey_course",),
    "前走": ("prev_fin",),
}
GATE_REQUIRED = {
    "jra": ("タイム指数", "新聞の印", "騎手", "前走"),
    "nar": ("タイム指数", "新聞の印", "騎手", "前走"),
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
PACE_WEIGHT = 0.25


def pace_weight() -> float:
    """PACE_WEIGHT, overridable per run with
    ARVEXQ_ORIGINAL_PACE_WEIGHT (0 restores the pre-2026-12-13
    behaviour: scenario computed for display only)."""
    raw = os.environ.get("ARVEXQ_ORIGINAL_PACE_WEIGHT")
    if not raw:
        return PACE_WEIGHT
    try:
        return float(raw)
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
    ARVEXQ_ORIGINAL_BESTCTX_WEIGHT=0 turns the overlay off)."""
    raw = os.environ.get("ARVEXQ_ORIGINAL_BESTCTX_WEIGHT")
    if not raw:
        return 1.0
    try:
        return float(raw)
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


def build_block(rid: str, detail: dict, mat_race: dict, fitted, agg, details,
                own_race: dict | None = None) -> dict | None:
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
    s, p, pcts, raws, contrib = predict(fitted, with_prev(rid, horses), field, _num(detail.get("distance")))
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
    if RANK:
        p = _soft(RANK["model"].predict(rank_features(rid, field, raws)), RANK["T"])
    blended = False
    if rid.startswith("nar-"):
        p, blended = blend_own(p, field, own_race)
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
    # --- market average (owner 2026-12-15): the probability the
    # marks are dealt from is the average of the model's
    # probability (above) and the market's.  Re-measured on the
    # production probabilities of 2026-12-07..14 (341 settled
    # races, pack final odds): the blend's #1 top-3 rate 0.689
    # vs the market alone 0.689 and the model alone 0.648
    # (地方 0.730 vs 0.726; 中央 top-3 0.522 vs 0.537 with the
    # win rate up 0.239 -> 0.299).  The app's printed win rate
    # shows this same blended probability as-is.
    mkt_p = market_probability(detail, field)
    market_blended = mkt_p is not None
    if market_blended:
        p = 0.5 * p + 0.5 * mkt_p
    order = sorted(range(len(field)), key=lambda i: (-p[i], field[i]))
    rank = {field[i]: r + 1 for r, i in enumerate(order)}
    # 印の数をレースに合わせる (owner 2026-12-12 "各レースに合った印を" ->
    # "やって"): mark from the top until the probabilities add up to 75%,
    # at least 2 and at most 8 runners; ◎○▲ then △ for the rest.
    # Past 2,725 races: 地方 3.9 marks on average with the winner inside
    # 79%, 中央 5.6 marks / 77%; ◎ itself is unchanged.
    n_marks, acc = 0, 0.0
    for i in order:
        n_marks += 1
        acc += float(p[i])
        if acc >= MARK_CUMULATIVE or n_marks >= MARK_MAX:
            break
    n_marks = max(MARK_MIN, min(n_marks, len(field)))
    marks_by_rank = {r: (("◎", "○", "▲")[r - 1] if r <= 3 else "△") for r in range(1, n_marks + 1)}
    horses_out = []
    for i, n in enumerate(field):
        reasons = _reasons(n, pcts, raws, contrib, len(field))
        if pace_applied:
            for r in pace_reasons.get(n, []):
                reasons.append({"step": "pace",
                                "points": round(w_pace * float(r.get("points") or 0), 2),
                                "label": r.get("label")})
        if ctx_applied:
            reasons.extend(ctx_reasons.get(n, []))
        horses_out.append({
            "horseNumber": n,
            "abilityScore": round(float(s[i]), 3),
            "abilityRank": rank[n],
            "positionPoints": round(pos_pts[n], 2),
            "bestContextPoints": round(best_pts[n], 2),
            "finePoints": 0.0,
            "score": round(float(s[i]) + pos_pts[n]
                           + best_pts[n], 3),
            "probability": round(float(p[i]), 4),
            "mark": marks_by_rank.get(rank[n], ""),
            "reasons": reasons,
        })
    ranked = sorted(horses_out, key=lambda h: h["abilityRank"])
    covered = sum(1 for n in field if str(n) in horses or n in horses)
    return {
        "version": "original-v2",
        "rankModel": bool(RANK),
        "label": "オリジナル",
        "method": METHOD,
        "generation": "model",
        "oddsUsed": market_blended,
        "marketBlend": market_blended,
        "probabilityMethod": (f"logistic regression over within-race percentiles of the "
                              f"race materials, softmax T={fitted['T']:.2f}"
                              + ("; averaged with the market probability "
                                 "(normalised inverse win odds)"
                                 if market_blended else "; no odds")
                              + (f"; blended with the own-data model (official results, "
                                 f"LightGBM) A={BLEND_A} B={BLEND_B}" if blended else "")
                              + (f"; pace position points x{w_pace:g} in the score"
                                 if pace_applied else "")
                              + (f"; nk_best context points x{w_ctx:g} in the score"
                                 if ctx_applied else "")),
        "ownDataBlend": blended,
        "aggregateThrough": fitted["through"],
        "trainRaces": fitted["races"],
        "materialsCoverage": f"{covered}/{len(field)}",
        "scenario": scenario,
        "bias": bias,
        "horses": horses_out,
        "ticketPlan": fp._ticket_plan(ranked, {
            int(h["horseNumber"]): float(h["winOdds"]) for h in detail.get("horses") or []
            if isinstance(h, dict) and h.get("horseNumber") and h.get("winOdds")
            and not h.get("scratched")}),
        "researchedAt": datetime.now(JST).isoformat(timespec="seconds"),
    }


def build_day(date: str) -> dict:
    labels = load_labels()
    fitted = fit(date, labels)
    if fitted is None:
        raise SystemExit(f"not enough settled races before {date} to train")
    global RANK
    RANK = fit_rank(date, labels)
    print("NK_RANK", date, "races", RANK["races"] if RANK else 0, "T", round(RANK["T"], 2) if RANK else None)
    day = _load_json(PACKS / "day" / f"{date}.json")
    if not isinstance(day, dict):
        raise SystemExit(f"no day pack for {date}")
    mats = load_materials(date)
    own = load_own(date)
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
            blk = build_block(rid, det, mr, fitted, agg, details, own.get(rid))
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
    print("NK_ORIGINAL", date, "races", len(races), "withheld", len(withheld), "skipped", len(skipped),
          "ownBlend", sum(1 for b in races.values() if b.get("ownDataBlend")),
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
    out = Path(args.out) if args.out else OUT_DIR / f"{args.date}.json"
    body = carry_over_previous(body, out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
