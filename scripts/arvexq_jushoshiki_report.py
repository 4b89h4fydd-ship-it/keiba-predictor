"""Nightly WIN5 / トリプル馬単 report (2026-12-04, user order).

Every night, for every published win5 / triple-umantan date whose
races have settled, score each published version (本線版 /
高配当版; legacy files without "plans" are scored as their single
plan) and a naive baseline -- "オッズ上位を同じ点数で買った場合":
the market's top picks allocated thinnest-leg-first up to the same
total points.  Per date and version the row records:

  * legsHit / legsSurvived (consecutive hits from the first leg)
  * fullHit
  * the plan's pre-race hit probability (as published; recomputed
    from the published picks for legacy files)
  * points and amount

Outputs (rebuilt in full each run, idempotent):
  rewrite/data/jushoshiki_report/rows.jsonl
  rewrite/data/jushoshiki_report/summary.json

Shadow only: nothing here touches generation, packs or posts.
Dates whose races have not all settled are listed as pending and
kept out of the aggregates.

What gets scored (2026-12-04 delivery flow): the plans in the
published file ARE the day's formal bets — the publisher posts
them once, about 60 minutes before the deadline, and the
generator freezes the file from that moment on (see the freeze
guard in arvexq_auto_win5.py / arvexq_auto_triple.py), so the
rows below score exactly what was posted, never a later rebuild.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arvexq_jushoshiki_plan as planmod

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "arvexq" / "ui" / "static" / "api-static"
OUT_DIR = ROOT / "rewrite" / "data" / "jushoshiki_report"


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _result(detail: dict) -> tuple[int, int] | None:
    res = detail.get("result") or {}
    fin = {f.get("finish"): f.get("horseNumber")
           for f in res.get("finishers") or []}
    if fin.get(1) is None:
        return None
    return fin.get(1), fin.get(2)


def _market_probs(detail: dict) -> dict:
    odds = {}
    for h in detail.get("horses") or []:
        o = h.get("winOdds")
        if isinstance(o, (int, float)) and o > 1.0:
            odds[int(h["horseNumber"])] = float(o)
    return planmod.market_probabilities(odds)


def _score_legs(leg_hits: list) -> tuple[int, int, bool]:
    survived = 0
    for hit in leg_hits:
        if not hit:
            break
        survived += 1
    return sum(leg_hits), survived, all(leg_hits)


def _win5_versions(data: dict) -> list:
    """(name, unit_yen, points, hit_probability, [pick numbers per
    leg], [odds stamp per leg])"""
    out = []
    plans = data.get("plans") or {}
    if plans:
        for name in ("honsen", "highPayout"):
            p = plans.get(name)
            if not p:
                continue
            legs = [[int(x["number"]) for x in leg.get("picks") or []]
                    for leg in p.get("legs") or []]
            stamps = [leg.get("oddsUpdatedAt") for leg in p.get("legs") or []]
            out.append((name, int(p.get("unitYen") or 100),
                        int(p.get("points") or 0),
                        p.get("hitProbability"), legs, stamps))
        return out
    plan = data.get("plan") or {}
    legs = [[int(x["number"]) for x in leg.get("picks") or []]
            for leg in plan.get("legs") or []]
    if legs:
        # Legacy plan: pre-race hit probability from the published
        # picks' engine win probabilities (the basis of that era).
        by_id = {r["raceId"]: {int(c["number"]): float(c.get("winProbability") or 0)
                               for c in r.get("candidates") or []}
                 for r in data.get("races") or []}
        hit_p = 1.0
        for leg, race in zip(plan.get("legs") or [], data.get("races") or []):
            probs = by_id.get(race["raceId"], {})
            hit_p *= sum(probs.get(int(x["number"]), 0.0)
                         for x in leg.get("picks") or [])
        stamps = [r.get("oddsUpdatedAt") for r in data.get("races") or []]
        out.append(("honsen", 100, int(plan.get("points") or 0), hit_p, legs, stamps))
    return out


def _triple_versions(data: dict) -> list:
    """(name, unit_yen, points, hit_probability, [pair tuples per
    leg], [odds stamp per leg])"""
    out = []
    plans = data.get("plans") or {}
    if plans:
        for name in ("honsen", "highPayout"):
            p = plans.get(name)
            if not p:
                continue
            legs = [[(int(x["firstNumber"]), int(x["secondNumber"]))
                     for x in leg.get("pairs") or []]
                    for leg in p.get("legs") or []]
            stamps = [leg.get("oddsUpdatedAt") for leg in p.get("legs") or []]
            out.append((name, int(p.get("unitYen") or 50),
                        int(p.get("points") or 0),
                        p.get("hitProbability"), legs, stamps))
        return out
    legs = []
    hit_p = 1.0
    points = 1
    stamps = []
    for race in data.get("races") or []:
        sel = race.get("selected") or []
        legs.append([(int(x["firstNumber"]), int(x["secondNumber"])) for x in sel])
        hit_p *= sum(float(x.get("prob") or 0) for x in sel)
        points *= max(1, len(sel))
        stamps.append(race.get("oddsUpdatedAt"))
    if legs:
        out.append(("honsen", 100, points, hit_p, legs, stamps))
    return out


def _baseline_win5(details: list, target_points: int) -> tuple[list, int]:
    pools = []
    orders = []
    for det in details:
        probs = _market_probs(det)
        orders.append([n for n, _ in sorted(probs.items(), key=lambda kv: (-kv[1], kv[0]))])
        pools.append(sorted(probs.values(), reverse=True))
    counts = planmod.plain_counts(pools, target_points)
    points = 1
    for c in counts:
        points *= max(1, c)
    return [order[:c] for order, c in zip(orders, counts)], points


def _baseline_triple(details: list, target_points: int) -> tuple[list, int]:
    pools = []
    pair_orders = []
    for det in details:
        probs = _market_probs(det)
        pairs = planmod.exacta_pairs(probs)
        pair_orders.append([(a, b) for _, a, b in pairs])
        pools.append([p for p, _, _ in pairs])
    counts = planmod.plain_counts(pools, target_points)
    points = 1
    for c in counts:
        points *= max(1, c)
    return [order[:c] for order, c in zip(pair_orders, counts)], points


def _dates(kind: str) -> list:
    d = API / kind
    if not d.is_dir():
        return []
    return sorted(p.stem for p in d.glob("20*.json"))


def build_rows() -> tuple[list, list, list]:
    rows, pending, skipped = [], [], []
    for kind, versions_fn, baseline_fn, is_win5 in (
        ("win5", _win5_versions, _baseline_win5, True),
        ("triple-umantan", _triple_versions, _baseline_triple, False),
    ):
        product = "win5" if is_win5 else "triple"
        for date in _dates(kind):
            data = _load(API / kind / f"{date}.json")
            if not data:
                continue
            race_ids = [r["raceId"] for r in data.get("races") or []]
            details, results = [], []
            settled = True
            for rid in race_ids:
                pack = _load(API / "race" / f"{rid}.json")
                det = (pack or {}).get("detail") or {}
                details.append(det)
                res = _result(det) if det else None
                if res is None or (not is_win5 and res[1] is None):
                    settled = False
                results.append(res)
            if not settled:
                pending.append({"date": date, "product": product})
                continue
            versions = versions_fn(data)
            if not versions:
                # Pre-plan-era file (e.g. WIN5 2026-11-29): no
                # published plan exists to score; the displayed
                # runner set of that era is not a plan and is not
                # reconstructed here.
                skipped.append({"date": date, "product": product,
                                "reason": "no published plan"})
                continue
            for name, unit, points, hit_p, legs, stamps in versions:
                if is_win5:
                    leg_hits = [results[i][0] in legs[i] for i in range(len(legs))]
                else:
                    leg_hits = [results[i] in legs[i] for i in range(len(legs))]
                legs_hit, survived, full = _score_legs(leg_hits)
                rows.append({
                    "date": date, "product": product, "version": name,
                    "points": points, "amount": points * unit,
                    "hitProbability": (round(float(hit_p), 6)
                                       if hit_p is not None else None),
                    "legsHit": legs_hit, "legsSurvived": survived,
                    "fullHit": full,
                    # Which odds snapshot the plan rested on, per
                    # leg, as stamped in the published file (the
                    # pack's capture time -- generation runs before
                    # the closing odds exist).
                    "oddsUpdatedAt": stamps,
                })
                if name != "honsen":
                    continue
                b_legs, b_points = baseline_fn(details, points)
                if is_win5:
                    b_hits = [results[i][0] in b_legs[i] for i in range(len(b_legs))]
                else:
                    b_hits = [results[i] in b_legs[i] for i in range(len(b_legs))]
                b_hit, b_surv, b_full = _score_legs(b_hits)
                rows.append({
                    "date": date, "product": product, "version": "baseline",
                    "points": b_points, "amount": b_points * unit,
                    "hitProbability": None,
                    "legsHit": b_hit, "legsSurvived": b_surv,
                    "fullHit": b_full,
                    # The baseline is recomputed from the packs'
                    # odds as they stand at report time.
                    "oddsUpdatedAt": [det.get("oddsUpdatedAt") for det in details],
                })
    return rows, pending, skipped


def main() -> int:
    rows, pending, skipped = build_rows()
    summary = {}
    for row in rows:
        key = f"{row['product']}:{row['version']}"
        agg = summary.setdefault(key, {
            "days": 0, "fullHits": 0, "legsHit": 0, "legs": 0,
            "legsSurvived": 0, "totalPoints": 0, "totalAmount": 0,
            "hitProbabilitySum": 0.0, "hitProbabilityDays": 0,
        })
        agg["days"] += 1
        agg["fullHits"] += 1 if row["fullHit"] else 0
        agg["legsHit"] += row["legsHit"]
        agg["legs"] += 5 if row["product"] == "win5" else 3
        agg["legsSurvived"] += row["legsSurvived"]
        agg["totalPoints"] += row["points"]
        agg["totalAmount"] += row["amount"]
        if row["hitProbability"] is not None:
            agg["hitProbabilitySum"] += row["hitProbability"]
            agg["hitProbabilityDays"] += 1
    for agg in summary.values():
        if agg["hitProbabilityDays"]:
            agg["meanHitProbability"] = round(
                agg["hitProbabilitySum"] / agg["hitProbabilityDays"], 6)
        else:
            agg["meanHitProbability"] = None
        del agg["hitProbabilitySum"], agg["hitProbabilityDays"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "rows.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8")
    (OUT_DIR / "summary.json").write_text(
        json.dumps({"versions": summary, "pending": pending,
                    "skipped": skipped},
                   ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    print(f"jushoshiki report: {len(rows)} rows, {len(pending)} pending, "
          f"{len(skipped)} skipped")
    for key in sorted(summary):
        agg = summary[key]
        print(f"  {key}: days={agg['days']} fullHits={agg['fullHits']} "
              f"legsHit={agg['legsHit']}/{agg['legs']} "
              f"meanHitP={agg['meanHitProbability']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
