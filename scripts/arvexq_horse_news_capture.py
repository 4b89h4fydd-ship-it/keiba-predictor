#!/usr/bin/env python3
"""horse_news capture (research only — never feeds prediction).

User order (2026-12-04, item 5): for JRA races, save each horse's
latest-information text from netkeiba at T-30 and T-10 minutes before
the off, so it can be tested weeks later with the same "add it to the
odds" method. The text source is netkeiba's per-horse comment page
(race.sp.netkeiba.com/?pid=comment, the Stable_Comment table) — the
same verified fetcher pattern the production collector uses for its
stable-comments material, but snapshotted at the two pre-race windows
instead of once at day-ahead time (the text can change on race day).

Output: rewrite/data/research/horse_news/<date>.jsonl
  one row per horse per band, plus {"kind": "no-comments"} coverage
  rows when the page carries no comment table for that race/band.

Race discovery: static-API day pack (post times) joined with the
day-ahead race-entries box (netkeiba race ids; track and race number
are recoverable from the id itself).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

API_BASE = "https://4b89h4fydd-ship-it.github.io/keiba-predictor/api-static"
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(REPO_ROOT, "rewrite", "data", "research", "horse_news")
NK_FORWARD = os.path.join(REPO_ROOT, "rewrite", "data", "nk_forward")

JRA_TRACK_BY_CODE = {
    "01": "札幌", "02": "函館", "03": "福島", "04": "新潟", "05": "東京",
    "06": "中山", "07": "中京", "08": "京都", "09": "阪神", "10": "小倉",
}
# band -> (target minutes, window low, window high) in minutes to the off
BANDS = ((30, 24.0, 36.0), (10, 4.0, 16.0))
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")


def jst_now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))


def fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
    return raw.decode("euc-jp", errors="replace")


def parse_stable_comments(html: str):
    """Port of the production parser (netkeiba_direct_collect.py)."""
    from bs4 import BeautifulSoup

    def clean(text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip()

    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", class_="Stable_Comment")
    if table is None:
        return None
    out: dict = {}
    current = None
    for tr in table.find_all("tr"):
        cells = tr.find_all(["td", "th"])
        if len(cells) >= 2:
            no_text = clean(cells[0].get_text(" ", strip=True))
            current = no_text if re.fullmatch(r"\d{1,2}", no_text) else None
        elif len(cells) == 1 and current is not None:
            text = clean(cells[0].get_text(" ", strip=True))
            if text:
                out[current] = text
            current = None
    return out


def discover_races(date: str):
    """Return [{arvexqId, netkeibaRaceId, track, raceNumber, postTime, horses}]."""
    day = fetch_json(f"{API_BASE}/day/{date}.json")
    pack = {}
    for race in day.get("races") or []:
        if race.get("circuit") == "中央" or str(race.get("id", "")).startswith("jra-"):
            pack[(race.get("track"), race.get("raceNumber"))] = race
    entries_path = os.path.join(NK_FORWARD, date, "jra", "race-entries.json")
    if not os.path.exists(entries_path):
        print(f"::warning::race-entries not found for {date}; cannot map netkeiba ids")
        return []
    with open(entries_path, encoding="utf-8") as fh:
        entries = (json.load(fh).get("races") or {})
    out = []
    for nk_id, box in entries.items():
        if len(nk_id) != 12 or not nk_id.isdigit():
            continue
        track = JRA_TRACK_BY_CODE.get(nk_id[4:6])
        race_number = int(nk_id[10:12])
        race = pack.get((track, race_number))
        if not race:
            continue
        out.append({
            "arvexqId": race.get("id"), "netkeibaRaceId": nk_id,
            "track": track, "raceNumber": race_number,
            "postTime": race.get("startTime"),
            "horses": (box or {}).get("horses") or {},
        })
    return sorted(out, key=lambda r: (r["postTime"] or "99:99", r["raceNumber"]))


def load_saved(path: str):
    saved = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("race") and row.get("band"):
                    saved.add((row["race"], row["band"]))
    return saved


def capture_once(date: str, races, saved, out_path) -> int:
    now = jst_now()
    written = 0
    for race in races:
        if not race["postTime"]:
            continue
        hh, mm = map(int, race["postTime"].split(":"))
        off = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        mins = (off - now).total_seconds() / 60.0
        for band, _target, low, high in BANDS:
            key = (race["arvexqId"], band)
            if key in saved or not (low <= mins <= high):
                continue
            url = ("https://race.sp.netkeiba.com/?pid=comment"
                   f"&race_id={race['netkeibaRaceId']}")
            try:
                comments = parse_stable_comments(fetch_text(url))
            except Exception as exc:  # keep the loop alive; window may retry
                print(f"::warning::comment fetch failed {race['arvexqId']} "
                      f"band{band}: {exc}")
                continue
            rows = []
            if comments:
                for no, text in comments.items():
                    name = (race["horses"].get(no) or {}).get("name")
                    rows.append({
                        "kind": "horse_news", "date": date,
                        "race": race["arvexqId"],
                        "netkeibaRaceId": race["netkeibaRaceId"],
                        "track": race["track"], "raceNumber": race["raceNumber"],
                        "band": band, "targetMins": band,
                        "minsToOff": round(mins, 1),
                        "capturedAt": now.isoformat(),
                        "horseNo": int(no), "name": name, "text": text,
                    })
            else:
                rows.append({
                    "kind": "no-comments", "date": date,
                    "race": race["arvexqId"],
                    "netkeibaRaceId": race["netkeibaRaceId"],
                    "track": race["track"], "raceNumber": race["raceNumber"],
                    "band": band, "targetMins": band,
                    "minsToOff": round(mins, 1), "capturedAt": now.isoformat(),
                })
            with open(out_path, "a", encoding="utf-8") as fh:
                for row in rows:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            saved.add(key)
            written += len(rows)
            time.sleep(1.0)
    return written


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--until", default="17:40", help="HH:MM JST stop time")
    ap.add_argument("--poll", type=int, default=240)
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    date = args.date or jst_now().date().isoformat()
    os.makedirs(OUT_DIR, exist_ok=True)
    out_path = os.path.join(OUT_DIR, f"{date}.jsonl")
    races = discover_races(date)
    print(f"horse_news {date}: {len(races)} JRA races mapped")
    saved = load_saved(out_path)
    uh, um = map(int, args.until.split(":"))
    while True:
        written = capture_once(date, races, saved, out_path)
        if written:
            print(f"wrote {written} rows; saved bands: {len(saved)}")
        if args.once or jst_now().time() >= dt.time(uh, um):
            break
        time.sleep(args.poll)
    return 0


if __name__ == "__main__":
    sys.exit(main())
