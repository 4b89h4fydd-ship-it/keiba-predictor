"""Collect keibabook (p.keibabook.co.jp) training tables (調教) per race.

Owner order 2026-12-10: add keibabook's training data (中央 and 地方) to
the materials. Needs the member cookie (secret KEIBABOOK_COOKIES,
Cookie-Editor "Header String"). Keibabook's terms forbid bulk program
capture, so this goes slowly (one page every few seconds) and only
fetches the day list and one training page per race.

Output (private repo only; .gitignored here):
  rewrite/data/kb_forward/<YYYY-MM-DD>/training.json
  {"date", "races": {rid: {"kbId", "horses": {num: {...}}}}}
rid follows the app's ids: nar-YYYY-MM-DD-<場>-RR / jra-YYYY-MM-DD-<場>-RR.
"""
from __future__ import annotations

import argparse
import html as htmlmod
import json
import os
import re
import sys
import time

import requests

BASE = "https://p.keibabook.co.jp"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "rewrite", "data", "kb_forward")
JRA_TRACKS = ("札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都", "阪神", "小倉")
TIME_COLS = ("mile", "f7", "f6", "f5", "f4", "f3", "f1")
DELAY = float(os.environ.get("KB_DELAY", "3.0"))


def session() -> requests.Session:
    raw = os.environ.get("KEIBABOOK_COOKIES", "").strip()
    if raw.lower().startswith("cookie:"):
        raw = raw[7:].strip()
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ja"})
    for part in raw.split(";"):
        if "=" not in part:
            continue
        k, v = part.strip().split("=", 1)
        try:
            (k + v).encode("latin-1")
        except UnicodeEncodeError:
            continue
        s.cookies.set(k.strip(), v.strip(), domain=".keibabook.co.jp")
    return s


def get(s, path: str) -> str:
    for attempt in range(3):
        try:
            r = s.get(BASE + path, timeout=30)
            r.encoding = "utf-8"
            time.sleep(DELAY)
            if r.status_code == 200:
                return r.text
            print("KB_HTTP", r.status_code, path)
        except requests.RequestException as exc:
            print("KB_ERR", path, exc)
        time.sleep(10 * (attempt + 1))
    return ""


def _txt(fragment: str) -> str:
    return htmlmod.unescape(re.sub(r"<[^>]+>", "", fragment or "")).strip()


def _cell(row: str, cls: str) -> str:
    m = re.search(r'<td class="%s"[^>]*>(.*?)</td>' % cls, row, re.S)
    return _txt(m.group(1)) if m else ""


def _num(x: str):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def parse_training(page: str) -> tuple[str | None, dict]:
    """(rid, {horse number: entry}) from one training page."""
    title = re.search(r"<title>(.*?)</title>", page, re.S)
    rid = None
    if title:
        m = re.search(r"(\d{4})年(\d+)月(\d+)日\s*(\D+?)(\d+)R", title.group(1))
        if m:
            y, mo, d, trk, rn = m.groups()
            trk = trk.strip()
            circ = "jra" if trk in JRA_TRACKS else "nar"
            rid = f"{circ}-{y}-{int(mo):02d}-{int(d):02d}-{trk}-{int(rn):02d}"
    horses = {}
    blocks = re.split(r'<table class="default cyokyo"', page)[1:]
    for b in blocks:
        num = re.search(r'<td class="umaban">\s*(\d+)\s*</td>', b)
        if not num:
            continue
        uma = re.search(r'umacd="(\d+)"[^>]*>([^<]*)<', b)
        top = b.split('<table class="cyokyodata"')[0]
        tanpyo = re.search(r'<td class="tanpyo">(.*?)</td>', top, re.S)
        arrow = re.search(r'<td class="yajirusi">(.*?)</td>', top, re.S)
        rows = []
        for kind, row in re.findall(r'<tr class="(time|oikiri|awase)">(.*?)</tr>', b, re.S):
            if kind == "awase":
                rows.append({"kind": "awase", "text": _txt(row)})
                continue
            tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            vals = [_txt(x) for x in tds]
            # mark, norite, tukihi, corse, baba, 1哩, 7F, 6F, 5F, 半哩, 3F, 1F, 回り位置, 脚色, 短評
            if len(vals) < 15:
                continue
            rows.append({"kind": kind, "mark": vals[0], "rider": vals[1],
                         "date": vals[2], "course": vals[3], "baba": vals[4],
                         **{c: _num(v) for c, v in zip(TIME_COLS, vals[5:12])},
                         "position": vals[12], "effort": vals[13], "note": vals[14]})
        seme = re.search(r"攻め解説.*?<td[^>]*>(.*?)</td>", b, re.S)
        horses[int(num.group(1))] = {
            "kbUma": uma.group(1) if uma else None,
            "name": _txt(uma.group(2)) if uma else None,
            "summary": _txt(tanpyo.group(1)) if tanpyo else "",
            "arrow": _txt(arrow.group(1)) if arrow else "",
            "semeKaisetsu": _txt(seme.group(1)) if seme else "",
            "rows": rows,
        }
    return rid, horses


def collect_day(s, date: str, circuits: list[str]) -> dict:
    ymd = date.replace("-", "")
    out = {"date": date, "races": {}}
    for circ in circuits:
        key = "chihou" if circ == "nar" else "cyuou"
        day = get(s, f"/{key}/nittei/{ymd}")
        ids = sorted(set(re.findall(rf'href="/{key}/syutuba/(\d+)"', day)))
        print("KB_DAY", date, circ, "races", len(ids))
        for kid in ids:
            path = f"/chihou/cyokyo/1/0/{kid}" if circ == "nar" else f"/cyuou/cyokyo/0/0/{kid}"
            page = get(s, path)
            rid, horses = parse_training(page)
            if not rid or not rid.startswith(circ) or not rid[4:14] == date:
                continue
            if "帯広" in rid or "ばんえい" in rid:
                continue
            out["races"][rid] = {"kbId": kid, "horses": horses}
            rows = sum(len(h["rows"]) for h in horses.values())
            print("KB_RACE", rid, "horses", len(horses), "rows", rows)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", required=True, help="comma-separated YYYY-MM-DD")
    ap.add_argument("--circuits", default="nar,jra")
    ap.add_argument("--skip-existing", action="store_true")
    a = ap.parse_args()
    s = session()
    circuits = [c for c in a.circuits.split(",") if c]
    for date in [d.strip() for d in a.dates.split(",") if d.strip()]:
        path = os.path.join(OUT, date, "training.json")
        if a.skip_existing and os.path.exists(path):
            print("KB_SKIP", date)
            continue
        body = collect_day(s, date, circuits)
        if not body["races"]:
            print("KB_EMPTY", date)
            continue
        with_rows = sum(1 for r in body["races"].values()
                        for h in r["horses"].values() if h["rows"])
        total = sum(len(r["horses"]) for r in body["races"].values())
        print("KB_SAVED", date, "races", len(body["races"]), "horses", total, "with_training", with_rows)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(body, f, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
