#!/usr/bin/env python3
"""Backfill one past date into the research corpus (2026-12-01).

Inputs (written by the collection and results lanes):
  rewrite/data/nk_forward/<date>/{nar,jra}/   pre-race netkeiba materials
  rewrite/data/nk_forward/<date>/race-details/ per-race packs (field, past runs)
  rewrite/data/nk_results/<date>.json          results, final win odds, payouts

Outputs (research only; the production training set is untouched):
  rewrite/data/research/backfill/<seg>/<date>.json  odds-free lane records
      with winner / top3 (built by the lanes' own record builders, so
      the signals match production byte for byte)
  rewrite/data/research/market_rows.jsonl           per race: market
      probabilities from the final win odds, the odds, the payouts
      (appended once per race; the research harness reads them)

Final odds stand in for bet-time odds (a mild optimistic bias for any
bet-rule result built on them).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "rewrite", "data", "research")


def load(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def results_by_race(date):
    data = load(os.path.join(ROOT, "rewrite", "data", "nk_results", f"{date}.json")) or {}
    out = {}
    for rid, race in (data.get("races") or {}).items():
        res = race.get("result") or {}
        fins = res.get("finishers") or []
        if not fins or not res.get("payouts"):
            continue
        out[rid] = res
    return out


def build_records(date, seg):
    mat = os.path.join(ROOT, "rewrite", "data", "nk_forward", date, seg)
    packs = os.path.join(ROOT, "rewrite", "data", "nk_forward", date, "race-details")
    if not os.path.isdir(mat) or not os.path.isdir(packs):
        return []
    tmp = os.path.join("/tmp", f"backfill-{seg}-{date}.json")
    cmd = [sys.executable, os.path.join(ROOT, "scripts", f"arvexq_oddsfree_{seg}_build.py"),
           "--date", date, "--materials-dir", mat, "--packs-dir", packs, "--out", tmp]
    if seg == "jra":
        nk = os.path.join(ROOT, "rewrite", "data", "nk_materials", f"{date}-jra.json")
        if os.path.exists(nk):
            cmd += ["--nk-materials", nk]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    print(proc.stdout.strip()[-300:] or proc.stderr.strip()[-300:])
    return load(tmp) or []


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    args = ap.parse_args(argv)
    date = args.date
    results = results_by_race(date)
    os.makedirs(OUT, exist_ok=True)
    market_path = os.path.join(OUT, "market_rows.jsonl")
    have = set()
    if os.path.exists(market_path):
        for line in open(market_path):
            if line.strip():
                have.add(json.loads(line)["race"])
    new_market = []
    summary = {}
    for seg in ("nar", "jra"):
        recs = build_records(date, seg)
        kept = []
        for rec in recs:
            res = results.get(rec["race_id"])
            if not res:
                continue
            fins = sorted(res["finishers"], key=lambda f: f.get("finish") or 99)
            if not fins or fins[0].get("finish") != 1:
                continue
            rec["winner"] = int(fins[0]["horseNumber"])
            rec["top3"] = [int(f["horseNumber"]) for f in fins if (f.get("finish") or 99) <= 3]
            kept.append(rec)
            odds = {int(f["horseNumber"]): f.get("winOdds") for f in fins if f.get("winOdds")}
            field = [int(n) for n in rec["field"]]
            if rec["race_id"] in have or any(not odds.get(n) for n in field):
                continue
            inv = {n: 1.0 / odds[n] for n in field}
            tot = sum(inv.values())
            pay = defaultdict(dict)
            for p in res["payouts"]:
                nums = [t for t in str(p.get("combination") or "").replace("→", "-").replace(" ", "-").split("-") if t.strip().isdigit()]
                pay[p.get("type")]["-".join(nums)] = p.get("amount") or 0
            new_market.append({
                "segment": seg, "date": date, "race": rec["race_id"], "winner": rec["winner"],
                "m": {str(n): round(v / tot, 6) for n, v in inv.items()},
                "odds": {str(n): odds[n] for n in field}, "pay": dict(pay),
                "source": "backfill: final win odds (nk_results)"})
        if kept:
            d = os.path.join(OUT, "backfill", seg)
            os.makedirs(d, exist_ok=True)
            json.dump(kept, open(os.path.join(d, f"{date}.json"), "w"), ensure_ascii=False)
        summary[seg] = {"records": len(recs), "with_result": len(kept)}
    with open(market_path, "a") as fh:
        for r in new_market:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    summary["market_rows_added"] = len(new_market)
    print(json.dumps({"date": date, **summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
