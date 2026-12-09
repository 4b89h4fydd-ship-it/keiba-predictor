#!/usr/bin/env python3
"""鉄板◎ (owner 2026-12-09: "売るねん" "ちゃんとしたやつ出して").

The morning's NAR favourites that the market still underrates.

How: a Benter-style conditional logit on every settled NAR race before
the date — utility = b * log(market probability) + w . features, where
the features are the own-data materials (arvexq_owndata_features: speed,
position, form, aptitude, people).  The market enters as the base, so
the weights learn only what the odds leave out ("見落とし度" = w . x,
relative to the race mean).

Walk-forward Jul 2025 - Nov 2026 (NAR without ばんえい, refit monthly,
final odds; corrected 2026-12-10 — the first figures included ばんえい):
  favourite, all                 win ROI 82%
  favourite, 見落とし度 top 5%   win 56.1%  win ROI 92%  place ROI 88%
                                 (2025: 92%, 2026: 91%; 1,550 horses)
  favourite >= 2.0x, top 5%      win 37.8%  win ROI 92%  place ROI 80%
                                 (2025: 86%, 2026: 98%; 495 horses)
The 2.0 floor (owner 2026-12-09) was chosen on the uncorrected figures
(100% vs 95%); corrected, both return 92%, so the floor is off again
(owner 2026-12-10: "外すのが自然").

    python scripts/arvexq_teppan.py --date 2026-12-10
writes rewrite/data/teppan/<date>.json
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arvexq_owndata_features as F  # noqa: E402
import arvexq_owndata_scores as OS  # noqa: E402

ROOT = HERE.parent
OUT_DIR = ROOT / "rewrite" / "data" / "teppan"
METHOD = "teppan-benter-v1"
JST = timezone(timedelta(hours=9))
TRAIN_FROM = "2025-03-01"
TOP_QUANTILE = 0.95
LAMBDA = 3.0
MIN_FIELD = 6
MIN_ODDS = 1.0  # no floor (owner 2026-12-10: same 92% ROI, win 37.8% -> 56.1%)

BASE_FEATURES = ([k + "_rk" for k in F.RELATIVE] + [k + "_gap" for k in F.RELATIVE]
                 + ["n_runs", "sp_trend", "days_since", "dist_change", "surface_switch",
                    "apt_going", "jockey_switch", "weight", "frame_pct", "race_fronts",
                    "early_avg3", "jockey_early", "fpct_last"])

# Plain-language reasons, by feature family (only positive pushes are named).
REASONS = [
    ("early_avg3", "前に行ける（先行力がある）"),
    ("jockey_early", "騎手が前に行かせるタイプ"),
    ("fpct_last", "前走の着順が良い"),
    ("fpct_avg3", "近走の着順が安定している"),
    ("sp_best_dist", "この距離での時計が上位"),
    ("sp_best_track", "このコースでの時計が上位"),
    ("sp_best5", "近走の最高スピードが上位"),
    ("sp_avg", "近走のスピードが上位"),
    ("sp_last", "前走のスピードが上位"),
    ("sp_trend", "調子が上向き"),
    ("l3rel", "上がりの脚が使える"),
    ("apt_track", "このコースの成績が良い"),
    ("apt_band", "この距離の成績が良い"),
    ("apt_going", "この馬場の成績が良い"),
    ("jockey_track", "騎手がこのコースで好成績"),
    ("jockey_win", "騎手の勝率が高い"),
    ("trainer_win", "厩舎の勝率が高い"),
    ("dist_change", "距離が前走と近い"),
    ("days_since", "レース間隔がちょうどいい"),
    ("n_runs", "キャリアが合っている"),
    ("frame_pct", "枠順が有利"),
    ("weight", "斤量が有利"),
]


def _reason_of(name: str) -> str | None:
    if name.endswith("_na"):
        return None
    for key, text in REASONS:
        if name.startswith(key):
            return text
    return None


def _odds_map() -> dict:
    """(race id, horse number) -> final win odds, archive + settled packs."""
    out = {}
    for f in glob.glob(str(F.ARCHIVE / "*.json")):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        rs = d.get("races") or {}
        items = rs.items() if isinstance(rs, dict) else ((r.get("id"), r) for r in rs)
        for rid, r in items:
            for x in (r or {}).get("finishers") or []:
                if x.get("winOdds") and x.get("horseNumber"):
                    out[(str(rid), int(x["horseNumber"]))] = float(x["winOdds"])
    for f in glob.glob(str(F.PACKS / "race" / "nar-*.json")):
        try:
            det = json.loads(Path(f).read_text(encoding="utf-8")).get("detail") or {}
        except Exception:
            continue
        if (det.get("result") or {}).get("status") != "確定":
            continue
        for h in det.get("horses") or []:
            if isinstance(h, dict) and h.get("winOdds") and h.get("horseNumber"):
                out.setdefault((Path(f).stem, int(h["horseNumber"])), float(h["winOdds"]))
    return out


class Design:
    """Feature matrix with missing flags, median fill and scaling fixed
    on the training rows."""

    def __init__(self, df: pd.DataFrame):
        self.cols, self.na, self.med = [], [], {}
        for c in BASE_FEATURES:
            v = df[c].astype(float)
            self.med[c] = float(v.median()) if v.notna().any() else 0.0
            self.cols.append(c)
            if v.isna().mean() > 0.02:
                self.na.append(c)
        self.names = self.cols + [c + "_na" for c in self.na]
        raw = self._raw(df)
        self.mu, self.sd = raw.mean(0), raw.std(0) + 1e-9

    def _raw(self, df):
        parts = [df[c].astype(float).fillna(self.med[c]).values for c in self.cols]
        parts += [df[c].isna().astype(float).values for c in self.na]
        return np.column_stack(parts)

    def matrix(self, df):
        return (self._raw(df) - self.mu) / self.sd


def fit(df: pd.DataFrame, X: np.ndarray) -> np.ndarray:
    lq = np.log(df["q"].values)
    w = df["win"].values
    r = df["race_id"].values
    st = np.r_[0, np.where(r[1:] != r[:-1])[0] + 1]
    sizes = np.diff(np.r_[st, len(r)])

    def f(th):
        s = th[0] * lq + X @ th[1:]
        m = np.maximum.reduceat(s, st)
        e = np.exp(s - np.repeat(m, sizes))
        z = np.add.reduceat(e, st)
        p = e / np.repeat(z, sizes)
        ll = s[w == 1].sum() - (np.log(z) + m).sum()
        g = w - p
        return (-ll + LAMBDA * (th[1:] ** 2).sum(),
                -np.r_[(g * lq).sum(), X.T @ g] + np.r_[0, 2 * LAMBDA * th[1:]])

    return minimize(f, np.r_[1.0, np.zeros(X.shape[1])], jac=True, method="L-BFGS-B").x


def _training(df: pd.DataFrame, odds: dict) -> pd.DataFrame:
    # ばんえい (帯広, archive code65) is a different sport: kept out of
    # the fit (2026-12-10: it was 11% of the rows and inflated the record).
    df = df[(df.circuit == "nar") & (df.date >= TRAIN_FROM)
            & ~df.race_id.str.contains("code65") & ~df.race_id.str.contains("帯広")].copy()
    df["odds"] = [odds.get((r, int(n))) for r, n in zip(df.race_id, df.num)]
    df = df[df.odds.notna() & (df.odds > 1.0)]
    g = df.groupby("race_id")
    df = df[(g.win.transform("sum") == 1) & (g.num.transform("size") >= MIN_FIELD)
            & (g.odds.transform("size") == g.field.transform("first"))].copy()
    df["q"] = 1.0 / df.odds
    df["q"] = df.q / df.groupby("race_id").q.transform("sum")
    return df.sort_values(["race_id", "num"], kind="stable")


def _morning_odds(rid: str) -> dict:
    p = F.PACKS / "race" / f"{rid}.json"
    try:
        det = json.loads(p.read_text(encoding="utf-8")).get("detail") or {}
    except Exception:
        return {}, {}
    od = {int(h["horseNumber"]): float(h["winOdds"]) for h in det.get("horses") or []
          if isinstance(h, dict) and h.get("horseNumber") and h.get("winOdds")
          and not h.get("scratched")}
    return od, det


def build(date: str) -> dict:
    st, hist = OS.history(date)
    train = _training(hist, _odds_map())
    design = Design(train)
    X = design.matrix(train)
    th = fit(train, X)
    adj_train = X @ th[1:]
    rel_train = adj_train - pd.Series(adj_train, index=train.index).groupby(train.race_id).transform("mean").values
    threshold = float(np.quantile(rel_train, TOP_QUANTILE))

    picks, checked = [], 0
    for r in OS.target_races(date):
        if len(r["runners"]) < MIN_FIELD:
            continue
        odds, det = _morning_odds(r["id"])
        nums = [x["num"] for x in r["runners"]]
        if not odds or any(n not in odds for n in nums):
            continue
        checked += 1
        t = pd.DataFrame(F.race_rows(st, r))
        Xt = design.matrix(t)
        contrib = Xt * th[1:]
        adj = contrib.sum(1)
        rel = adj - adj.mean()
        fav = min(nums, key=lambda n: (odds[n], n))
        i = [int(n) for n in t["num"]].index(fav)
        if rel[i] < threshold or odds[fav] < MIN_ODDS:
            continue
        own = contrib[i] - contrib.mean(0)
        reasons = []
        for j in np.argsort(-own):
            if own[j] <= 0:
                break
            text = _reason_of(design.names[j])
            if text and text not in reasons:
                reasons.append(text)
            if len(reasons) == 3:
                break
        horse = next((h for h in det.get("horses") or [] if int(h.get("horseNumber") or 0) == fav), {})
        picks.append({"raceId": r["id"], "track": r["track"], "raceNumber": det.get("raceNumber"),
                      "startTime": det.get("startTime"), "course": f"{r['surface']}{int(r['distance'] or 0)}m",
                      "horseNumber": fav, "name": horse.get("name") or t["name"].iloc[i],
                      "morningOdds": odds[fav], "score": round(float(rel[i]), 4), "reasons": reasons})
    picks.sort(key=lambda p: (p.get("startTime") or "", p["raceId"]))
    return {"date": date, "method": METHOD,
            "generatedAt": datetime.now(JST).isoformat(timespec="seconds"),
            "trainedRaces": int(train.race_id.nunique()), "marketCoef": round(float(th[0]), 4),
            "threshold": round(threshold, 4), "racesChecked": checked,
            "minOdds": MIN_ODDS,
            "record": {"basis": "NAR (no ばんえい) 2025-07..2026-11 walk-forward, final odds",
                       "horses": 1550, "winRate": 0.561, "winROI": 0.92,
                       "placeROI": 0.88},
            "picks": picks}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    out = build(a.date)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{a.date}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path}: {len(out['picks'])} picks of {out['racesChecked']} races "
          f"(trained on {out['trainedRaces']}, threshold {out['threshold']})")
    for p in out["picks"]:
        print(" ", p["startTime"], p["raceId"], p["horseNumber"], p["name"], p["morningOdds"], "/".join(p["reasons"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
