"""Odds-aware marks for the day's races still to run (2026-12-02, user order
"オッズ込みで出し直す", app only — the day's X/note results stay scored on
the marks posted that morning via api-static/posted-marks/<date>.json).

  q_i ∝ p_model_i^A · p_market_i^B   (Benter two-stage blend)
  p_market from the live win odds (1/odds, normalised)

A=0.3, B=1.0 is an experiment, not a fit: the fitted NAR model weight on
233 races is ≈0 (api-static/blend.json), which would reduce the marks to
the popularity order. Races within 15 minutes of the off, or with a result,
are never touched.

  python scripts/arvexq_odds_remark.py --date 2026-12-02 [--a 0.3 --b 1.0]
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = os.path.join(ROOT, "arvexq", "ui", "static", "api-static")
MARKS = ["◎", "○", "▲", "△", "☆"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--a", type=float, default=0.3)
    ap.add_argument("--b", type=float, default=1.0)
    ap.add_argument("--lead-min", type=int, default=15)
    args = ap.parse_args()
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    done = []
    for path in sorted(glob.glob(os.path.join(API, "race", f"nar-{args.date}-*.json"))):
        pack = json.load(open(path, encoding="utf-8"))
        d = pack["detail"]
        if (d.get("result") or {}).get("finishers") or not d.get("predictionMarks"):
            continue
        post = dt.datetime.fromisoformat(f"{args.date}T{(d.get('scheduledStartTime') or d['startTime'])[:5]}:00+09:00")
        if post - now < dt.timedelta(minutes=args.lead_min):
            continue
        try:
            odds = json.load(open(os.path.join(API, "live-odds", f"{d['id']}.json"), encoding="utf-8")).get("odds") or []
        except (OSError, ValueError):
            continue
        mkt = {int(o["horse_no"]): 1 / float(o["win_odds"]) for o in odds
               if o.get("win_odds") and not o.get("scratched") and float(o["win_odds"]) > 0}
        diag = {int(x["horseNumber"]): x.get("winProbability") for x in (d.get("unifiedForecast") or {}).get("diagnosis") or []
                if x.get("winProbability")}
        nums = [n for n in mkt if n in diag]
        if len(nums) < 3:
            continue
        sm = sum(mkt[n] for n in nums)
        raw = {n: (diag[n] ** args.a) * ((mkt[n] / sm) ** args.b) for n in nums}
        tot = sum(raw.values())
        q = {n: v / tot for n, v in raw.items()}
        order = sorted(q, key=q.get, reverse=True)
        d["predictionMarks"] = [{"horseNumber": n, "mark": MARKS[i], "winProbability": round(q[n], 4)} for i, n in enumerate(order[:5])]
        h, o, t = order[0], order[1], order[2]
        reason = "◎を軸に複勝とワイド2点（印はオッズ込みの試験版。結果の集計は朝に出した印で行います）"
        d["recommendedBets"] = [{"kind": "複勝", "combos": [[h]], "points": 1, "reason": reason},
                                {"kind": "ワイド", "combos": [[h, o], [h, t]], "points": 2, "reason": reason}]
        meta = d.setdefault("preparedMeta", {}).setdefault("rewritePublish", {})
        meta["oddsRemark"] = {"a": args.a, "b": args.b, "at": now.isoformat(timespec="seconds"),
                              "note": "app only; results scored on posted-marks"}
        json.dump(pack, open(path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        done.append((d["id"], order[:3]))
    print(json.dumps(done, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
