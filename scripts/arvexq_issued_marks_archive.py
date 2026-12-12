"""Keep every issued mark forever (2026-12-13).

Owner order: test the production engine on past races.  It could not be
done before 2026-11-24 because nothing kept the issued marks or the
engine's per-horse probabilities: race packs are overwritten, git history
starts 2026-11-24 and Actions artifacts expire.  This writes one small
file per day so the issued marks can always be scored later.

  rewrite/data/research/issued_marks/<date>.json
    races: {raceId: {marks: {number: symbol}, pWin, pTop3, odds (final),
                     finish, fixedAt}}

  python scripts/arvexq_issued_marks_archive.py [--date YYYY-MM-DD ...]
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RACE = os.path.join(ROOT, "arvexq", "ui", "static", "api-static", "race")
OUT = os.path.join(ROOT, "rewrite", "data", "research", "issued_marks")


def race_row(detail: dict) -> dict | None:
    marks = {str(m["horseNumber"]): m["mark"] for m in detail.get("predictionMarks") or []
             if isinstance(m, dict) and m.get("horseNumber") and m.get("mark")}
    if not marks:
        return None
    diag = (detail.get("unifiedForecast") or {}).get("diagnosis") or []
    res = detail.get("result") or {}
    return {
        "marks": marks,
        "pWin": {str(x["horseNumber"]): x.get("winProbability") for x in diag if x.get("horseNumber")},
        "pTop3": {str(x["horseNumber"]): x.get("top3Probability") for x in diag if x.get("horseNumber")},
        "odds": {str(h["horseNumber"]): h.get("winOdds") for h in detail.get("horses") or []
                 if isinstance(h, dict) and h.get("horseNumber") and not h.get("scratched")},
        "finish": {str(f["horseNumber"]): f.get("finish") for f in res.get("finishers") or []
                   if isinstance(f, dict) and f.get("horseNumber")},
        "resultStatus": res.get("status"),
        "fixedAt": (detail.get("preRaceBet") or {}).get("fixedAt"),
        "modelVersion": detail.get("predictionModelVersion"),
    }


def archive(date: str) -> int:
    path = os.path.join(OUT, f"{date}.json")
    old = {}
    if os.path.exists(path):
        old = json.load(open(path, encoding="utf-8")).get("races") or {}
    races = dict(old)
    for f in sorted(glob.glob(os.path.join(RACE, f"*-{date}-*.json"))):
        try:
            detail = json.load(open(f, encoding="utf-8")).get("detail") or {}
        except (OSError, ValueError):
            continue
        row = race_row(detail)
        if not row:
            continue
        rid = os.path.basename(f)[:-5]
        prev = old.get(rid)
        # The marks are the morning's; never let a later rewrite replace them.
        if prev and prev.get("marks"):
            row["marks"] = prev["marks"]
            row["fixedAt"] = prev.get("fixedAt") or row["fixedAt"]
        races[rid] = row
    if not races:
        return 0
    os.makedirs(OUT, exist_ok=True)
    json.dump({"date": date, "races": races}, open(path, "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    return len(races)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", action="append", default=[])
    args = ap.parse_args()
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    dates = args.date or [(today - dt.timedelta(days=1)).isoformat(), today.isoformat()]
    for d in dates:
        print("ISSUED_MARKS", d, archive(d))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
