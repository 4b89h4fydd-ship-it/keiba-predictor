"""Keep a compact copy of a date's netkeiba results for research
(2026-12-02, user order "今すぐはじめよ": the market-gap studies — day-of
track bias, body-weight change, exotic-pool mispricing — need corner
positions, body weights, odds and every payout of past races, which the
backfill fetched but did not keep).

  python scripts/arvexq_results_archive.py --date 2026-10-01
reads  rewrite/data/nk_results/<date>.json  (netkeiba_direct_results.py)
writes rewrite/data/research/results/<date>.json

Since 2026-12-03 the copy also keeps the race title (spread from the
collector's raceMeta) and each finisher's carried weight (斤量, merged
from the collector's persons side channel, or kept directly when a
finisher already carries it) — both are inputs the next re-fit needs
and the result pages publish but earlier collectors dropped.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEP = ("finish", "horseNumber", "frameNumber", "name", "timeSeconds", "cornerPositions",
        "winOdds", "popularity", "bodyWeight", "bodyWeightChange", "marginText", "last3FSeconds",
        "carriedWeight")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    src = os.path.join(ROOT, "rewrite", "data", "nk_results", f"{a.date}.json")
    try:
        data = json.load(open(src, encoding="utf-8"))
    except (OSError, ValueError):
        print(json.dumps({"date": a.date, "archived": 0, "reason": "no results file"}))
        return 0
    out = {}
    for rid, race in (data.get("races") or {}).items():
        res = race.get("result") or {}
        fins = res.get("finishers") or []
        if not fins:
            continue
        out[rid] = {
            "track": race.get("track"), "raceNumber": race.get("raceNumber"),
            **(race.get("raceMeta") or {}),
            "finishers": [{**{k: f[k] for k in KEEP if f.get(k) is not None},
                           **((race.get("persons") or {}).get(str(f.get("horseNumber"))) or {})} for f in fins],
            "payouts": res.get("payouts") or [],
        }
    dst = os.path.join(ROOT, "rewrite", "data", "research", "results", f"{a.date}.json")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    json.dump({"date": a.date, "races": out}, open(dst, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({"date": a.date, "archived": len(out)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
