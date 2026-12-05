#!/usr/bin/env python3
"""kichiuma (吉馬) speed-index capture (research only — never feeds prediction).

User order (2026-12-05): start accumulating the Kichiuma speed index
for regional racing (地方競馬版, kichiuma-chiho.net) — an objective
ability index published free for every NAR track (banei excluded) that
we do not use yet. Saved daily so it can be tested later with the
usual split-half method (O/E and return rate in both halves). It
cannot be backfilled for days we miss, which is why the capture starts
now. Nothing here feeds the prediction engine, the app or the posts.

Source: the per-race "スピード指数の履歴" page (p=sp) of the free
Kichiuma regional web newspaper:
  https://kichiuma-chiho.net/php/search.php
      ?race_id=<YYYYMMDD><raceNo:02d><venueCode:02d>
      &date=<Y>/<M>/<D>&no=<raceNo>&id=<venueCode>&p=sp
Venue codes are the standard NAR codes (the same numbering as
keiba.go.jp's k_babaCode, which the odds-band capture already uses).
Banei （帯広, 03) is skipped: the site itself states the speed index
is not computed for banei (nor for JRA / overseas racing).

Per horse the page carries SP調整 / SP平均 / SP最大 (with the site's
marks) plus the index history of the last five runs (venue, distance,
going, index, first-half index, last-3F index). The index is computed
from past runs, so it does not move during the day; a morning and an
evening pass are enough, and races already present in the day's file
are skipped (re-runs never duplicate a race).

Output: rewrite/data/research/kichiuma_index/<date>.jsonl
  one JSON object per race.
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

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(REPO_ROOT, "rewrite", "data", "research", "kichiuma_index")
BASE = "https://kichiuma-chiho.net/php/search.php"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

# NAR venue name -> kichiuma `id` (standard NAR venue code).
VENUES = {
    "門別": "36", "盛岡": "10", "水沢": "11", "浦和": "18", "船橋": "19",
    "大井": "20", "川崎": "21", "金沢": "22", "笠松": "23", "名古屋": "24",
    "園田": "27", "姫路": "28", "高知": "31", "佐賀": "32",
}
HISTORY_RE = re.compile(r"([^\d\s]{1,5}?)(\d{3,4})\s*(良|稍|重|不)")
MARKS = ("◎", "○", "▲", "△", "…", "・", "")


def jst_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))


def iso_jst(d: dt.datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%S+09:00")


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def decode_html(raw: bytes) -> str:
    head = raw[:4096].decode("ascii", errors="ignore")
    m = re.search(r"charset=([A-Za-z0-9_-]+)", head, re.I)
    candidates = []
    if m:
        candidates.append(m.group(1))
    candidates += ["utf-8", "euc-jp", "shift_jis"]
    fallback = None
    for enc in candidates:
        try:
            text = raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        if "SP" in text and ("調整" in text or "スピード" in text or "競走馬" in text):
            return text
        if fallback is None:
            fallback = text
    return fallback if fallback is not None else raw.decode("utf-8", errors="replace")


def fetch(url: str) -> str | None:
    for attempt in (1, 2):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Referer": "https://kichiuma-chiho.net/"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return decode_html(resp.read())
        except Exception as error:  # noqa: BLE001 - best effort, logged
            print(f"KICHIUMA_FETCH_FAILED attempt={attempt} url={url} {error}",
                  file=sys.stderr)
            time.sleep(2)
    return None


def parse_history_cell(text: str) -> dict | None:
    text = clean(text)
    if not text:
        return None
    m = HISTORY_RE.search(text)
    if not m:
        return {"raw": text}
    entry = {
        "venue": m.group(1).strip(" -・"),
        "distance": int(m.group(2)),
        "going": m.group(3),
        "raw": text,
    }
    nums = [int(x) for x in re.findall(r"-?\d+", text[m.end():])]
    if len(nums) >= 1:
        entry["sp"] = nums[0]
    if len(nums) >= 2:
        entry["firstHalf"] = nums[1]
    if len(nums) >= 3:
        entry["last3f"] = nums[2]
    return entry


def parse_race_page(html: str) -> dict | None:
    """Return {postTime, surface, distance, horses:[...]} or None."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    table = None
    for candidate in soup.find_all("table"):
        header = clean(candidate.get_text(" "))
        if "SP調整" in header and "SP最大" in header:
            table = candidate
            break
    if table is None:
        return None
    horses = []
    for tr in table.find_all("tr"):
        cells = [clean(td.get_text(" ")) for td in tr.find_all(["td", "th"])]
        if len(cells) < 4 or not re.fullmatch(r"\d{1,2}", cells[0]):
            continue
        name = cells[1]
        if not name:
            continue
        values: list[tuple[str, int]] = []
        history: list[dict] = []
        pending_mark = ""
        for cell in cells[2:]:
            if not cell:
                continue
            if HISTORY_RE.search(cell):
                entry = parse_history_cell(cell)
                if entry:
                    history.append(entry)
                continue
            if len(values) >= 3:
                continue
            if re.fullmatch(r"-?\d+", cell):
                values.append((pending_mark, int(cell)))
                pending_mark = ""
                continue
            if cell in MARKS:
                pending_mark = cell
                continue
            m = re.search(r"(-?\d+)\s*$", cell)
            if m and len(cell) <= 5:
                mark = cell[:m.start()].strip() or pending_mark
                values.append((mark, int(m.group(1))))
                pending_mark = ""
        if len(values) < 3:
            continue
        # The page renders each past run as a full cell plus a
        # header-only fragment cell (venue/distance/going, no index).
        # Drop the fragment when it duplicates the run before it.
        deduped: list[dict] = []
        for entry in history:
            if ("sp" not in entry and deduped
                    and all(entry.get(k) == deduped[-1].get(k)
                            for k in ("venue", "distance", "going"))):
                continue
            deduped.append(entry)
        horses.append({
            "no": int(cells[0]),
            "name": name,
            "spAdjMark": values[0][0],
            "spAdj": values[0][1],
            "spAvgMark": values[1][0],
            "spAvg": values[1][1],
            "spMaxMark": values[2][0],
            "spMax": values[2][1],
            "history": deduped,
        })
    if not horses:
        return None
    text = clean(soup.get_text(" "))
    post = re.search(r"発走\s*(\d{1,2}:\d{2})", text)
    course = re.search(r"(芝|ダート)\s*(\d{3,4})\s*m", text)
    return {
        "postTime": post.group(1) if post else None,
        "surface": course.group(1) if course else None,
        "distance": int(course.group(2)) if course else None,
        "horses": horses,
    }


def race_url(date: str, venue_code: str, no: int) -> tuple[str, str]:
    y, m, d = date.split("-")
    race_id = f"{y}{m}{d}{no:02d}{venue_code}"
    query = urllib.parse.urlencode({
        "race_id": race_id,
        "date": f"{y}/{int(m)}/{int(d)}",
        "no": no,
        "id": venue_code,
        "p": "sp",
    })
    return f"{BASE}?{query}", race_id


def already_captured(out_file: str) -> set[tuple[str, int]]:
    done: set[tuple[str, int]] = set()
    try:
        with open(out_file, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("venueCode") and row.get("raceNumber"):
                    done.add((row["venueCode"], int(row["raceNumber"])))
    except FileNotFoundError:
        pass
    return done


def capture(date: str, out_dir: str) -> tuple[int, int]:
    os.makedirs(out_dir, exist_ok=True)
    out_file = os.path.join(out_dir, f"{date}.jsonl")
    done = already_captured(out_file)
    races = 0
    horses_total = 0
    with open(out_file, "a", encoding="utf-8") as out:
        for venue, code in sorted(VENUES.items(), key=lambda kv: kv[1]):
            for no in range(1, 13):
                if (code, no) in done:
                    continue
                url, race_id = race_url(date, code, no)
                html = fetch(url)
                if html is None:
                    break
                parsed = parse_race_page(html)
                if parsed is None:
                    break
                record = {
                    "version": "arvexq-research-kichiuma-index-v1",
                    "date": date,
                    "venue": venue,
                    "venueCode": code,
                    "raceNumber": no,
                    "raceId": race_id,
                    "postTime": parsed["postTime"],
                    "surface": parsed["surface"],
                    "distance": parsed["distance"],
                    "source": "kichiuma-chiho.net",
                    "sourceUrl": url,
                    "capturedAt": iso_jst(jst_now()),
                    "horses": parsed["horses"],
                }
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                out.flush()
                done.add((code, no))
                races += 1
                horses_total += len(parsed["horses"])
                print(f"KICHIUMA_CAPTURED venue={venue} race={no} "
                      f"horses={len(parsed['horses'])}")
                time.sleep(0.4)
    print(f"KICHIUMA_INDEX date={date} races={races} horses={horses_total}")
    return races, horses_total


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", default=None,
                        help="対象日 YYYY-MM-DD（既定: 当日 JST）")
    parser.add_argument("--out-dir", default=OUT_DIR)
    args = parser.parse_args(argv)
    date = args.date or jst_now().strftime("%Y-%m-%d")
    capture(date, args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
