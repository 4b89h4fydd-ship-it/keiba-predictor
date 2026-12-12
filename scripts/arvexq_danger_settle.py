#!/usr/bin/env python3
"""危ない人気馬の結果集計（台帳）.

For every date with a morning list (rewrite/data/danger/<date>.json),
join each listed favourite with the result (results archive first, the
settled race pack second) and keep one ledger row per favourite:

  rewrite/data/danger/ledger.jsonl   one row per (date, race, horse)
  rewrite/data/danger/summary.json   cumulative shares
  rewrite/data/danger/summary.md     the same, for people

The comparison that matters: the 3着内 share of the flagged favourites
against all morning favourites of the same popularity in the races the
list judged (never cherry-picked: every flagged horse counts, a
scratched one is recorded as 取消 and left out of the shares).

  python3 scripts/arvexq_danger_settle.py [--dates 2026-12-13,...]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "rewrite", "data")
DIR = os.path.join(DATA, "danger")
ARCHIVE = os.path.join(DATA, "research", "results")
PACKS = os.path.join(ROOT, "arvexq", "ui", "static", "api-static", "race")
JST = timezone(timedelta(hours=9))


def _load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def result_of(rid: str):
    """{horse number: finish (int) | None for 取消/除外/中止}, or None if
    the race has no settled result yet."""
    day = rid[4:14]
    arch = (_load(os.path.join(ARCHIVE, f"{day}.json")) or {}).get("races") or {}
    r = arch.get(rid)
    fins = (r or {}).get("finishers")
    if not fins:
        det = _load(os.path.join(PACKS, f"{rid}.json")) or {}
        det = det.get("detail", det)
        res = det.get("result") or {}
        if res.get("status") != "確定":
            return None
        fins = res.get("finishers")
    if not fins:
        return None
    out = {}
    for x in fins:
        if isinstance(x, dict) and x.get("horseNumber"):
            f = x.get("finish")
            label = str(x.get("finishLabel") or x.get("status") or "")
            if isinstance(f, int) and f > 0:
                out[int(x["horseNumber"])] = f
            elif "取" in label or "除" in label:
                out[int(x["horseNumber"])] = None      # 取消・除外: did not run
            else:
                out[int(x["horseNumber"])] = 99        # 中止 etc.: ran, not placed
    return out or None


def settle(dates: list[str]) -> list[dict]:
    path = os.path.join(DIR, "ledger.jsonl")
    old = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            try:
                r = json.loads(line)
                old[(r["date"], r["raceId"], r["horseNumber"])] = r
            except (ValueError, KeyError):
                continue
    for date in dates:
        body = _load(os.path.join(DIR, f"{date}.json"))
        if not body:
            continue
        for rid, e in (body.get("races") or {}).items():
            favs = e.get("favourites") or []
            if not favs:
                continue
            res = result_of(rid)
            if res is None:
                continue
            for f in favs:
                n = int(f["horseNumber"])
                fin = res.get(n) if n in res else None
                row = {"date": date, "raceId": rid, "circuit": rid[:3], "horseNumber": n,
                       "name": f.get("name"), "popularity": f.get("popularity"),
                       "morningOdds": f.get("morningOdds"), "ownRank": f.get("ownRank"),
                       "danger": bool(f.get("danger")), "judged": "note" not in f,
                       "oddsSource": e.get("oddsSource", "morning-materials"),
                       "finish": fin if fin != 99 else None, "scratched": n not in res or fin is None,
                       "top3": bool(fin is not None and fin <= 3)}
                old[(date, rid, n)] = row
    rows = sorted(old.values(), key=lambda r: (r["date"], r["raceId"], r["horseNumber"]))
    os.makedirs(DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def summarize(rows: list[dict]) -> dict:
    def agg(sel):
        s = [r for r in sel if r["judged"] and not r["scratched"]]
        n = len(s)
        return {"n": n, "top3": sum(r["top3"] for r in s),
                "top3Rate": round(sum(r["top3"] for r in s) / n, 3) if n else None,
                "win": sum(1 for r in s if r["finish"] == 1)}
    out = {"updatedAt": datetime.now(JST).isoformat(timespec="seconds"),
           "dates": sorted({r["date"] for r in rows}), "byCircuit": {},
           # the validated method uses the morning materials' odds; races
           # that fell back to the app card's odds are counted apart
           "appCardOddsRows": sum(1 for r in rows if r.get("oddsSource") == "app-card")}
    rows = [r for r in rows if r.get("oddsSource", "morning-materials") == "morning-materials"]
    for c in ("nar", "jra"):
        cs = [r for r in rows if r["circuit"] == c]
        block = {}
        for p in (1, 2):
            ps = [r for r in cs if r["popularity"] == p]
            block[f"pop{p}"] = {"danger": agg([r for r in ps if r["danger"]]),
                                "others": agg([r for r in ps if not r["danger"]]),
                                "all": agg(ps)}
        block["bothDanger"] = agg([r for r in cs if r["danger"]])
        out["byCircuit"][c] = block
    return out


def write_md(s: dict):
    name = {"nar": "地方", "jra": "中央"}
    lines = ["# 危ない人気馬の成績", "", f"更新: {s['updatedAt']}　対象日: {s['dates'][0] if s['dates'] else '-'}〜{s['dates'][-1] if s['dates'] else '-'}", "",
             "朝のオッズの1・2番人気のうち、自前の事実モデルで5位以下だった馬（危ない人気馬）の3着内率。比べる相手は、同じレース群の同じ人気の馬全体。", "",
             "| | 人気 | 危ない人気馬 3着内 | それ以外 3着内 | 全体 3着内 |", "|---|---|---|---|---|"]

    def f(a):
        return f"{a['top3']}/{a['n']}（{a['top3Rate']:.0%}）" if a["n"] else "—"
    for c in ("nar", "jra"):
        b = s["byCircuit"][c]
        for p in (1, 2):
            x = b[f"pop{p}"]
            lines.append(f"| {name[c]} | {p}番人気 | {f(x['danger'])} | {f(x['others'])} | {f(x['all'])} |")
    with open(os.path.join(DIR, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", default="")
    a = ap.parse_args()
    if a.dates:
        dates = [d.strip() for d in a.dates.split(",") if d.strip()]
    else:
        dates = sorted(os.path.basename(p)[:10] for p in glob.glob(os.path.join(DIR, "20*.json")))
    rows = settle(dates)
    s = summarize(rows)
    with open(os.path.join(DIR, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(s, fh, ensure_ascii=False, indent=1)
    write_md(s)
    pending = sum(1 for d in dates for e in ((_load(os.path.join(DIR, f"{d}.json")) or {}).get("races") or {}).values()
                  if e.get("favourites")) - len({(r["date"], r["raceId"]) for r in rows if r["date"] in dates})
    print("DANGER_SETTLE rows", len(rows), "pending races", max(pending, 0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
