#!/usr/bin/env python3
"""Own-data scores for one date (地方の合体版, owner 2026-12-09: "はい").

The original's NAR marks blend two things:
  * the netkeiba model (arvexq_netkeiba_original.py), and
  * this own-data model: LightGBM (lambdarank) on features rebuilt
    from the official results only (arvexq_owndata_features.py).

Walk-forward check on 451 NAR races (11/19-12/08): log loss 1.75 ->
1.66, horse in top 3 74% -> 76%, honmei win rate about the same.
JRA got worse with the blend, so JRA stays netkeiba-only.

This script trains on every settled race before the date (both
circuits, as in the evaluation) and scores the date's NAR runners
from the race packs collected for it.  No odds or popularity are used.

    python scripts/arvexq_owndata_scores.py --date 2026-12-09
writes rewrite/data/owndata_scores/<date>.json:
    {"date", "method", "trainedRaces", "races": {rid: {"<num>": score}}}
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arvexq_owndata_features as F  # noqa: E402

ROOT = HERE.parent
OUT_DIR = ROOT / "rewrite" / "data" / "owndata_scores"
NK_FORWARD = ROOT / "rewrite" / "data" / "nk_forward"
METHOD = "owndata-lgbm-rank-v1"
JST = timezone(timedelta(hours=9))
TRAIN_FROM = "2025-03-01"  # the first two months only warm the state up
PARAMS = dict(objective="lambdarank", learning_rate=0.05, num_leaves=31,
              min_data_in_leaf=100, feature_fraction=0.8, bagging_fraction=0.8,
              bagging_freq=1, lambdarank_truncation_level=3, verbose=-1, seed=7)
ROUNDS = 400


def feature_names() -> list[str]:
    return (F.FEATURES + [k + "_rk" for k in F.RELATIVE]
            + [k + "_gap" for k in F.RELATIVE] + ["race_fronts", "race_field", "is_jra"])


def history(before: str):
    """Training rows for every settled race before `before`, and the
    state after them (what is known on the morning of `before`)."""
    races = [r for r in F.load_races() if r["date"] < before]
    st = F.State()
    rows = []
    i = 0
    while i < len(races):
        d = races[i]["date"]
        day = []
        while i < len(races) and races[i]["date"] == d:
            day.append(races[i]); i += 1
        for r in day:
            rows.extend(F.race_rows(st, r))
        st.update(day)
    return st, pd.DataFrame(rows)


def _nk_scratched(date: str) -> set:
    out = set()
    p = NK_FORWARD / date / "nar" / "race-entries.json"
    try:
        e = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return out
    for nk_id, r in (e.get("races", e) or {}).items():
        for n, h in ((r or {}).get("horses") or {}).items():
            if isinstance(h, dict) and h.get("scratched"):
                out.add((str(nk_id), int(n)))
    return out


def target_races(date: str) -> list[dict]:
    """The date's NAR races as feature-ready dicts (no finish yet)."""
    scratched = _nk_scratched(date)
    files = sorted(glob.glob(str(NK_FORWARD / date / "race-details" / "nar-*.json")))
    if not files:  # fall back to the published packs
        files = sorted(glob.glob(str(F.PACKS / "race" / f"nar-{date}-*.json")))
    out = []
    for f in files:
        rid = Path(f).stem
        if "帯広" in rid:
            continue
        try:
            det = json.loads(Path(f).read_text(encoding="utf-8")).get("detail") or {}
        except Exception:
            continue
        if det.get("surface") == "障害":
            continue
        nk_id = str(det.get("netkeibaRaceId") or "")
        runners = []
        for h in det.get("horses") or []:
            if not isinstance(h, dict) or not h.get("horseNumber") or h.get("scratched"):
                continue
            n = int(h["horseNumber"])
            if (nk_id, n) in scratched:
                continue
            runners.append({"num": n, "name": str(h.get("name") or ""), "finish": 99,
                            "time": None, "corners": [], "last3f": None,
                            "jockey": str(h.get("jockey") or ""),
                            "trainer": str(h.get("trainer") or ""),
                            "weight": F._num(h.get("carriedWeight")),
                            "frame": int(h.get("frameNumber") or 0), "pop": None})
        if len(runners) < 2:
            continue
        out.append({"id": rid, "date": date, "circuit": "nar",
                    "track": str(det.get("track") or ""), "surface": str(det.get("surface") or ""),
                    "distance": F._num(det.get("distance")),
                    "going": F.GOING_GROUP.get(str(det.get("condition") or "")),
                    "title": str(det.get("title") or ""), "runners": runners, "pay": {}})
    return out


def build(date: str) -> dict:
    import lightgbm as lgb
    feats = feature_names()
    st, df = history(date)
    df = df[(df.field >= 5) & (df.date >= TRAIN_FROM)].copy()
    df["is_jra"] = (df.circuit == "jra").astype(int)
    df = df.sort_values(["date", "race_id"], kind="stable")
    grp = df.groupby("race_id", sort=False).size().values
    label = df["win"].values * 3 + df["top3"].values
    model = lgb.train(PARAMS, lgb.Dataset(df[feats].astype(float), label, group=grp),
                      num_boost_round=ROUNDS)
    races = {}
    for r in target_races(date):
        rows = F.race_rows(st, r)
        t = pd.DataFrame(rows)
        t["is_jra"] = 0
        s = model.predict(t[feats].astype(float))
        races[r["id"]] = {str(int(n)): round(float(v), 5) for n, v in zip(t["num"], s)}
    return {"date": date, "method": METHOD,
            "generatedAt": datetime.now(JST).isoformat(timespec="seconds"),
            "trainedRaces": int(len(grp)), "races": races}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    out = build(a.date)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{a.date}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path}: {len(out['races'])} NAR races, trained on {out['trainedRaces']} races")
    return 0


if __name__ == "__main__":
    sys.exit(main())
