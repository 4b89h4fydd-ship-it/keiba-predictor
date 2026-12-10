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
    near = mark_steam(a.date, a.live_dir, out, post, now)
    if near:
        # the odds job saves every loop (about 3 minutes) while a race
        # is this close, so the 売れてる tag reaches the app in time
        open("/tmp/arvexq-odds-near-post", "w").write(str(near))
    print(json.dumps({"date": a.date, "snapshots": n, "nearPost": near}))
    return 0


# 直前に売れている馬 (owner, 2026-12-10: "はい" to showing it in the app
# and scoring it nightly).  A horse under STEAM_MAX_ODDS whose win odds
# fell by STEAM_DROP or more against its odds 12-25 minutes before the
# off.  On 12/04-12/10 (112 NAR races, odds 15-20 min vs 2-5 min before)
# such horses returned 104% at the win (128 bets) against 48% for the
# under-10x horses whose odds rose; on trial, scored by the scorecard.
STEAM_MAX_ODDS = 10.0
STEAM_DROP = 0.18
STEAM_EARLY = (12.0, 25.0)
STEAM_SHOW_WITHIN = 12.0


def mark_steam(date, live_dir, history_path, post, now):
    """Write {"steam": {...}} into each live-odds file whose race is
    within STEAM_SHOW_WITHIN minutes of the off; returns how many races
    are within 15 minutes (0 when none)."""
    early = {}
    try:
        for line in open(history_path, encoding="utf-8"):
            try:
                snap = json.loads(line)
            except ValueError:
                continue
            m = snap.get("minsToOff")
            if m is None or not (STEAM_EARLY[0] <= m <= STEAM_EARLY[1]):
                continue
            prev = early.get(snap["race"])
            # the snapshot closest to 15 minutes out
            if prev is None or abs(m - 15) < abs(prev["minsToOff"] - 15):
                early[snap["race"]] = snap
    except OSError:
        pass
    near = 0
    for path in glob.glob(os.path.join(live_dir, f"*-{date}-*.json")):
        rid = os.path.basename(path)[:-5]
        p = post.get(rid)
        if not p:
            continue
        off = dt.datetime.fromisoformat(f"{date}T{p[:5]}:00+09:00")
        mins = (off - now).total_seconds() / 60
        if 0 < mins <= 15:
            near += 1
        try:
            body = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        steam = None
        e = early.get(rid)
        if e and -2 <= mins <= STEAM_SHOW_WITHIN:
            horses = {}
            for o in body.get("odds") or []:
                no, now_odds = str(o.get("horse_no")), o.get("win_odds")
                was = (e.get("win") or {}).get(no)
                if not now_odds or not was or o.get("scratched"):
                    continue
                if now_odds < STEAM_MAX_ODDS and now_odds <= was * (1 - STEAM_DROP):
                    horses[no] = {"from": was, "to": now_odds}
            steam = {"fromMinsToOff": e["minsToOff"], "horses": horses}
        if body.get("steam") != steam:
            if steam is None:
                body.pop("steam", None)
            else:
                body["steam"] = steam
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(body, fh, ensure_ascii=False)
    return near


if __name__ == "__main__":
    sys.exit(main())
