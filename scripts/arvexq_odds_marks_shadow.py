#!/usr/bin/env python3
"""Odds-marks shadow ledger (2026-12-05, user order).

Since the 2026-12-05 issuance, a race whose payload carries a
real win odd for every runner is published on the market-implied
vector instead of the materials-only (engine) vector — the
odds-marks stage in scripts/arvexq_rewrite_publish.py. The
decision rested on a bet-plan comparison over only 89 races
(2026-12-02..04, NAR only), so this ledger keeps the comparison
running on live issuances: every night, for each settled race
whose publication carries the applied oddsMarks stamp, it
rebuilds the plan the preserved engine vector would have issued
(the publisher's own _recommended_plan, fed the stamp's
engineProbabilities) and scores BOTH plans against the pack's
settled payouts — cost, return and hits per ticket kind, plus
each vector's top-1 winner and top-3 winner containment.

Appends rewrite/data/odds_marks_shadow/rows.jsonl and rebuilds
summary.json. Shadow only: production marks, probabilities,
packs and plans are never touched; the preserved engine vector
is read, never written back. A race is recorded once its pack
carries a settled result; a race whose pack has no applied
stamp is noted as processed without a row (it never stood on
the market, so there is nothing to compare), and a race whose
result is not in yet stays pending for the next night.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.arvexq_rewrite_publish import _recommended_plan  # noqa: E402

PACKS_RACE_DIR = os.path.join(
    ROOT, "arvexq", "ui", "static", "api-static", "race")
LEDGER_DIR = os.path.join(ROOT, "rewrite", "data", "odds_marks_shadow")
ROWS_PATH = os.path.join(LEDGER_DIR, "rows.jsonl")
SUMMARY_PATH = os.path.join(LEDGER_DIR, "summary.json")
STATE_PATH = os.path.join(LEDGER_DIR, "state.json")

CUTOVER_DATE = "2026-12-05"
JST = ZoneInfo("Asia/Tokyo")
_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _payout_map(payouts) -> dict:
    """(ticket kind, combination key) -> yen returned per 100 yen."""
    out: dict = {}
    for p in payouts or []:
        if not isinstance(p, dict):
            continue
        kind = p.get("type")
        combo = str(p.get("combination") or "")
        try:
            amount = int(p.get("amount") or 0)
        except (TypeError, ValueError):
            continue
        if kind and combo and amount > 0:
            out.setdefault((kind, combo), amount)
    return out


def _combo_key(kind: str, combo) -> str:
    nums = [int(n) for n in combo]
    if kind == "ワイド":
        nums.sort()
    return "-".join(str(n) for n in nums)


def _score_plan(items, paymap) -> dict:
    cost = 0
    returned = 0
    by_kind: dict = {}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        bucket = by_kind.setdefault(
            kind, {"bets": 0, "hits": 0, "cost": 0, "return": 0})
        for combo in item.get("combos") or []:
            cost += 100
            bucket["bets"] += 1
            bucket["cost"] += 100
            amount = paymap.get((kind, _combo_key(kind, combo)))
            if amount:
                returned += amount
                bucket["hits"] += 1
                bucket["return"] += amount
    return {"cost": cost, "return": returned, "byKind": by_kind}


def _order(win: dict) -> list:
    """The publisher's own ordering: probability desc, number asc."""
    return sorted(win, key=lambda n: (-win[n], n))


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _load_state() -> set:
    processed: set = set()
    state = _load_json(STATE_PATH)
    if isinstance(state, dict):
        processed.update(state.get("processedRaceIds") or [])
    if os.path.exists(ROWS_PATH):
        with open(ROWS_PATH, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    processed.add(json.loads(line)["raceId"])
                except (ValueError, KeyError):
                    continue
    return processed


def _race_row(detail: dict):
    """(row, is_target) for one pack detail, or None when the
    race's result is not settled in the pack yet."""
    result = detail.get("result") or {}
    finishers = result.get("finishers") or []
    payouts = result.get("payouts") or []
    if not finishers or not payouts:
        return None
    stamp = ((detail.get("preparedMeta") or {}).get("rewritePublish")
             or {}).get("oddsMarks")
    if not (isinstance(stamp, dict) and stamp.get("applied")
            and stamp.get("engineProbabilities")):
        return (None, False)
    engine_win = {}
    for entry in stamp["engineProbabilities"]:
        try:
            engine_win[int(entry["horseNumber"])] = float(
                entry["winProbability"])
        except (TypeError, ValueError, KeyError):
            continue
    if len(engine_win) < 3:
        return (None, False)
    race_id = str(detail.get("id") or "")
    issued_win = {}
    for mark in (detail.get("unifiedForecast") or {}).get("marks") or []:
        try:
            issued_win[int(mark["horseNumber"])] = float(
                mark["winProbability"])
        except (TypeError, ValueError, KeyError):
            continue
    winners = [int(f["horseNumber"]) for f in finishers
               if isinstance(f, dict) and f.get("finish") == 1
               and isinstance(f.get("horseNumber"), int)]
    paymap = _payout_map(payouts)
    issued_items = (detail.get("preRaceBet") or {}).get("items") or []
    counter_items = _recommended_plan(race_id, engine_win)
    issued_order = _order(issued_win)
    engine_order = _order(engine_win)
    row = {
        "date": str(detail.get("date") or ""),
        "raceId": race_id,
        "track": detail.get("track"),
        "raceNumber": detail.get("raceNumber"),
        "segment": ("nar" if race_id.startswith("nar-") else "jra"),
        "oddsSource": stamp.get("oddsSource"),
        "oddsUpdatedAt": stamp.get("oddsUpdatedAt"),
        "winners": winners,
        "issuedTop1": issued_order[0] if issued_order else None,
        "engineTop1": engine_order[0] if engine_order else None,
        "issuedTop3Winner": bool(
            winners and any(w in issued_order[:3] for w in winners)),
        "engineTop3Winner": bool(
            winners and any(w in engine_order[:3] for w in winners)),
        "issued": _score_plan(issued_items, paymap),
        "counterfactual": _score_plan(counter_items, paymap),
    }
    return (row, True)


def _plan_totals(rows, key) -> dict:
    cost = sum(r[key]["cost"] for r in rows)
    returned = sum(r[key]["return"] for r in rows)
    by_kind: dict = {}
    for r in rows:
        for kind, b in r[key]["byKind"].items():
            agg = by_kind.setdefault(
                kind, {"bets": 0, "hits": 0, "cost": 0, "return": 0})
            for field in ("bets", "hits", "cost", "return"):
                agg[field] += b[field]
    for agg in by_kind.values():
        agg["roi"] = (round(agg["return"] / agg["cost"], 4)
                      if agg["cost"] else None)
    return {"cost": cost, "return": returned,
            "roi": (round(returned / cost, 4) if cost else None),
            "byKind": by_kind}


def _summary(rows, now: datetime) -> dict:
    return {
        "version": "odds-marks-shadow-v1",
        "cutoverDate": CUTOVER_DATE,
        "updatedAt": now.isoformat(),
        "races": len(rows),
        "dates": sorted({r["date"] for r in rows if r["date"]}),
        "issued": _plan_totals(rows, "issued"),
        "counterfactual": _plan_totals(rows, "counterfactual"),
        "top1Winner": {
            "issued": sum(1 for r in rows
                          if r["issuedTop1"] in r["winners"]),
            "engine": sum(1 for r in rows
                          if r["engineTop1"] in r["winners"])},
        "top3WinnerContainment": {
            "issued": sum(1 for r in rows if r["issuedTop3Winner"]),
            "engine": sum(1 for r in rows if r["engineTop3Winner"])},
    }


def main() -> int:
    now = datetime.now(JST)
    yesterday = (now - timedelta(days=1)).date().isoformat()
    processed = _load_state()
    rows = []
    if os.path.exists(ROWS_PATH):
        with open(ROWS_PATH, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    new_rows = []
    newly_processed = []
    if os.path.isdir(PACKS_RACE_DIR):
        for name in sorted(os.listdir(PACKS_RACE_DIR)):
            if not name.endswith(".json"):
                continue
            race_id = name[:-len(".json")]
            if race_id in processed:
                continue
            m = _DATE_RE.search(name)
            if not m or not (CUTOVER_DATE <= m.group(1) <= yesterday):
                continue
            pack = _load_json(os.path.join(PACKS_RACE_DIR, name))
            detail = (pack or {}).get("detail")
            if not isinstance(detail, dict):
                continue
            outcome = _race_row(detail)
            if outcome is None:
                continue  # result not settled yet: retry next night
            row, is_target = outcome
            newly_processed.append(race_id)
            if is_target and row is not None:
                new_rows.append(row)
                print(f"recorded {race_id}: issued "
                      f"{row['issued']['cost']}->{row['issued']['return']}"
                      f" / engine "
                      f"{row['counterfactual']['cost']}"
                      f"->{row['counterfactual']['return']}")
    if not newly_processed:
        print("ODDS_MARKS_SHADOW_UNCHANGED")
        return 0
    os.makedirs(LEDGER_DIR, exist_ok=True)
    if new_rows:
        with open(ROWS_PATH, "a", encoding="utf-8") as fh:
            for row in new_rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        rows.extend(new_rows)
    processed.update(newly_processed)
    with open(STATE_PATH, "w", encoding="utf-8") as fh:
        json.dump({"processedRaceIds": sorted(processed)}, fh,
                  ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(SUMMARY_PATH, "w", encoding="utf-8") as fh:
        json.dump(_summary(rows, now), fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(f"ODDS_MARKS_SHADOW_RECORDED races={len(new_rows)} "
          f"processed={len(newly_processed)} total={len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
