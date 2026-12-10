"""高知: 前走で騎手がダメ出しした馬に「消し」を付ける.

Owner order 2026-12-11 ("はい"). Kochi's official site posts every
rider's post-race comment (https://www.keiba.or.jp/?postracecomment=
YYYYMMDDRR). Over 401 Kochi races (2026-07..12), horses that lost last
time (4th or worse) with a negative comment ("止まって", "前向きさが無",
"力不足" ...) and no excuse in it won 1 of 126 next starts against 5.5
expected from the win odds; excuses (出遅れ, 砂を被って, 距離 ...) ran
to the odds (29 vs 28.0).

For each Kochi race on the date, reads each runner's last start from
the race pack; when it was at Kochi, finished 4th or worse and the
rider's comment is negative, the runner is flagged. Only the flag is
published (api-static/kochi-flags/<date>.json), not the comment text.
"""
from __future__ import annotations

import argparse
import glob
import html as htmlmod
import json
import os
import re
import sys
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RACE_DIR = os.path.join(ROOT, "arvexq", "ui", "static", "api-static", "race")
OUT_DIR = os.path.join(ROOT, "arvexq", "ui", "static", "api-static", "kochi-flags")
URL = "https://www.keiba.or.jp/?postracecomment={d}{rn:02d}"
UA = "Mozilla/5.0 (compatible; ARVEXQ)"

EXCUSE = ("出遅", "躓", "つまず", "砂を被", "砂をかぶ", "外を回", "不利", "距離が", "長い",
          "短い", "もたれ", "掛か", "かか", "揉まれ", "挟まれ", "落鉄", "ゲート", "スタート",
          "包まれ", "馬場", "かぶ", "控え")
NEGATIVE = ("止まって", "前向きさが無", "ついて行けな", "ついていけな", "力が足りな", "力不足",
            "脚が無", "伸びな", "走る気", "やる気", "衰え", "厳しい", "見せ場")


def classify(comment: str) -> str:
    if any(w in comment for w in EXCUSE):
        return "excuse"
    if any(w in comment for w in NEGATIVE):
        return "negative"
    return "other"


_CACHE: dict = {}


def comments(date: str, race_no: int) -> dict[str, str]:
    """{horse name: comment} for one Kochi race ({} when not posted)."""
    key = (date, race_no)
    if key in _CACHE:
        return _CACHE[key]
    out: dict[str, str] = {}
    try:
        r = requests.get(URL.format(d=date.replace("-", ""), rn=race_no),
                         headers={"User-Agent": UA}, timeout=20)
        time.sleep(1.0)
        if r.status_code == 200:
            r.encoding = "utf-8"
            t = r.text
            i = t.find('id="the-content"')
            body = t[i:t.find("</div>", i)] if i > 0 else ""
            body = body.replace("<br>", "\n").replace("</p>", "\n")
            txt = htmlmod.unescape(re.sub(r"<[^>]+>", "", body))
            for m in re.finditer(r"(\d+)番\s*(\S+)\s+(\S+?騎手)\s*\n(.*?)(?=\n\s*\n|\n\d+番|\Z)", txt, re.S):
                out[m.group(2).strip()] = m.group(4).strip()
    except requests.RequestException as exc:
        print("KOCHI_FETCH_ERR", date, race_no, exc)
    _CACHE[key] = out
    return out


def build(date: str) -> dict:
    races = {}
    for path in sorted(glob.glob(os.path.join(RACE_DIR, f"nar-{date}-高知-*.json"))):
        rid = os.path.basename(path)[:-5]
        try:
            det = json.load(open(path, encoding="utf-8")).get("detail") or {}
        except (OSError, ValueError):
            continue
        flags = {}
        for h in det.get("horses") or []:
            if not isinstance(h, dict) or h.get("scratched") or not h.get("horseNumber"):
                continue
            past = [x for x in (h.get("recentRaces") or []) + (h.get("allPastRuns") or [])
                    if isinstance(x, dict) and str(x.get("date") or "") < date
                    and isinstance(x.get("finish"), int)]
            if not past:
                continue
            last = max(past, key=lambda x: (x["date"], x.get("raceNumber") or 0))
            if last.get("track") != "高知" or last["finish"] < 4 or not last.get("raceNumber"):
                continue
            c = comments(last["date"], int(last["raceNumber"])).get(str(h.get("name") or "").strip())
            if c and classify(c) == "negative":
                flags[str(h["horseNumber"])] = {"flag": "消し", "reason": "前走で騎手がダメ出し",
                                                "lastRace": f"{last['date']} {last['raceNumber']}R"}
        if flags:
            races[rid] = flags
    return {"date": date, "source": "高知けいば公式 レース後コメント", "races": races}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    if not glob.glob(os.path.join(RACE_DIR, f"nar-{a.date}-高知-*.json")):
        print("KOCHI_FLAGS no Kochi races on", a.date)
        return 0
    body = build(a.date)
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, f"{a.date}.json"), "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=1)
    print("KOCHI_FLAGS", a.date, "races", len(body["races"]),
          "horses", sum(len(v) for v in body["races"].values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
