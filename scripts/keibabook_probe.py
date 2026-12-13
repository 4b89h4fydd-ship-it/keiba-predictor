"""Keibabook (p.keibabook.co.jp) login probe.

Owner order 2026-12-10 ("やって" after joining keibabook web): check that
the saved cookie (secret KEIBABOOK_COOKIES, Cookie-Editor "Header
String") opens the member-only training (調教) tables for 地方 and 中央.

Saves the fetched pages under rewrite/data/kb_forward/probe/ (private
repo only; the path is .gitignored here) and prints only counts, never
the page content, so the public run log carries none of keibabook's data.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

BASE = "https://p.keibabook.co.jp"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "rewrite", "data", "kb_forward", "probe")
JST = timezone(timedelta(hours=9))


def session() -> requests.Session:
    raw = os.environ.get("KEIBABOOK_COOKIES", "").strip()
    if raw.lower().startswith("cookie:"):
        raw = raw[7:].strip()
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ja"})
    kept = dropped = 0
    for part in raw.split(";"):
        if "=" not in part:
            continue
        k, v = part.strip().split("=", 1)
        try:
            (k + v).encode("latin-1")
        except UnicodeEncodeError:
            dropped += 1
            continue
        s.cookies.set(k.strip(), v.strip(), domain=".keibabook.co.jp")
        kept += 1
    names = sorted(c.name for c in s.cookies)
    print(f"cookies kept={kept} dropped={dropped} names={names}")
    s.cookie_names = names  # read by --require-login in main()
    return s


def get(s, path: str) -> str:
    r = s.get(BASE + path, timeout=30)
    r.encoding = "utf-8"
    time.sleep(1.5)
    return r.text


def summary(name: str, html: str):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name + ".html"), "w", encoding="utf-8") as f:
        f.write(html)
    body = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.S)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))
    ntimes = len(re.findall(r"\b\d{2}\.\d\b", text))
    cls = sorted(set(re.findall(r'class="([a-z_]*(?:cyokyo|oikiri|time|kaisetu)[a-z_]*)', html)))[:12]
    print(f"[{name}] bytes={len(html)} logout={'ログアウト' in text} "
          f"login_link={'>ログイン<' in html} tables={html.count('<table')} "
          f"rows={html.count('<tr')} times={ntimes} classes={cls}")
    return text, html


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chihou-date", default=datetime.now(JST).strftime("%Y%m%d"))
    ap.add_argument("--cyuou-date", default="20261206")
    ap.add_argument("--paths", default="", help="comma-separated site paths to save as-is")
    ap.add_argument("--require-login", action="store_true",
                    help="exit 1 when the saved cookie carries no live "
                         "keibabook session (scheduled health check)")
    a = ap.parse_args()
    s = session()
    if a.paths:
        for p in [x.strip() for x in a.paths.split(",") if x.strip()]:
            summary(re.sub(r"[^a-z0-9]+", "_", p.strip("/")), get(s, p))
        return 0
    top = get(s, "/")
    top_text, top_html = summary("top", top)
    if a.require_login:
        # Detection for the silent session death of 2026-12-12/13: the
        # keibabook_session cookie vanished from the saved export and
        # every collect quietly degraded to anonymous pages for half
        # a day.  Fail loudly instead: a failed scheduled run is the
        # signal the evening cookie check looks for.
        if "keibabook_session" not in getattr(s, "cookie_names", []):
            print("FAIL: KEIBABOOK_COOKIES carries no keibabook_session "
                  "cookie (the export was saved while logged out)")
            return 1
        if "ログアウト" not in top_text or ">ログイン<" in top_html:
            print("FAIL: keibabook session is not logged in (expired?)")
            return 1
        print("PASS: keibabook session is logged in")
    day = get(s, f"/chihou/nittei/{a.chihou_date}")
    races = re.findall(r'href="(/chihou/syutuba/\d+)"', day)
    print("chihou races", len(races))
    if races:
        card = get(s, races[0])
        cy = re.findall(r'href="(/chihou/cyokyo/[\d/]+)"', card)
        if cy:
            summary("chihou_cyokyo", get(s, cy[0]))
    day = get(s, f"/cyuou/nittei/{a.cyuou_date}")
    cy = re.findall(r'href="(/cyuou/cyokyo/[\d/]+)"', day)
    print("cyuou cyokyo links", len(cy))
    if cy:
        summary("cyuou_cyokyo", get(s, cy[-1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
