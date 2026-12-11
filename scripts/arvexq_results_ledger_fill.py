"""Prove the research results archive is complete, day by day, and fill gaps.

2026-12-11 (owner: 案A): db.netkeiba.com refuses the runners, so JRA
career start counts are counted from our own results archive
(rewrite/data/research/results/<date>.json) instead.  A count is only
evidence when every race the horse could have run in is archived, so this
records, for each date, the race list netkeiba publishes (race.netkeiba.com
/ nar.netkeiba.com race_list pages, which still answer the runners) and
which of those races the archive is missing.  Missing races are fetched
once through netkeiba_direct_results.py and merged into the archive.

  python scripts/arvexq_results_ledger_fill.py --from 2026-12-10 --to 2025-01-01
writes rewrite/data/research/results_coverage.json
  {"version": 1, "days": {date: {"expected": [pack ids], "missing": [pack ids],
                                  "checkedAt": iso}}}
A date with "expected": [] was checked and had no racing.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import date as Date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import netkeiba_direct_results as nr  # noqa: E402

RESULTS = os.path.join(ROOT, "rewrite", "data", "research", "results")
COVERAGE = os.path.join(ROOT, "rewrite", "data", "research", "results_coverage.json")
BANEI = {"65"}  # 帯広ばんえい: outside every lane


def load_coverage() -> dict:
    try:
        data = json.load(open(COVERAGE, encoding="utf-8"))
        if isinstance(data.get("days"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "days": {}}


def save_coverage(cov: dict) -> None:
    cov["days"] = dict(sorted(cov["days"].items()))
    tmp = COVERAGE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cov, fh, ensure_ascii=False, indent=0, separators=(",", ":"))
    os.replace(tmp, COVERAGE)


def archived_ids(day: str) -> set[str]:
    try:
        return set((json.load(open(os.path.join(RESULTS, f"{day}.json"), encoding="utf-8"))
                    .get("races") or {}))
    except (OSError, ValueError):
        return set()


def expected_for(session, day: str) -> tuple[list[str], list[str]] | None:
    """(pack ids, netkeiba race ids) on netkeiba's race lists; None if a list could not be read."""
    packs, rids = [], []
    for circuit in ("jra", "nar"):
        ymd = day.replace("-", "")
        host = nr.PC_HOST[circuit]
        ids = None
        for path in ("race_list.html", "race_list_sub.html"):
            try:
                html = nr.fetch(session, f"https://{host}/top/{path}?kaisai_date={ymd}", min_bytes=500)
            except nr.ResultsError:
                continue
            ids = sorted(set(re.findall(r"race_id=(\d{12})", html)))
            if ids or "race_list_sub" in path:
                break
        if ids is None:
            return None
        for rid in ids:
            if rid[4:6] in BANEI:
                continue
            pack, venue = nr.pack_race_id(day, rid, circuit)
            if venue is None:
                continue
            packs.append(pack)
            rids.append(rid)
        time.sleep(0.5)
    return packs, rids


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="newest", required=True)
    ap.add_argument("--to", dest="oldest", required=True)
    ap.add_argument("--recheck", action="store_true",
                    help="re-read the race lists of dates already proven complete")
    a = ap.parse_args()
    session = nr.login()
    cov = load_coverage()
    day = Date.fromisoformat(a.newest)
    stop = Date.fromisoformat(a.oldest)
    done = 0
    while day >= stop:
        d = day.isoformat()
        day -= timedelta(days=1)
        prev = cov["days"].get(d)
        if prev and not prev.get("missing") and not a.recheck:
            continue
        got = expected_for(session, d)
        if got is None:
            print(json.dumps({"date": d, "listUnreadable": True}), flush=True)
            continue
        packs, rids = got
        have = archived_ids(d)
        missing = [(p, r) for p, r in zip(packs, rids) if p not in have]
        if missing:
            subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "netkeiba_direct_results.py"),
                            "--date", d, "--out-root", os.path.join(ROOT, "rewrite", "data", "nk_results"),
                            "--race-ids", ",".join(r for _, r in missing), "--delay-sec", "0.5"],
                           check=False)
            subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "arvexq_results_archive.py"),
                            "--date", d, "--merge"], check=False)
            have = archived_ids(d)
        still = sorted(p for p in packs if p not in have)
        cov["days"][d] = {"expected": sorted(packs), "missing": still,
                          "checkedAt": datetime.now().isoformat(timespec="seconds")}
        print(json.dumps({"date": d, "expected": len(packs), "fetched": len(missing) - len(still),
                          "missing": len(still)}), flush=True)
        done += 1
        if done % 20 == 0:
            save_coverage(cov)
    save_coverage(cov)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
