#!/usr/bin/env python3
"""One-off: the oikiri (追い切り) rows of past JRA races (owner 2026-12-09).

The saved backfill (research/backfill, 2026-08..11) keeps processed
signals only, not the oikiri lap times, so the newspaper page of each
past JRA race is fetched once more (one page per race, the owner's cookie,
one session) and its oikiri table is written in the research format:

    rewrite/data/research/training_oikiri/<date>.jsonl

    python scripts/arvexq_oikiri_backfill.py --dates 2026-11-15,2026-11-14
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import netkeiba_direct_collect as nk  # noqa: E402

ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "rewrite", "data", "research", "training_oikiri")


def run(dates: list[str], delay: float) -> int:
    session = nk.login()
    os.makedirs(OUT, exist_ok=True)
    total = 0
    for date in dates:
        path = os.path.join(OUT, f"{date}.jsonl")
        if os.path.exists(path) and os.path.getsize(path) > 0:
            print(f"SKIP {date}: already have it")
            continue
        try:
            races = nk.race_list_for_date(session, date, "jra")
        except Exception as exc:  # noqa: BLE001
            print(f"LIST_FAILED {date}: {exc}")
            continue
        rows = 0
        with open(path, "w", encoding="utf-8") as fh:
            for rid in races:
                url = f"https://race.netkeiba.com/race/newspaper.html?race_id={rid}"
                try:
                    html = nk.fetch(session, url, referer=url)
                except Exception as exc:  # noqa: BLE001
                    print(f"FETCH_FAILED {rid}: {exc}")
                    time.sleep(delay)
                    continue
                for number, tab in nk._oikiri_rows(html).items():
                    fh.write(json.dumps({
                        "version": "arvexq-research-oikiri-v1", "date": date,
                        "circuit": "jra", "race": rid, "horseNo": int(number),
                        "header": tab["header"], "rows": tab["rows"],
                    }, ensure_ascii=False, separators=(",", ":")) + "\n")
                    rows += 1
                time.sleep(delay)
        print(f"{date}: races {len(races)} horses {rows}")
        total += rows
        if races and rows == 0:
            print("::warning::no oikiri rows at all — the cookie may have expired; stopping")
            break
    print(f"TOTAL horses {total}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", required=True)
    ap.add_argument("--delay-sec", type=float, default=1.2)
    a = ap.parse_args()
    return run([d.strip() for d in a.dates.split(",") if d.strip()], a.delay_sec)


if __name__ == "__main__":
    sys.exit(main())
