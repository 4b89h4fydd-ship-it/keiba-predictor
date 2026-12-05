"""Append a timestamped win-odds snapshot of every race within 70 minutes
of the off (2026-12-02, user order "そうするかー": the late-money study —
do horses that shorten sharply in the last minutes beat even their final
odds? — needs the odds path, not just the final odds).

  python scripts/arvexq_odds_history.py --date D --live-dir <dir>
reads  <dir>/<race-id>.json (arvexq_live_odds_static.mjs output)
appends rewrite/data/research/odds_history/<D>.jsonl
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = os.path.join(ROOT, "arvexq", "ui", "static", "api-static")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--live-dir", required=True)
    a = ap.parse_args()
    jst = dt.timezone(dt.timedelta(hours=9))
    now = dt.datetime.now(jst)
    try:
        day = json.load(open(os.path.join(API, "day", f"{a.date}.json"), encoding="utf-8"))
        post = {r["id"]: r.get("scheduledStartTime") or r.get("startTime") for r in day.get("races") or []}
    except (OSError, ValueError):
        post = {}
    out = os.path.join(ROOT, "rewrite", "data", "research", "odds_history", f"{a.date}.jsonl")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    n = 0
    with open(out, "a", encoding="utf-8") as fh:
        for path in glob.glob(os.path.join(a.live_dir, f"*-{a.date}-*.json")):
            rid = os.path.basename(path)[:-5]
            p = post.get(rid)
            if not p:
                continue
            off = dt.datetime.fromisoformat(f"{a.date}T{p[:5]}:00+09:00")
            mins = (off - now).total_seconds() / 60
            if mins > 70 or mins < -5:
                continue
            try:
                body = json.load(open(path, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            odds = {str(o["horse_no"]): o.get("win_odds") for o in body.get("odds") or [] if o.get("win_odds")}
            if not odds:
                continue
            # Place (複勝) odds ride along in the same live-odds body as
            # [min, max] per horse (added 2026-12-05 for the win/place
            # divergence study); null when no runner carried them.
            place = {str(o["horse_no"]): [o["place_odds_min"], o["place_odds_max"]]
                     for o in body.get("odds") or []
                     if o.get("place_odds_min") and o.get("place_odds_max")}
            fh.write(json.dumps({"race": rid, "t": now.isoformat(timespec="seconds"), "minsToOff": round(mins, 1), "win": odds,
                                 "place": place or None},
                                ensure_ascii=False, separators=(",", ":")) + "\n")
            n += 1
    print(json.dumps({"date": a.date, "snapshots": n}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
