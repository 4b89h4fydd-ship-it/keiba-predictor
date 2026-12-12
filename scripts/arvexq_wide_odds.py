"""ワイド odds into the live-odds files (owner 2026-12-12: "買い目は単勝、
複勝、ワイドで買いの基準は今と同じで").

For every race of the date within 45 minutes of the off, fetches the
official wide odds and adds them to api-static/live-odds/<race>.json:
  "wide": [{"a": 1, "b": 2, "lo": 2.1, "hi": 2.3}, ...], "wideUpdatedAt"
地方: keiba.go.jp OddsWide page.  中央: netkeiba's odds API (type 5).
Runs right after arvexq_live_odds_static.mjs in the odds loop (that
script rewrites the files, so the wide block is added back each loop).
Never invents prices: a race whose wide odds cannot be read is left
without the block.

  python scripts/arvexq_wide_odds.py --date D --live-dir DIR
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import re
import sys
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from rewrite.selection.market import parse_nar_wide  # noqa: E402

JST = dt.timezone(dt.timedelta(hours=9))
NAR_CODES = {"門別": 36, "盛岡": 10, "水沢": 11, "浦和": 18, "船橋": 19, "大井": 20, "川崎": 21,
             "金沢": 22, "笠松": 23, "名古屋": 24, "園田": 27, "姫路": 28, "高知": 31, "佐賀": 32}
UA = {"User-Agent": "Mozilla/5.0", "Accept-Language": "ja-JP"}
WINDOW_MIN = 45


def nar_wide(date: str, track: str, rn: int) -> list:
    r = requests.get("https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/OddsWide",
                     params={"k_babaCode": NAR_CODES[track], "k_raceDate": date.replace("-", "/"),
                             "k_raceNo": rn}, headers={**UA, "Referer": "https://www.keiba.go.jp/"}, timeout=10)
    r.encoding = "utf-8"
    return [{"a": q["combo"][0], "b": q["combo"][1], "lo": q["oddsLow"], "hi": q["oddsHigh"]}
            for q in parse_nar_wide(r.text) if len(q["combo"]) == 2]


def jra_wide(nk_race_id: str) -> list:
    r = requests.get("https://race.netkeiba.com/api/api_get_jra_odds.html",
                     params={"pid": "api_get_jra_odds", "race_id": nk_race_id, "type": "5",
                             "sort": "odds", "compress": "0", "output": "json", "action": "init"},
                     headers={**UA, "Referer": "https://race.netkeiba.com/"}, timeout=10)
    body = r.json()
    vals = ((body.get("data") or {}).get("odds") or {}).get("5") or {}
    out = []
    for key, v in vals.items():
        nums = re.findall(r"\d{2}", str(key)) if len(str(key)) == 4 else re.findall(r"\d+", str(key))
        if len(nums) != 2 or not isinstance(v, list) or len(v) < 2:
            continue
        try:
            lo, hi = float(v[0]), float(v[1])
        except (TypeError, ValueError):
            continue
        if lo > 0 and hi >= lo:
            out.append({"a": int(nums[0]), "b": int(nums[1]), "lo": lo, "hi": hi})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--live-dir", required=True)
    a = ap.parse_args()
    day_path = os.path.join(ROOT, "arvexq", "ui", "static", "api-static", "day", f"{a.date}.json")
    try:
        day = json.load(open(day_path, encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    now = dt.datetime.now(JST)
    done = 0
    for row in day.get("races") or []:
        rid = str(row.get("id") or "")
        post = row.get("scheduledStartTime") or row.get("startTime")
        try:
            hh, mm = str(post)[:5].split(":")
            off = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
        except (ValueError, TypeError):
            continue
        mins = (off - now).total_seconds() / 60
        if not (-3 <= mins <= WINDOW_MIN):
            continue
        live = os.path.join(a.live_dir, f"{rid}.json")
        if not os.path.exists(live):
            continue
        try:
            parts = rid.split("-")
            if rid.startswith("nar-") and parts[4] in NAR_CODES:
                wide = nar_wide(a.date, parts[4], int(parts[5]))
            elif rid.startswith("jra-"):
                pack = json.load(open(os.path.join(ROOT, "arvexq", "ui", "static", "api-static", "race",
                                                   f"{rid}.json"), encoding="utf-8")).get("detail") or {}
                nk = str(pack.get("netkeibaRaceId") or (pack.get("source") or {}).get("netkeibaRaceId") or "")
                if not re.fullmatch(r"\d{12}", nk):
                    continue
                wide = jra_wide(nk)
            else:
                continue
        except Exception as exc:  # noqa: BLE001 - one race never stops the loop
            print("WIDE_ERR", rid, repr(exc)[:120])
            continue
        if not wide:
            continue
        body = json.load(open(live, encoding="utf-8"))
        body["wide"] = wide
        body["wideUpdatedAt"] = now.isoformat(timespec="seconds")
        with open(live, "w", encoding="utf-8") as f:
            json.dump(body, f, ensure_ascii=False)
        done += 1
        time.sleep(0.5)
    print("WIDE_ODDS", a.date, "races", done)
    return 0


if __name__ == "__main__":
    sys.exit(main())
