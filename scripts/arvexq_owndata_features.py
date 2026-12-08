#!/usr/bin/env python3
"""Own-data features (自前データ) — the original's materials rebuilt
from the official results only (owner, 2026-12-08: "自前のデータかー
今に近づけるには？" "いや今からや").

Why: netkeiba refused the runners' logins from 12/8, and its terms
limit publishing what its premium pages show. The official results
(rewrite/data/research/results, 2025-01-01 onward, plus the settled
race packs after the archive ends) carry times, corner positions,
last 3F, jockeys, trainers, carried weight, going and payouts —
enough to rebuild most of what the netkeiba materials gave:

  * an own speed index: each run's time against the course's base
    time (track x surface x distance, median of the 3rd-place time
    in earlier races), minus the day's track variant (the day's mean
    residual on that track and surface), per 1000 m, with a carried
    weight correction;
  * position: the early position (first corner / field size) of the
    recent runs, and the race's count of likely front-runners;
  * aptitude: the horse's own record on the track, at the distance
    band, on the going, shrunk toward the average;
  * people: the jockey's and trainer's win rates (overall and on the
    track), a jockey switch.

Nothing about odds or popularity is used (the owner keeps odds for
the bet stage only).  Every feature of a race is computed from races
on EARLIER dates only: a date's results enter the state after all of
that date's races are featurised.

    python scripts/arvexq_owndata_features.py --out /tmp/owndata.parquet
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import statistics
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "rewrite" / "data" / "research" / "results"
PACKS = ROOT / "arvexq" / "ui" / "static" / "api-static"

GOING_GROUP = {"良": "dry", "稍重": "wet", "稍": "wet", "重": "heavy", "不良": "heavy", "不": "heavy"}


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _dist_band(d):
    if not d:
        return None
    d = int(d)
    return "sprint" if d < 1300 else "mile" if d < 1700 else "middle" if d < 2100 else "long"


def load_races() -> list[dict]:
    """Every settled race, oldest first: archive + packs after it."""
    races = []
    last_archive = None
    for f in sorted(glob.glob(str(ARCHIVE / "*.json"))):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        date = d.get("date") or Path(f).stem
        last_archive = date
        rs = d.get("races") or {}
        items = rs.items() if isinstance(rs, dict) else ((r.get("id"), r) for r in rs)
        for rid, r in items:
            if not isinstance(r, dict) or not r.get("finishers"):
                continue
            races.append(_norm_archive(str(rid or ""), date, r))
    for f in sorted(glob.glob(str(PACKS / "race" / "*.json"))):
        rid = Path(f).stem
        date = rid.split("-", 1)[1][:10] if "-" in rid else ""
        if not date or (last_archive and date <= last_archive):
            continue
        try:
            det = json.loads(Path(f).read_text(encoding="utf-8")).get("detail") or {}
        except Exception:
            continue
        res = det.get("result") or {}
        if res.get("status") != "確定" or not res.get("finishers"):
            continue
        races.append(_norm_pack(rid, det))
    races = [r for r in races if r and r["runners"]]
    races.sort(key=lambda r: (r["date"], r["id"]))
    return races


def _norm_archive(rid, date, r):
    circuit = rid.split("-")[0] if rid else ""
    if "帯広" in rid or r.get("surface") == "障害":
        return None
    runners = []
    for x in r.get("finishers") or []:
        if not x.get("name") or not x.get("finish"):
            continue
        runners.append({
            "num": int(x.get("horseNumber") or 0), "name": str(x["name"]),
            "finish": int(x["finish"]), "time": _num(x.get("timeSeconds")),
            "corners": x.get("cornerPositions") or [], "last3f": _num(x.get("last3FSeconds")),
            "jockey": str(x.get("jockey") or ""), "trainer": str(x.get("trainer") or ""),
            "weight": _num(x.get("carriedWeight")), "frame": int(x.get("frameNumber") or 0),
            "pop": _num(x.get("popularity")),
        })
    pay = {}
    for p in r.get("payouts") or []:
        if p.get("type") in ("単勝", "複勝"):
            pay[(p["type"], str(p.get("combination")))] = int(p.get("amount") or 0)
    return {"id": rid, "date": date, "circuit": circuit, "track": str(r.get("track") or ""),
            "surface": str(r.get("surface") or ""), "distance": _num(r.get("distance")),
            "going": GOING_GROUP.get(str(r.get("condition") or "")), "title": str(r.get("title") or ""),
            "runners": runners, "pay": pay}


def _norm_pack(rid, det):
    if "帯広" in rid or det.get("surface") == "障害":
        return None
    meta = {int(h["horseNumber"]): h for h in det.get("horses") or []
            if isinstance(h, dict) and h.get("horseNumber")}
    runners = []
    for x in (det.get("result") or {}).get("finishers") or []:
        n = int(x.get("horseNumber") or 0)
        m = meta.get(n, {})
        if not x.get("finish"):
            continue
        runners.append({
            "num": n, "name": str(x.get("name") or m.get("name") or ""), "finish": int(x["finish"]),
            "time": _num(x.get("timeSeconds")), "corners": x.get("cornerPositions") or [],
            "last3f": _num(x.get("last3FSeconds")), "jockey": str(m.get("jockey") or ""),
            "trainer": str(m.get("trainer") or ""), "weight": _num(m.get("carriedWeight")),
            "frame": int(x.get("frameNumber") or 0), "pop": _num(x.get("popularity")),
        })
    pay = {}
    for p in (det.get("result") or {}).get("payouts") or []:
        if p.get("type") in ("単勝", "複勝"):
            pay[(p["type"], str(p.get("combination")).replace(" ", ""))] = int(p.get("amount") or 0)
    return {"id": rid, "date": str(det.get("date") or rid.split("-", 1)[1][:10]),
            "circuit": rid.split("-")[0], "track": str(det.get("track") or ""),
            "surface": str(det.get("surface") or ""), "distance": _num(det.get("distance")),
            "going": GOING_GROUP.get(str(det.get("condition") or "")), "title": str(det.get("title") or ""),
            "runners": runners, "pay": pay}


class State:
    """Everything known after the dates already processed."""

    def __init__(self):
        self.base = defaultdict(lambda: deque(maxlen=60))   # course -> 3rd-place times
        self.horse = defaultdict(lambda: deque(maxlen=12))  # name -> recent runs
        self.jockey = defaultdict(lambda: [0, 0])           # name -> [wins, starts]
        self.jockey_track = defaultdict(lambda: [0, 0])
        self.trainer = defaultdict(lambda: [0, 0])
        self.jockey_early = defaultdict(lambda: deque(maxlen=200))

    @staticmethod
    def course(r):
        return (r["track"], r["surface"], int(r["distance"] or 0))

    def base_time(self, r):
        q = self.base.get(self.course(r))
        return statistics.median(q) if q and len(q) >= 5 else None

    def update(self, day_races):
        # day variant per (track, surface): mean residual of the day
        resid = defaultdict(list)
        for r in day_races:
            b = self.base_time(r)
            if b is None or not r["distance"]:
                continue
            for x in r["runners"]:
                if x["time"] and x["finish"] <= 5:
                    resid[(r["track"], r["surface"])].append((x["time"] - b) / (r["distance"] / 1000))
        variant = {k: statistics.median(v) for k, v in resid.items() if len(v) >= 6}
        for r in day_races:
            b = self.base_time(r)
            field = len(r["runners"])
            v = variant.get((r["track"], r["surface"]), 0.0)
            times = [x["time"] for x in r["runners"] if x["time"]]
            l3 = [x["last3f"] for x in r["runners"] if x["last3f"]]
            l3m = statistics.median(l3) if l3 else None
            for x in r["runners"]:
                speed = None
                if b is not None and x["time"] and r["distance"]:
                    per_k = (x["time"] - b) / (r["distance"] / 1000) - v
                    w = (x["weight"] - 55.0) * 0.012 if x["weight"] else 0.0
                    speed = round(-(per_k - w) * 10, 3)   # higher = faster
                early = None
                if x["corners"] and field:
                    try:
                        early = (float(x["corners"][0]) - 1) / max(field - 1, 1)
                    except (TypeError, ValueError):
                        early = None
                self.horse[x["name"]].append({
                    "date": r["date"], "speed": speed, "finish": x["finish"], "field": field,
                    "fpct": (x["finish"] - 1) / max(field - 1, 1), "early": early,
                    "l3rel": (x["last3f"] - l3m) if (x["last3f"] and l3m) else None,
                    "track": r["track"], "surface": r["surface"], "band": _dist_band(r["distance"]),
                    "dist": r["distance"], "going": r["going"], "jockey": x["jockey"],
                })
                win = 1 if x["finish"] == 1 else 0
                for table, key in ((self.jockey, x["jockey"]), (self.jockey_track, (x["jockey"], r["track"])),
                                   (self.trainer, x["trainer"])):
                    if key:
                        table[key][0] += win
                        table[key][1] += 1
                if x["jockey"] and early is not None:
                    self.jockey_early[x["jockey"]].append(early)
            third = sorted(t for t in times)[2] if len(times) >= 3 else None
            if third and r["distance"]:
                self.base[self.course(r)].append(third)


def _rate(wl, base, k):
    w, n = wl
    return (w + base * k) / (n + k)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def runner_features(st: State, r: dict, x: dict) -> dict:
    hist = list(st.horse.get(x["name"], []))
    hist.reverse()  # newest first
    sp = [h["speed"] for h in hist]
    f = {}
    f["n_runs"] = len(hist)
    f["sp_last"] = sp[0] if sp else None
    f["sp_avg3"] = _mean(sp[:3])
    f["sp_avg5"] = _mean(sp[:5])
    f["sp_best5"] = max([s for s in sp[:5] if s is not None], default=None)
    f["sp_best_dist"] = max([h["speed"] for h in hist if h["speed"] is not None
                             and h["band"] == _dist_band(r["distance"]) and h["surface"] == r["surface"]], default=None)
    f["sp_best_track"] = max([h["speed"] for h in hist if h["speed"] is not None
                              and h["track"] == r["track"] and h["surface"] == r["surface"]], default=None)
    s2 = [s for s in sp[:2] if s is not None]
    s3 = [s for s in sp[2:5] if s is not None]
    f["sp_trend"] = (sum(s2) / len(s2) - sum(s3) / len(s3)) if s2 and s3 else None
    f["fpct_avg3"] = _mean([h["fpct"] for h in hist[:3]])
    f["fpct_last"] = hist[0]["fpct"] if hist else None
    f["early_avg3"] = _mean([h["early"] for h in hist[:3]])
    f["l3rel_avg3"] = _mean([h["l3rel"] for h in hist[:3]])
    f["days_since"] = None
    if hist:
        from datetime import date as _d
        a = _d.fromisoformat(r["date"]); b = _d.fromisoformat(hist[0]["date"])
        f["days_since"] = (a - b).days
    f["dist_change"] = (abs(math.log(r["distance"] / hist[0]["dist"]))
                        if hist and r["distance"] and hist[0]["dist"] else None)
    f["surface_switch"] = (1.0 if hist and hist[0]["surface"] != r["surface"] else 0.0) if hist else None
    def apt(pred):
        hs = [h for h in hist if pred(h)]
        if not hs:
            return None
        top3 = sum(1 for h in hs if h["finish"] <= 3)
        return (top3 + 0.3 * 3) / (len(hs) + 3)
    f["apt_track"] = apt(lambda h: h["track"] == r["track"] and h["surface"] == r["surface"])
    f["apt_band"] = apt(lambda h: h["band"] == _dist_band(r["distance"]) and h["surface"] == r["surface"])
    f["apt_going"] = apt(lambda h: h["going"] == r["going"]) if r["going"] else None
    f["jockey_win"] = _rate(st.jockey.get(x["jockey"], [0, 0]), 0.08, 40) if x["jockey"] else None
    f["jockey_track_win"] = _rate(st.jockey_track.get((x["jockey"], r["track"]), [0, 0]), 0.08, 40) if x["jockey"] else None
    f["trainer_win"] = _rate(st.trainer.get(x["trainer"], [0, 0]), 0.08, 40) if x["trainer"] else None
    je = st.jockey_early.get(x["jockey"])
    f["jockey_early"] = (sum(je) / len(je)) if je and len(je) >= 10 else None
    f["jockey_switch"] = (1.0 if hist and hist[0]["jockey"] and x["jockey"] != hist[0]["jockey"] else 0.0) if hist else None
    f["weight"] = x["weight"]
    f["frame_pct"] = (x["num"] - 1) / max(len(r["runners"]) - 1, 1) if x["num"] else None
    return f


FEATURES = ["n_runs", "sp_last", "sp_avg3", "sp_avg5", "sp_best5", "sp_best_dist", "sp_best_track",
            "sp_trend", "fpct_avg3", "fpct_last", "early_avg3", "l3rel_avg3", "days_since", "dist_change",
            "surface_switch", "apt_track", "apt_band", "apt_going", "jockey_win", "jockey_track_win",
            "trainer_win", "jockey_early", "jockey_switch", "weight", "frame_pct"]
#: features compared within the race (rank percentile + gap to the race's best)
RELATIVE = ["sp_last", "sp_avg3", "sp_avg5", "sp_best5", "sp_best_dist", "sp_best_track",
            "fpct_avg3", "early_avg3", "l3rel_avg3", "apt_track", "apt_band", "jockey_win",
            "jockey_track_win", "trainer_win"]


def race_rows(st: State, r: dict) -> list[dict]:
    rows = []
    for x in r["runners"]:
        f = runner_features(st, r, x)
        f.update({"race_id": r["id"], "date": r["date"], "circuit": r["circuit"], "num": x["num"],
                  "name": x["name"], "field": len(r["runners"]), "win": 1 if x["finish"] == 1 else 0,
                  "top3": 1 if x["finish"] <= 3 else 0,
                  "pop_eval_only": x.get("pop"),
                  "win_pay": r["pay"].get(("単勝", str(x["num"])), 0),
                  "place_pay": r["pay"].get(("複勝", str(x["num"])), 0)})
        rows.append(f)
    # within-race relatives
    for k in RELATIVE:
        vals = [row[k] for row in rows if row[k] is not None]
        if not vals:
            for row in rows:
                row[k + "_rk"] = None; row[k + "_gap"] = None
            continue
        hi = max(vals); srt = sorted(vals)
        for row in rows:
            v = row[k]
            row[k + "_rk"] = (srt.index(v) / max(len(srt) - 1, 1)) if v is not None else None
            row[k + "_gap"] = (v - hi) if v is not None else None
    fronts = sum(1 for row in rows if row["early_avg3"] is not None and row["early_avg3"] < 0.2)
    for row in rows:
        row["race_fronts"] = fronts
        row["race_field"] = len(rows)
    return rows


def build(races) -> pd.DataFrame:
    st = State()
    out = []
    i = 0
    while i < len(races):
        d = races[i]["date"]
        day = []
        while i < len(races) and races[i]["date"] == d:
            day.append(races[i]); i += 1
        for r in day:
            out.extend(race_rows(st, r))
        st.update(day)
    return pd.DataFrame(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/owndata.parquet")
    a = ap.parse_args()
    races = load_races()
    print("races", len(races), races[0]["date"], races[-1]["date"])
    df = build(races)
    df.to_parquet(a.out)
    print("rows", len(df), "->", a.out)


if __name__ == "__main__":
    main()
