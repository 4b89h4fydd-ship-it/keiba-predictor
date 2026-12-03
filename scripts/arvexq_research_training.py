"""Research capture: training （調教） data, saved daily from 2026-12-04.

Two datasets, both research-only (never fed to the oddsfree engine):

1. Training evaluations (A-E) + short comments
     python scripts/arvexq_research_training.py extract --date D
   Pure transform of the already-collected newspaper material
   (rewrite/data/nk_forward/<D>/{jra,nar}/newspaper.json, whose `chokyo`
   field is 短評＋評価, e.g. "好調子B"). Writes every runner (chokyo may
   be null — for NAR it is structurally absent, and recording that
   coverage is itself research data) to
   rewrite/data/research/training/<D>.jsonl.

2. Raw final-workout （追い切り） tables
     python scripts/arvexq_research_training.py oikiri --date D
   The collected material keeps only the critic text + grade; the raw
   workout rows (dates, course, times) are discarded at parse time and
   cannot be recovered later, so this fetches the netkeiba newspaper
   page again for each JRA race of the date (same logged-in session as
   the main collector) and stores the OikiriTable verbatim — header
   plus every row's cells per horse — in
   rewrite/data/research/training_oikiri/<D>.jsonl.
   NAR newspaper pages carry no workout table, so NAR dates produce
   an empty result by design.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESEARCH = os.path.join(ROOT, "rewrite", "data", "research")
FORWARD = os.path.join(ROOT, "rewrite", "data", "nk_forward")
GRADE_RE = re.compile(r"([A-E])$")


def _load_newspaper(date: str, circuit: str) -> dict | None:
    path = os.path.join(FORWARD, date, circuit, "newspaper.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def extract(date: str) -> int:
    out_dir = os.path.join(RESEARCH, "training")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{date}.jsonl")
    rows = 0
    graded = 0
    with open(out_path, "w", encoding="utf-8") as fh:
        for circuit in ("jra", "nar"):
            paper = _load_newspaper(date, circuit)
            if not paper:
                print(f"TRAINING_EXTRACT_SKIP no newspaper for {date} {circuit}")
                continue
            for race_id, race in (paper.get("races") or {}).items():
                for no, horse in sorted((race.get("horses") or {}).items(),
                                        key=lambda kv: int(kv[0])):
                    chokyo = horse.get("chokyo")
                    grade = None
                    if chokyo:
                        m = GRADE_RE.search(chokyo.strip())
                        if m:
                            grade = m.group(1)
                            graded += 1
                    fh.write(json.dumps({
                        "version": "arvexq-research-training-v1",
                        "date": date, "circuit": circuit, "race": race_id,
                        "horseNo": int(no), "name": horse.get("name"),
                        "chokyo": chokyo, "evaluation": grade,
                    }, ensure_ascii=False, separators=(",", ":")) + "\n")
                    rows += 1
    print(json.dumps({"date": date, "training_rows": rows, "graded": graded}))
    return 0


def _oikiri_tables(soup) -> list:
    """Yield (header_cells, [(horse_no, [row_cells, ...]), ...]) per table."""
    import netkeiba_direct_collect as nk

    tables = []
    for table in soup.find_all("table"):
        classes = table.get("class") or []
        rows = nk.table_rows(table)
        if not rows:
            continue
        header = [nk.clean_text(c.get_text(" ", strip=True)) for c in rows[0]]
        if "OikiriTable" not in classes and "調教タイム" not in " ".join(header):
            continue
        horses: list = []
        current = None
        for cells in rows[1:]:
            texts = [nk.clean_text(c.get_text(" ", strip=True)) for c in cells]
            number = None
            for c in cells:
                if "Umaban" in (c.get("class") or []):
                    number = nk.horse_number_cell(
                        nk.clean_text(c.get_text(" ", strip=True)))
                    break
            if number is None and len(texts) > 1:
                number = nk.horse_number_cell(texts[1])
            if number is not None:
                current = (int(number), [texts])
                horses.append(current)
            elif current is not None:
                current[1].append(texts)
        if horses:
            tables.append((header, horses))
    return tables


def oikiri(date: str, delay: float) -> int:
    paper = _load_newspaper(date, "jra")
    if not paper or not paper.get("races"):
        print(f"OIKIRI_SKIP no JRA newspaper for {date} (NAR-only or uncollected)")
        # Still write an empty file so the day's coverage state is explicit.
        out_dir = os.path.join(RESEARCH, "training_oikiri")
        os.makedirs(out_dir, exist_ok=True)
        open(os.path.join(out_dir, f"{date}.jsonl"), "w").close()
        return 0
    import time

    import netkeiba_direct_collect as nk
    from bs4 import BeautifulSoup

    session = nk.login()
    out_dir = os.path.join(RESEARCH, "training_oikiri")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{date}.jsonl")
    rows = 0
    with open(out_path, "w", encoding="utf-8") as fh:
        for race_id in sorted((paper.get("races") or {}).keys()):
            url = f"https://race.netkeiba.com/race/newspaper.html?race_id={race_id}"
            try:
                html = nk.fetch(session, url, referer=url)
            except Exception as exc:  # one bad race must not sink the day
                print(f"OIKIRI_FETCH_FAILED race={race_id} {exc}")
                continue
            soup = BeautifulSoup(html, "html.parser")
            for header, horses in _oikiri_tables(soup):
                for number, cells_rows in horses:
                    fh.write(json.dumps({
                        "version": "arvexq-research-oikiri-v1",
                        "date": date, "circuit": "jra", "race": race_id,
                        "horseNo": number, "header": header, "rows": cells_rows,
                    }, ensure_ascii=False, separators=(",", ":")) + "\n")
                    rows += 1
            time.sleep(delay)
    print(json.dumps({"date": date, "oikiri_rows": rows}))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("extract", "oikiri"):
        p = sub.add_parser(name)
        p.add_argument("--date", required=True)
        p.add_argument("--delay-sec", type=float, default=0.3)
    a = ap.parse_args()
    if a.cmd == "extract":
        return extract(a.date)
    return oikiri(a.date, a.delay_sec)


if __name__ == "__main__":
    sys.exit(main())
