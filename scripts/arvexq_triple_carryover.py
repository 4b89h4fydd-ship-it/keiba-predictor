#!/usr/bin/env python3
"""トリプル馬単 carryover per 南関東 venue (owner, 2026-12-10: "つぎ" after
the carryover idea — a carried-over pool can lift the bet's expected
value above what the takeout leaves).

Reads the 南関東 official top page (nankankeiba.com), which lists the
SPAT4 LOTO トリプル馬単 of 大井 / 川崎 / 船橋 / 浦和 with the carryover
of each ("キャリーオーバー 1228万51円" or "なし"), and writes

  arvexq/ui/static/api-static/triple-carryover/<date>.json
  {"date", "checkedAt", "source", "venues": {"川崎": 12280051, "船橋": 0, ...}}

A venue whose amount cannot be read is left out (never guessed).
Exits 0 on any fetch or parse problem, writing nothing, so it can
ride along in other jobs.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html as htmlmod
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "arvexq", "ui", "static", "api-static", "triple-carryover")
URL = "https://www.nankankeiba.com/"
# nankankeiba.com blocks requests from outside Japan (GitHub runners), so
# fall back to other public pages that mention the トリプル馬単 carryover.
FALLBACK_URLS = (
    "https://www.spat4.jp/keiba/pc",
    "https://nar.netkeiba.com/top/",
    "https://www.oddspark.com/keiba/",
    "https://www.keiba.go.jp/",
)
VENUES = ("大井", "川崎", "船橋", "浦和")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def yen(text: str) -> int | None:
    """'1228万51円' / '12,280,051円' / '1億2,345万6,789円' -> int."""
    t = text.replace(",", "").replace("，", "").strip()
    m = re.fullmatch(r"(?:(\d+)億)?(?:(\d+)万)?(\d*)円", t)
    if not m or not any(m.groups()):
        return None
    oku, man, rest = (int(g) if g else 0 for g in m.groups())
    return oku * 100_000_000 + man * 10_000 + rest


def parse(page: str) -> dict[str, int]:
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page, flags=re.S | re.I)
    text = htmlmod.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text)
    out: dict[str, int] = {}
    for v in VENUES:
        for m in re.finditer(v + r"\s*(?:競馬)?\s*トリプル馬単", text):
            tail = text[m.end():m.end() + 160]
            # stop at the next venue's block
            nxt = min([tail.find(o) for o in VENUES if o != v and tail.find(o) > 0] or [len(tail)])
            tail = tail[:nxt]
            c = re.search(r"キャリーオーバー\s*[:：]?\s*((?:\d[\d,]*億)?(?:\d[\d,]*万)?\d[\d,]*円|[\d,]+円|なし)", tail)
            if not c:
                continue
            if c.group(1) == "なし":
                out[v] = 0
            else:
                y = yen(c.group(1))
                if y is not None:
                    out[v] = y
            break
        if v not in out and re.search(v + r"\s*(?:競馬)?\s*トリプル馬単[^。]{0,80}?キャリーオーバー(?:は)?(?:なし|ありません)", text):
            out[v] = 0
    return out


def parse_generic(page: str, venue: str | None) -> dict[str, int]:
    """Page says 'トリプル馬単 ... キャリーオーバー N円' without a venue name."""
    if not venue:
        return {}
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page, flags=re.S | re.I)
    text = re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", text)))
    for m in re.finditer(r"トリプル馬単", text):
        win = text[max(0, m.start() - 120):m.end() + 160]
        c = re.search(r"キャリーオーバー\s*[:：]?\s*(?:発生中?)?\s*[:：]?\s*((?:\d[\d,]*億)?(?:\d[\d,]*万)?\d[\d,]*円)", win)
        if c and yen(c.group(1)):
            return {venue: yen(c.group(1))}
    return {}


def today_venue(date: str) -> str | None:
    try:
        p = os.path.join(os.path.dirname(OUT_DIR), "triple-umantan", f"{date}.json")
        return json.load(open(p, encoding="utf-8")).get("venue")
    except Exception:  # noqa: BLE001
        return None


def fetch(url: str) -> tuple[int, str]:
    import requests
    r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "ja"}, timeout=20)
    r.encoding = r.apparent_encoding or "utf-8"
    return r.status_code, r.text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat())
    ap.add_argument("--html", help="parse this saved page instead of fetching")
    a = ap.parse_args()
    try:
        if a.html:
            page = open(a.html, encoding="utf-8", errors="replace").read()
        else:
            page = ""
    except Exception as exc:  # noqa: BLE001 - never break the host job
        print(json.dumps({"carryover": None, "reason": f"fetch failed: {exc}"}, ensure_ascii=False))
        return 0
    venue = today_venue(a.date)
    source = URL
    if a.html:
        venues = parse(page) or parse_generic(page, venue)
    else:
        venues = {}
        for u in (URL,) + FALLBACK_URLS:
            try:
                st, pg = fetch(u)
            except Exception as exc:  # noqa: BLE001
                print(f"[try] {u} error {exc}", file=sys.stderr)
                continue
            got = parse(pg) or parse_generic(pg, venue)
            print(f"[try] {u} status={st} bytes={len(pg)} triple={'トリプル馬単' in pg} carry={'キャリーオーバー' in pg} found={got}", file=sys.stderr)
            if got:
                venues, page, source = got, pg, u
                break
            page = pg
    if not venues:
        # show what the page has around the words (public page text)
        flat = re.sub(r"\s+", " ", page)
        for w in ("キャリーオーバー", "トリプル馬単"):
            for m in list(re.finditer(w, flat))[:4]:
                print(f"[snippet {w}] " + flat[max(0, m.start() - 200):m.end() + 300], file=sys.stderr)
                print(f"[page] bytes={len(page)} has_triple={'トリプル馬単' in page} has_carry={'キャリーオーバー' in page}", file=sys.stderr)
        print(json.dumps({"carryover": None, "reason": "no トリプル馬単 carryover found on the page"}, ensure_ascii=False))
        return 0
    os.makedirs(OUT_DIR, exist_ok=True)
    body = {"date": a.date,
            "checkedAt": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="minutes"),
            "source": source, "venues": venues}
    path = os.path.join(OUT_DIR, f"{a.date}.json")
    try:
        old = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    if not old or old.get("venues") != venues:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(body, fh, ensure_ascii=False)
    print(json.dumps({"carryover": venues}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
