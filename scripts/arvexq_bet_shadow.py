"""Bet-plan shadow ledger (2026-12-01, user order "おすすめで").

Records, race by race and never touching the published product, how
alternative bet plans would have settled, so the decision on using
market odds in bet selection can be made on accumulated forward data.

For every settled race of the odds-free lanes (NAR / JRA) that has
saved payouts in the static race packs:
  * the lane's DayModel for the race date (trained only on records
    dated before it) gives the odds-free win probabilities;
  * a market blend q ∝ p_model^a · p_market^b is fitted by conditional
    likelihood on ledger rows dated before the race date (needs at
    least two earlier dates);
  * each plan's stake / return is settled against the saved payouts.

Rows are appended to rewrite/data/bet_shadow/rows.jsonl once per race
(the static packs are pruned to 14 days; the ledger keeps the payouts
that were used) and rewrite/data/bet_shadow/summary.json is rebuilt.
Final win odds stand in for the bet-time odds: a mild optimistic
bias, stated in the summary.
"""
from __future__ import annotations

import argparse
import glob
import itertools
import json
import math
import os
import random
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from arvexq.prediction import oddsfree_jra, oddsfree_nar  # noqa: E402

PACKS = os.path.join(ROOT, "arvexq", "ui", "static", "api-static", "race")
OUT = os.path.join(ROOT, "rewrite", "data", "bet_shadow")
LANES = {"nar": oddsfree_nar, "jra": oddsfree_jra}
CURRENT_POINTS = {"ワイド": 6, "馬連": 5, "馬単": 6, "3連複": 8, "3連単": 24}
EV_THRESHOLDS = (1.0, 1.05, 1.1, 1.2)


def load_pack(race_id):
    path = os.path.join(PACKS, race_id + ".json")
    if not os.path.exists(path):
        return None
    detail = (json.load(open(path)).get("detail") or {})
    result = detail.get("result") or {}
    payouts = result.get("payouts") or []
    odds = {int(o["number"]): o["winOdds"]
            for o in detail.get("oddsView") or [] if o.get("winOdds")}
    for f in result.get("finishers") or []:
        if f.get("winOdds") and f.get("horseNumber"):
            odds.setdefault(int(f["horseNumber"]), f["winOdds"])
    if not payouts or not odds:
        return None
    pay = defaultdict(dict)
    for item in payouts:
        nums = [t for t in str(item.get("combination") or "")
                .replace("→", "-").replace(" ", "-").split("-")
                if t.strip().isdigit()]
        pay[item.get("type")]["-".join(nums)] = item.get("amount") or 0
    return {"odds": odds, "pay": dict(pay)}


def harville(p, order):
    out, rest = 1.0, 1.0
    for n in order:
        if rest <= 1e-9:
            return 0.0
        out *= p[n] / rest
        rest -= p[n]
    return out


def joint(p):
    nums = sorted(p)
    exacta = {o: harville(p, o) for o in itertools.permutations(nums, 2)}
    trifecta = {o: harville(p, o) for o in itertools.permutations(nums, 3)}
    quinella, trio, wide = defaultdict(float), defaultdict(float), defaultdict(float)
    for (a, b), v in exacta.items():
        quinella[tuple(sorted((a, b)))] += v
    for o, v in trifecta.items():
        k = tuple(sorted(o))
        trio[k] += v
        for pair in itertools.combinations(k, 2):
            wide[pair] += v
    return {"馬単": exacta, "馬連": dict(quinella), "3連単": trifecta,
            "3連複": dict(trio), "ワイド": dict(wide)}


def settle(kind, combo, pay):
    table = pay.get(kind) or {}
    if kind in ("馬連", "ワイド", "3連複", "複勝"):
        want = sorted(combo)
        for key, amount in table.items():
            if sorted(int(x) for x in key.split("-")) == want:
                return amount
        return 0
    return table.get("-".join(str(n) for n in combo), 0)


def market(odds, field):
    inv = {n: 1.0 / odds[n] for n in field}
    total = sum(inv.values())
    return {n: v / total for n, v in inv.items()}


def blend(p, m, ab):
    a, b = ab
    z = {n: a * math.log(max(p[n], 1e-6)) + b * math.log(max(m[n], 1e-6))
         for n in p}
    top = max(z.values())
    e = {n: math.exp(v - top) for n, v in z.items()}
    s = sum(e.values())
    return {n: v / s for n, v in e.items()}


def fit_blend(rows):
    from scipy.optimize import minimize
    data = [({int(k): v for k, v in r["p"].items()},
             {int(k): v for k, v in r["m"].items()}, r["winner"])
            for r in rows if r.get("winner") is not None]
    if not data:
        return None

    def nll(ab):
        return -sum(math.log(max(blend(p, m, ab).get(w, 1e-12), 1e-12))
                    for p, m, w in data)
    res = minimize(nll, [0.5, 0.5], method="Nelder-Mead")
    return [float(res.x[0]), float(res.x[1])]


def plans(p, q, odds, pay):
    """{plan name: [stake, return]} for one race (100 yen a point)."""
    out = defaultdict(lambda: [0, 0])

    def bet(name, kind, combo):
        out[name][0] += 100
        out[name][1] += settle(kind, combo, pay)
    top = max(sorted(p), key=lambda n: p[n])
    bet("model:◎複勝", "複勝", (top,))
    bet("model:◎単勝", "単勝", (top,))
    j = joint(p)
    for kind, k in CURRENT_POINTS.items():
        for combo in sorted(j[kind], key=j[kind].get, reverse=True)[:k]:
            bet("model:全券種49点", kind, combo)
    if q is not None:
        top_q = max(sorted(q), key=lambda n: q[n])
        bet("blend:◎複勝", "複勝", (top_q,))
        bet("blend:◎単勝", "単勝", (top_q,))
        jq = joint(q)
        for kind, k in CURRENT_POINTS.items():
            for combo in sorted(jq[kind], key=jq[kind].get, reverse=True)[:k]:
                bet("blend:全券種49点", kind, combo)
        for th in EV_THRESHOLDS:
            for n in sorted(q):
                if q[n] * odds[n] >= th:
                    bet(f"blend:単勝EV≥{th}", "単勝", (n,))
    return {k: v for k, v in out.items()}


def load_ledger():
    path = os.path.join(OUT, "rows.jsonl")
    if not os.path.exists(path):
        return []
    return [json.loads(line) for line in open(path) if line.strip()]


def lane_records(lane):
    base = lane.data_dir()
    records = {}
    path = os.path.join(base, "dataset.json")
    if os.path.exists(path):
        for r in json.load(open(path)):
            records[r["race_id"]] = r
    for f in sorted(glob.glob(os.path.join(base, "20*.json"))):
        for r in json.load(open(f)):
            records.setdefault(r["race_id"], r)
    return records


def update(ledger):
    done = {r["race"] for r in ledger}
    added = []
    for seg, lane in LANES.items():
        recs = [r for r in lane_records(lane).values()
                if r.get("segment") == seg]
        dates = sorted({r["date"] for r in recs})
        for date in dates:
            todo = [r for r in recs if r["date"] == date
                    and r["race_id"] not in done]
            if not todo:
                continue
            train = [r for r in recs if r["date"] < date
                     and r.get("winner") is not None]
            if len(train) < lane.MIN_TRAIN_RACES:
                continue
            model = None
            prior = [r for r in ledger + added
                     if r["segment"] == seg and r["date"] < date]
            ab = (fit_blend(prior)
                  if len({r["date"] for r in prior}) >= 2 else None)
            for rec in todo:
                if not lane.race_gate(rec)[0]:
                    continue
                pack = load_pack(rec["race_id"])
                if pack is None:
                    continue
                field = [int(n) for n in rec["field"]]
                if any(n not in pack["odds"] for n in field):
                    continue
                if not pack["pay"].get("単勝"):
                    continue
                if model is None:
                    model = lane.DayModel(date, train)
                p = {int(k): v for k, v in model.predict(rec).items()}
                m = market(pack["odds"], field)
                q = blend(p, m, ab) if ab else None
                winners = [int(k) for k in (pack["pay"].get("単勝") or {})
                           if k.isdigit()]
                added.append({
                    "segment": seg, "date": date, "race": rec["race_id"],
                    "winner": winners[0] if winners else None,
                    "p": {str(n): round(v, 6) for n, v in p.items()},
                    "m": {str(n): round(v, 6) for n, v in m.items()},
                    "blendWeights": ab,
                    "odds": {str(n): pack["odds"][n] for n in field},
                    "pay": pack["pay"],
                    "plans": plans(p, q, pack["odds"], pack["pay"]),
                })
    return added


def summarize(ledger):
    rnd = random.Random(7)
    out = {"note": ("Shadow only; nothing here is published. Final win "
                    "odds stand in for bet-time odds (mild optimistic "
                    "bias). CI = 95% date-cluster bootstrap."),
           "segments": {}}
    for seg in LANES:
        rows = [r for r in ledger if r["segment"] == seg]
        per = defaultdict(lambda: defaultdict(lambda: [0, 0]))
        for r in rows:
            for name, (stake, ret) in r["plans"].items():
                per[name][r["date"]][0] += stake
                per[name][r["date"]][1] += ret
        table = {}
        for name, by_date in sorted(per.items()):
            days = sorted(by_date)
            stake = sum(by_date[d][0] for d in days)
            ret = sum(by_date[d][1] for d in days)
            boots = []
            for _ in range(2000):
                smp = [rnd.choice(days) for _ in days]
                s = sum(by_date[d][0] for d in smp)
                if s:
                    boots.append(sum(by_date[d][1] for d in smp) / s)
            boots.sort()
            table[name] = {
                "points": stake // 100, "days": len(days),
                "roi": round(ret / stake, 4) if stake else None,
                "ci95": [round(boots[int(0.025 * len(boots))], 4),
                         round(boots[int(0.975 * len(boots)) - 1], 4)]
                if boots else None}
        out["segments"][seg] = {
            "races": len(rows),
            "dates": sorted({r["date"] for r in rows}),
            "plans": table}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    ledger = load_ledger()
    added = update(ledger)
    ledger += added
    summary = summarize(ledger)
    print(f"added {len(added)} races; ledger {len(ledger)}")
    for seg, s in summary["segments"].items():
        print(f"[{seg}] {s['races']} races over {len(s['dates'])} dates")
        for name, row in s["plans"].items():
            print(f"  {name:22s} {row['points']:6d}点 roi={row['roi']} ci={row['ci95']}")
    if args.dry_run:
        return 0
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "rows.jsonl"), "a") as fh:
        for r in added:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"),
              ensure_ascii=False, indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
