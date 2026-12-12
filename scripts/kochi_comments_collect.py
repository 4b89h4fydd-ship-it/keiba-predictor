#!/usr/bin/env python3
"""高知けいば公式「レース後コメント」の収集（2026-12-12, owner: 「ファイナル専用のデータが必要 探して」）.

The Kochi organiser publishes, for every race and every runner, a short
post-race remark of the jockey (transcribed by a former jockey):
  https://www.keiba.or.jp/?postracecomment=YYYYMMDDRR
Each runner is two lines:
  「1番 コスモシーウルフ 塚本騎手」
  「<comment>」
This is the 前走の不利 (left at the start, boxed in, wide, keen, ...)
that the Final-race newspapers weigh most and that no other source we
have carries for 高知.

Storage:
  rewrite/data/research/kochi_comments/<date>.json  full text  -> PRIVATE
      (.gitignored here, saved through the nk-private action)
  rewrite/data/research/kochi_trouble/<date>.json   tags only  -> public

  python3 scripts/kochi_comments_collect.py --dates 2026-12-12
  python3 scripts/kochi_comments_collect.py --from 2025-01-01 --to 2026-12-12   # backfill

Polite: one request at a time, --delay seconds between requests
(default 1.5), a race that 404s / has no runners is recorded as missing
and retried on the next run, a day already complete is skipped.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from datetime import date, timedelta

import requests
from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT_DIR = os.path.join(ROOT, "rewrite", "data", "research", "kochi_comments")
TAG_DIR = os.path.join(ROOT, "rewrite", "data", "research", "kochi_trouble")
ARCHIVE = os.path.join(ROOT, "rewrite", "data", "research", "results")
URL = "https://www.keiba.or.jp/?postracecomment={d}{r:02d}"
UA = "Mozilla/5.0 (compatible; arvexq-research/1.0; +https://github.com/4b89h4fydd-ship-it/keiba-predictor)"

HEAD_RE = re.compile(r"^\s*(\d{1,2})\s*番\s*(.+?)\s+([^\s]+?)\s*騎手\s*$")

#: trouble tags: the remark says the run was spoiled by something other
#: than ability. Words are matched on NFKC text.
TAGS = {
    "start": ("出遅", "出負け", "スタート", "ゲート", "立ち遅", "煽", "あお", "出が悪", "出脚がつかな"),
    "blocked": ("包まれ", "詰ま", "狭く", "挟まれ", "ゴチャ", "窮屈", "前が壁", "外に出せ", "進路", "閉じ込め", "行き場", "スペース", "抜け出せ", "前が開か", "下げ"),
    "wide": ("外を回", "大外", "外々", "ロス", "膨れ", "ふくれ", "外に逃げ", "逸走"),
    "keen": ("引っ掛か", "掛か", "折り合", "行きたが", "力ん"),
    "temperament": ("イレ込", "入れ込", "テンション", "気性", "ソワソワ", "暴れ", "嫌が", "砂を被", "砂をかぶ", "砂を嫌"),
    "stumble": ("躓", "つまず", "落馬", "滑", "ノメ", "のめ", "接触", "ぶつけ", "当たられ", "寄られ"),
    "pace": ("ペース", "流れ", "展開", "競られ", "競り合", "絡まれ"),
    "distance": ("距離", "長い", "短い", "忙しい"),
    "going": ("馬場", "砂", "重い", "深い", "脚抜き"),
    "condition": ("疲れ", "汗", "状態", "馬体", "太め", "重め", "休み明け", "久々", "叩き", "体調", "息"),
}
#: tags that mean the result under-states the horse (used as 不利)
TROUBLE = ("start", "blocked", "wide", "stumble", "pace")


def nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", str(s or ""))


def tag(comment: str) -> list[str]:
    c = nfkc(comment)
    return [k for k, words in TAGS.items() if any(w in c for w in words)]


def parse(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    for s in soup(["script", "style", "nav", "header", "footer"]):
        s.decompose()
    body = soup.select_one("article") or soup.select_one(".entry-content") or soup.select_one("main") or soup
    # inline tags (the horse name is a link) must not split a line; only
    # <br> and block elements end one
    for br in body.find_all("br"):
        br.replace_with("\n")
    for el in body.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "tr", "dd", "dt"]):
        el.insert_after("\n")
    lines = [nfkc(t).strip() for t in body.get_text("").split("\n")]
    lines = [t for t in lines if t]
    out = {}
    i = 0
    while i < len(lines):
        m = HEAD_RE.match(lines[i])
        if m:
            num = int(m.group(1))
            comment = ""
            j = i + 1
            while j < len(lines) and not HEAD_RE.match(lines[j]):
                if lines[j] and not lines[j].startswith(("レース成績表", "記事を読む", "※")):
                    comment = (comment + " " + lines[j]).strip() if comment else lines[j]
                    break
                j += 1
            out[num] = {"name": m.group(2).strip(), "jockey": m.group(3).strip(), "comment": comment}
            i = j
        else:
            i += 1
    return out


def kochi_days(d0: str, d1: str) -> list[str]:
    """Race days at 高知 between d0 and d1 from the results archive;
    for dates the archive does not cover, every day (a race-less day
    simply 404s once and is remembered)."""
    days = []
    have = set(os.listdir(ARCHIVE)) if os.path.isdir(ARCHIVE) else set()
    d = date.fromisoformat(d0)
    end = date.fromisoformat(d1)
    while d <= end:
        f = f"{d.isoformat()}.json"
        if f in have:
            try:
                with open(os.path.join(ARCHIVE, f), encoding="utf-8") as fh:
                    races = json.load(fh).get("races") or {}
                if any("高知" in k for k in races):
                    days.append(d.isoformat())
            except (OSError, ValueError):
                days.append(d.isoformat())
        else:
            days.append(d.isoformat())
        d += timedelta(days=1)
    return days


def collect(day: str, sess: requests.Session, delay: float, max_race: int = 12) -> dict:
    os.makedirs(TEXT_DIR, exist_ok=True)
    os.makedirs(TAG_DIR, exist_ok=True)
    path = os.path.join(TEXT_DIR, f"{day}.json")
    try:
        with open(path, encoding="utf-8") as fh:
            body = json.load(fh)
    except (OSError, ValueError):
        body = {"date": day, "races": {}, "missing": []}
    if body.get("complete"):
        return body
    ymd = day.replace("-", "")
    missing = []
    empty_run = 0
    for r in range(1, max_race + 1):
        rid = f"nar-{day}-高知-{r:02d}"
        if rid in body["races"]:
            continue
        try:
            resp = sess.get(URL.format(d=ymd, r=r), timeout=30)
        except requests.RequestException as exc:
            print("KC_FAIL", rid, exc)
            missing.append(rid)
            time.sleep(delay)
            continue
        time.sleep(delay)
        rows = parse(resp.text) if resp.status_code == 200 else {}
        if not rows:
            missing.append(rid)
            empty_run += 1
            if r == 1 and empty_run == 1 and resp.status_code == 404:
                break            # no meeting this day
            continue
        empty_run = 0
        body["races"][rid] = {str(n): v for n, v in sorted(rows.items())}
        print("KC_RACE", rid, len(rows))
    body["missing"] = missing
    # complete when the night's races are all in and the day is over
    body["complete"] = bool(body["races"]) and not missing and day < date.today().isoformat()
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False, indent=0)
    tags = {"date": day, "source": "高知けいば公式 レース後コメント（本文は非公開側に保存）", "races": {}}
    for rid, rows in body["races"].items():
        tags["races"][rid] = {n: {"name": v["name"], "jockey": v["jockey"], "tags": tag(v["comment"]),
                                  "trouble": any(t in TROUBLE for t in tag(v["comment"]))}
                              for n, v in rows.items()}
    with open(os.path.join(TAG_DIR, f"{day}.json"), "w", encoding="utf-8") as fh:
        json.dump(tags, fh, ensure_ascii=False, indent=0)
    return body


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", default="")
    ap.add_argument("--from", dest="d0", default="")
    ap.add_argument("--to", dest="d1", default="")
    ap.add_argument("--delay", type=float, default=1.5)
    ap.add_argument("--budget-minutes", type=float, default=50)
    a = ap.parse_args()
    if a.dates:
        days = [d.strip() for d in a.dates.split(",") if d.strip()]
    elif a.d0:
        days = kochi_days(a.d0, a.d1 or date.today().isoformat())
    else:
        t = date.today()
        days = [(t - timedelta(days=1)).isoformat(), t.isoformat()]
    sess = requests.Session()
    sess.headers.update({"User-Agent": UA, "Accept-Language": "ja"})
    t0 = time.time()
    n_races = 0
    for d in days:
        if time.time() - t0 > a.budget_minutes * 60:
            print("KC_BUDGET stop before", d)
            break
        b = collect(d, sess, a.delay)
        n_races += len(b.get("races") or {})
        print("KC_DAY", d, "races", len(b.get("races") or {}), "missing", len(b.get("missing") or []))
    print("KC_DONE days", len(days), "races", n_races)
    return 0


if __name__ == "__main__":
    sys.exit(main())
