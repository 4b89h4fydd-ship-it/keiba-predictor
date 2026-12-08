#!/usr/bin/env python3
"""Probe: does netkeiba publish stable comments (厩舎コメント) or
short newspaper comments for NAR races, and on which page?

Owner order 2026-12-08 ("地方の厩舎コメント集め"). The collector's
comment phase is JRA-only because the NAR equivalent was never
located. This probe tries the candidate pages for a handful of the
day's NAR races, signed in with the premium account, and records
what each answers (status, final URL, whether a comment table is
present and how many horses it covers, a 20-character sample).
It changes nothing in production; the result decides whether a
NAR comment phase is worth building.

Output: rewrite/data/research/nar_comment_probe/<date>.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

JST = timezone(timedelta(hours=9))
CANDIDATES = {
    "sp_pid_comment": "https://nar.sp.netkeiba.com/?pid=comment&race_id={nk}",
    "pc_comment": "https://nar.netkeiba.com/race/comment.html?race_id={nk}",
    "sp_comment": "https://nar.sp.netkeiba.com/race/comment.html?race_id={nk}",
    "pc_newspaper": "https://nar.netkeiba.com/race/newspaper.html?race_id={nk}",
    "pc_shutuba": "https://nar.netkeiba.com/race/shutuba.html?race_id={nk}",
}


def nar_targets(date: str, limit: int) -> list[tuple[str, str]]:
    out = []
    for name in (f"{date}-nar.json", f"{date}.json"):
        p = ROOT / "rewrite" / "data" / "nk_materials" / name
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        for rid, r in (d.get("races") or {}).items():
            if rid.startswith("nar-") and r.get("netkeibaRaceId"):
                out.append((rid, str(r["netkeibaRaceId"])))
        if out:
            break
    # spread over venues: take races from different tracks first
    seen, picked = set(), []
    for rid, nk in out:
        track = rid.split("-")[4] if len(rid.split("-")) > 4 else rid
        if track not in seen:
            seen.add(track)
            picked.append((rid, nk))
    for item in out:
        if len(picked) >= limit:
            break
        if item not in picked:
            picked.append(item)
    return picked[:limit]


# Past races (2026-12-08 owner idea "古いやつに②を入れたらええやん"):
# can the pre-race pages (newspaper marks, speed index, pace forecast)
# still be read for races that already ran?  If yes, the netkeiba
# materials can be backfilled for the 3.5万-race archive.
PAST_RACES = {
    # label: (host, netkeiba race id)
    "nar_3weeks_funabashi": ("nar.netkeiba.com", "202643111701"),
    "nar_6months_mizusawa": ("nar.netkeiba.com", "202636060101"),
    "nar_1year_mizusawa": ("nar.netkeiba.com", "202536120901"),
    "jra_3weeks_kyoto": ("race.netkeiba.com", "202608050501"),
    "jra_1year_kyoto": ("race.netkeiba.com", "202508050501"),
}
PAST_PAGES = ("newspaper", "speed", "pace_forecast", "tenkai", "shutuba")


def probe_past(session) -> dict:
    out = {}
    for label, (host, rid) in PAST_RACES.items():
        row = {}
        for page in PAST_PAGES:
            url = f"https://{host}/race/{page}.html?race_id={rid}"
            try:
                resp = session.get(url, timeout=30)
                resp.encoding = resp.apparent_encoding or resp.encoding
                info = {"status": resp.status_code, "finalUrl": resp.url[:120]}
                if resp.status_code == 200:
                    info.update(inspect(resp.text))
                    info["marks"] = sum(resp.text.count(m) for m in ("◎", "○", "▲", "△"))
                    info["digits3"] = len(re.findall(r">\s*\d{2,3}\s*<", resp.text))
            except Exception as exc:
                info = {"error": repr(exc)[:120]}
            row[page] = info
            time.sleep(1.5)
        out[label] = {"raceId": rid, "pages": row}
        print("past", label, {k: (v.get("status"), v.get("loginWall"), v.get("marks"), v.get("digits3"), v.get("title", "")[:30]) for k, v in row.items()})
    return out


def inspect(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    info = {"length": len(html)}
    tbl = soup.find("table", class_="Stable_Comment")
    info["stableCommentTable"] = tbl is not None
    if tbl is not None:
        rows = [tr.get_text(" ", strip=True) for tr in tbl.find_all("tr")]
        info["stableCommentRows"] = len(rows)
        texts = [t for t in rows if len(t) > 15]
        info["sample"] = texts[0][:20] if texts else ""
    for cls in ("Comment", "comment", "Danwa", "Shutuba_Comment", "Horse_Comment"):
        hits = soup.select(f'[class*="{cls}"]')
        if hits:
            info.setdefault("classHits", {})[cls] = len(hits)
    info["mentionsKyushaComment"] = "厩舎コメント" in html or "厩舎の話" in html
    info["loginWall"] = bool(re.search(r"pid=login|ログインしてください|会員登録", html))
    title = soup.find("title")
    info["title"] = title.get_text(strip=True)[:60] if title else ""
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.now(JST).strftime("%Y-%m-%d"))
    ap.add_argument("--limit", type=int, default=6)
    ap.add_argument("--past", action="store_true", help="probe pre-race pages of past races instead")
    args = ap.parse_args()
    import netkeiba_direct_collect as nk
    try:
        session = nk.login()
        signed_in = True
    except Exception as exc:  # the probe still records the anonymous view
        import requests
        print("probe: login failed:", repr(exc))
        session, signed_in = requests.Session(), False
    past = probe_past(session) if args.past else None
    targets = [] if args.past else nar_targets(args.date, args.limit)
    results = []
    for rid, nk in targets:
        row = {"raceId": rid, "netkeibaRaceId": nk, "pages": {}}
        for key, tpl in CANDIDATES.items():
            url = tpl.format(nk=nk)
            try:
                resp = session.get(url, timeout=30)
                resp.encoding = resp.apparent_encoding or resp.encoding
                page = {"status": resp.status_code, "finalUrl": resp.url[:120]}
                if resp.status_code == 200:
                    page.update(inspect(resp.text))
            except Exception as exc:
                page = {"error": repr(exc)[:120]}
            row["pages"][key] = page
            time.sleep(1.5)
        results.append(row)
        print("probe", rid, {k: (v.get("status"), v.get("stableCommentTable"), v.get("stableCommentRows"))
                             for k, v in row["pages"].items()})
    # an anonymous past probe is kept apart, so the signed-in one
    # still runs in the evening login window
    name = (f"{args.date}-past.json" if signed_in else f"{args.date}-past-anon.json") if args.past else f"{args.date}.json"
    out = ROOT / "rewrite" / "data" / "research" / "nar_comment_probe" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"date": args.date, "signedIn": signed_in,
                               "probedAt": datetime.now(JST).isoformat(timespec="seconds"),
                               "races": results, "past": past}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
