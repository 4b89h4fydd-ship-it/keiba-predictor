#!/usr/bin/env python3
"""JRA official going measurements (含水率 / クッション値) capture.

Research only — never feeds prediction. User order (2026-12-06):
start accumulating the JRA-published continuous going measurements
(moisture content and cushion value) — the one official data source
that is finer than the 4-step going categories （良/稍重/重/不良） and
still free. Saved so it can be tested later with the usual split-half
method (O/E and return rate in both halves). JRA races only; no NAR
equivalent exists.

Source: JRA official "馬場情報" archive of per-meeting PDFs
  index (current year): https://www.jra.go.jp/keiba/baba/archive/
  index (past years):   https://www.jra.go.jp/keiba/baba/archive/<year>.html
  PDFs:                 .../archive/<year>pdf/<venue><meeting>.pdf
Publication history (JRA): moisture from 2018-07-27, cushion value
from 2020-09-11. PDFs are updated on the Thursday after a meeting's
racing ends, so a daily sync that re-reads the current year's PDFs
picks every row up with at most a few weeks' lag; the values
themselves carry their measurement date, and each row is classified
by publication timing:

  kind="raceday": measured early on the race-day morning, published
      that day around 09:30 JST (the 第N日 rows).
  kind="pre":     the advance measurement (normally Friday, published
      Friday afternoon). Rows on non-race days also land here; for a
      race day, the latest earlier row at the same venue is the
      "previous published value" usable by the morning prediction.

Two PDF layouts exist and both are parsed:
  - old (2018-2024): weekend blocks with weekday columns.
  - new (2025-): one row per measurement day with explicit dates,
    course (A/B/...), measurement times and values.

Output: rewrite/data/research/jra_going/<year>.jsonl
  one JSON object per measurement row, keyed (date, venue). Re-runs
  merge: freshly parsed rows overwrite the same key, nothing is
  deleted, so a failed download never shrinks the archive.

Usage:
  python scripts/arvexq_research_jra_going.py              # daily sync
  python scripts/arvexq_research_jra_going.py --year 2024  # one year
  python scripts/arvexq_research_jra_going.py --backfill   # 2018..now
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(REPO_ROOT, "rewrite", "data", "research", "jra_going")
ARCHIVE = "https://www.jra.go.jp/keiba/baba/archive/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
FIRST_YEAR = 2018  # moisture publication started 2018-07-27

VENUES = {
    "sapporo": "札幌", "hakodate": "函館", "fukushima": "福島",
    "niigata": "新潟", "tokyo": "東京", "nakayama": "中山",
    "chukyo": "中京", "kyoto": "京都", "hanshin": "阪神", "kokura": "小倉",
}
WEEKDAYS = ["月曜日", "火曜日", "水曜日", "木曜日", "金曜日", "土曜日", "日曜日"]


def jst_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))


def fetch(url: str, binary: bool = False, tries: int = 4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            return data if binary else data.decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001 - retry any fetch failure
            last = exc
            time.sleep(2.0 * (i + 1))
    raise RuntimeError(f"fetch failed: {url}: {last}")


def enumerate_pdfs(year: int) -> list[dict]:
    """List the meeting PDFs linked from the year's archive index page."""
    urls = [f"{ARCHIVE}{year}.html"]
    if year == jst_now().year:
        urls.append(ARCHIVE)
    found = {}
    for url in urls:
        try:
            html = fetch(url)
        except RuntimeError:
            continue
        for href in re.findall(r'href="([^"]+\.pdf)"', html):
            m = re.search(r"/(\d{4})pdf/([a-z]+)(\d{2})\.pdf$", href)
            if not m or int(m.group(1)) != year:
                continue
            venue_code, meeting = m.group(2), int(m.group(3))
            if venue_code not in VENUES:
                continue
            if href.startswith("/"):
                href = "https://www.jra.go.jp" + href
            found[(venue_code, meeting)] = {
                "venue_code": venue_code, "meeting": meeting, "url": href,
                "source": f"{year}pdf/{venue_code}{meeting:02d}.pdf",
            }
        if found:
            break
    if not found:
        raise RuntimeError(f"no meeting PDFs found for {year}")
    return [found[k] for k in sorted(found)]


# ---------------------------------------------------------------- parsing

def norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


def lines_of(page, tol: float = 4.0):
    """Group extract_words() into visual lines [(top, [(x0, x1, text)])]."""
    rows = []
    for w in page.extract_words():
        t = norm(w["text"])
        if not t:
            continue
        for row in rows:
            if abs(row[0] - w["top"]) <= tol:
                row[1].append((w["x0"], w["x1"], t))
                break
        else:
            rows.append([w["top"], [(w["x0"], w["x1"], t)]])
    out = []
    for top, items in rows:
        items.sort()
        out.append((top, items))
    out.sort(key=lambda r: r[0])
    return out


def line_text(items) -> str:
    return " ".join(t for _, _, t in items)


NUM_RE = re.compile(r"^\d+(?:\.\d+)?$")
TIME_RE = re.compile(r"^\d{1,2}:\d{2}$")


def _row(meta, date, day_no, course, cushion_time, cushion, moisture_time,
         turf_goal, turf_4c, dirt_goal, dirt_4c):
    return {
        "date": date.isoformat(),
        "venue": meta["venue"],
        "venue_code": meta["venue_code"],
        "meeting": meta["meeting"],
        "day": day_no,
        "kind": "raceday" if day_no else "pre",
        "course": course,
        "cushion_time": cushion_time,
        "cushion": cushion,
        "moisture_time": moisture_time,
        "turf_goal": turf_goal,
        "turf_4c": turf_4c,
        "dirt_goal": dirt_goal,
        "dirt_4c": dirt_4c,
        "source": meta["source"],
    }


def parse_new(page_lines, meta):
    """New layout (2025-): fixed columns by x0."""
    rows = []
    cur_year = meta["year"]
    prev_month = None
    for _top, items in page_lines:
        wd = None
        for _x0, _x1, t in items:
            if t in WEEKDAYS:
                wd = t
                break
        if wd is None:
            continue
        label = "".join(t for x, _x1, t in items if x < 125)
        m = re.search(r"第\s*(\d+)\s*日", label)
        day_no = int(m.group(1)) if m else None
        month = day = None
        course = None
        cushion_time = cushion = moisture_time = None
        vals = {}
        for x, _x1, t in items:
            if x < 205:
                mm = re.match(r"^(\d{1,2})月(?:(\d{1,2})日)?$", t)
                if mm:
                    month = int(mm.group(1))
                    if mm.group(2):
                        day = int(mm.group(2))
                    continue
                mm = re.match(r"^(\d{1,2})日$", t)
                if mm:
                    day = int(mm.group(1))
                continue
            if 205 <= x < 285:
                continue  # the weekday token itself
            if 285 <= x < 375:
                if re.match(r"^[A-D]$", t):
                    course = t
                continue
            if 375 <= x < 445 and TIME_RE.match(t):
                cushion_time = t
                continue
            if 445 <= x < 520 and NUM_RE.match(t):
                cushion = float(t)
                continue
            if 520 <= x < 590 and TIME_RE.match(t):
                moisture_time = t
                continue
            if 590 <= x < 680 and NUM_RE.match(t):
                vals["turf_goal"] = float(t)
                continue
            if 680 <= x < 750 and NUM_RE.match(t):
                vals["turf_4c"] = float(t)
                continue
            if 750 <= x < 830 and NUM_RE.match(t):
                vals["dirt_goal"] = float(t)
                continue
            if 830 <= x < 940 and NUM_RE.match(t):
                vals["dirt_4c"] = float(t)
                continue
        if month is None or day is None:
            continue
        if prev_month is not None and month < prev_month:
            cur_year += 1
        prev_month = month
        date = dt.date(cur_year, month, day)
        if WEEKDAYS[date.weekday()] != wd:
            meta["warnings"].append(f"weekday mismatch {date} vs {wd}")
        rows.append(_row(meta, date, day_no, course, cushion_time, cushion,
                         moisture_time, vals.get("turf_goal"),
                         vals.get("turf_4c"), vals.get("dirt_goal"),
                         vals.get("dirt_4c")))
    return rows


DATE_RANGE_RE = re.compile(
    r"(\d{4})年(\d{1,2})月(\d{1,2})日?\s*(?:[（(][月火水木金土日][）)])?\s*"
    r"(?:から|～|〜|~)\s*(?:(\d{1,2})月)?(\d{1,2})日")
DATE_ONLY_RE = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日")


def parse_old(page_lines, meta):
    """Old layout (2018-2024): weekend blocks with weekday columns.

    Race days are the rightmost K weekday columns of a block, where K
    is the number of day labels in the block heading (第N日・第M日...).
    The leading column (normally Friday) is the advance measurement.
    A non-race weekday can appear among the rightmost columns when a
    venue sits out one day of a rotating 3-day weekend (e.g. Tokyo
    2024-10-12); such rows stay kind="pre" only when they lead the
    block — a trailing non-race column cannot occur because the day
    labels count actual race days in order.
    """
    rows = []
    blocks = []
    for i, (_top, items) in enumerate(page_lines):
        text = line_text(items)
        if "第" in text and "日" in text and (
                "含水率" in text or "（" in text or "(" in text):
            days = [int(x) for x in re.findall(r"第\s*(\d+)\s*日", text)]
            if days:
                blocks.append((i, days))
    for bi, (start_i, day_numbers) in enumerate(blocks):
        end_i = blocks[bi + 1][0] if bi + 1 < len(blocks) else len(page_lines)
        block = page_lines[start_i:end_i]
        start_date = None
        for _top, items in block[:3]:
            text = line_text(items)
            m = DATE_RANGE_RE.search(text) or DATE_ONLY_RE.search(text)
            if m:
                start_date = dt.date(int(m.group(1)), int(m.group(2)),
                                     int(m.group(3)))
                break
        if start_date is None:
            meta["warnings"].append(f"no date range for days={day_numbers}")
            continue
        # weekday column anchors: right edges (values are right-aligned)
        anchors = {}
        for _top, items in block:
            for _x0, x1, t in items:
                if t in WEEKDAYS:
                    anchors.setdefault(t, []).append(x1)
        anchors = {k: sum(v) / len(v) for k, v in anchors.items()}
        if not anchors:
            meta["warnings"].append("no weekday columns")
            continue
        ordered_wd = sorted(anchors, key=lambda k: anchors[k])

        def assign(items):
            out = {}
            for _x0, x1, t in items:
                if NUM_RE.match(t):
                    wd = min(ordered_wd, key=lambda k: abs(anchors[k] - x1))
                    out[wd] = float(t)
            return out

        cushion_by_wd, turf_goal, turf_4c, dirt_goal, dirt_4c = {}, {}, {}, {}, {}
        pending = None
        for _top, items in block:
            text = line_text(items)
            if "クッション値" in text:
                cushion_by_wd = assign(items)
                pending = None
            elif "芝コース含水率" in text:
                turf_goal = assign(items)
                pending = "turf"
            elif "ダートコース含水率" in text:
                dirt_goal = assign(items)
                pending = "dirt"
            elif "4コーナー" in text:
                if pending == "turf":
                    turf_4c = assign(items)
                elif pending == "dirt":
                    dirt_4c = assign(items)
                pending = None
        n_pre = len(ordered_wd) - len(day_numbers)
        for j, wd in enumerate(ordered_wd):
            date = start_date + dt.timedelta(days=j)
            if WEEKDAYS[date.weekday()] != wd:
                meta["warnings"].append(
                    f"weekday mismatch col {wd} -> {date} is "
                    f"{WEEKDAYS[date.weekday()]}")
            day_no = day_numbers[j - n_pre] if j >= n_pre else None
            rows.append(_row(meta, date, day_no, None, None,
                             cushion_by_wd.get(wd), None,
                             turf_goal.get(wd), turf_4c.get(wd),
                             dirt_goal.get(wd), dirt_4c.get(wd)))
    return rows


def parse_pdf_bytes(data: bytes, venue_code: str, meeting: int, year: int,
                    source: str):
    import io

    import pdfplumber

    meta = {"venue": VENUES[venue_code], "venue_code": venue_code,
            "meeting": meeting, "year": year, "source": source,
            "warnings": []}
    rows = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            page_lines = lines_of(page)
            joined = "\n".join(line_text(it) for _t, it in page_lines)
            if "開催日次" in joined:
                rows.extend(parse_new(page_lines, meta))
            else:
                rows.extend(parse_old(page_lines, meta))
    return rows, meta["warnings"]


# ---------------------------------------------------------------- storage

def year_path(year: int) -> str:
    return os.path.join(OUT_DIR, f"{year}.jsonl")


def load_year(year: int) -> dict:
    out = {}
    path = year_path(year)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                out[(rec["date"], rec["venue_code"])] = rec
    return out


def save_year(year: int, rows_by_key: dict) -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    recs = sorted(rows_by_key.values(),
                  key=lambda r: (r["date"], r["venue_code"]))
    with open(year_path(year), "w", encoding="utf-8") as fh:
        for rec in recs:
            fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    return len(recs)


def sync_year(year: int) -> dict:
    pdfs = enumerate_pdfs(year)
    merged = load_year(year)
    warnings = []
    parsed_pdfs = 0
    for spec in pdfs:
        try:
            data = fetch(spec["url"], binary=True)
        except RuntimeError as exc:
            warnings.append(str(exc))
            continue
        rows, warns = parse_pdf_bytes(data, spec["venue_code"],
                                      spec["meeting"], year, spec["source"])
        warnings.extend(f"{spec['source']}: {w}" for w in warns)
        for rec in rows:
            merged[(rec["date"], rec["venue_code"])] = rec
        parsed_pdfs += 1
        time.sleep(0.4)
    total = save_year(year, merged)
    return {"year": year, "pdfs": len(pdfs), "parsed": parsed_pdfs,
            "rows": total, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true",
                    help=f"sync all years {FIRST_YEAR}..current")
    ap.add_argument("--year", type=int, help="sync a single year")
    args = ap.parse_args()

    now = jst_now()
    if args.backfill:
        years = list(range(FIRST_YEAR, now.year + 1))
    elif args.year:
        years = [args.year]
    else:
        years = [now.year]
        if now.month == 1:
            years.append(now.year - 1)  # late-December meetings update in Jan
    for year in years:
        try:
            res = sync_year(year)
        except RuntimeError as exc:
            print(f"[{year}] FAILED: {exc}", file=sys.stderr)
            continue
        print(f"[{year}] pdfs={res['pdfs']} parsed={res['parsed']} "
              f"rows={res['rows']} warnings={len(res['warnings'])}")
        for w in res["warnings"][:20]:
            print(f"  warn: {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
