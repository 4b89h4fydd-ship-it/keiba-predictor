#!/usr/bin/env python3
"""Candidate A/B daily tracking (research only — never feeds prediction).

User policy (2026-12-04): the engine may only correct odds-based win
probabilities for conditions whose mispricing is *verified*. Candidates
A and B are tracked daily, unused, until the 2026-12-09 interim check
and the 2026-12-20 final judgment (pass = win/place ROI around or above
100% in BOTH halves of the tracking window).

  A. Late-backed horses: final popularity at least 2 places better
     than the morning baseline popularity (combo checkpoint 0800 ->
     0900 -> 1200, else the earliest odds band snapshot).
  B. Layoff + weight gain: >= 60 days since the previous start AND
     body-weight change vs the previous start >= +10 kg.
  C. (added 2026-12-06, user approval) NAR-only composite of the
     rotation ("yari/yurazu") signals that measured real in the
     2026-12-06 user-flow trial (~/workspace/user-flow-trial), using
     the trial's exact NAR definitions. Three elements, recorded
     separately AND as the union composite "C":
       C1. "Tataki" group: >= 49 days since the previous start AND
           body-weight change >= +6 kg (the trial found this group
           wins MORE than usual in NAR, win rate 15.1% vs 8.2%).
       C2. Over-raced: >= 2 previous starts within the last 45 days
           (the trial's dense >= 2 flag; negative direction).
       C3. Surface switch turf -> dirt vs the previous start (the
           trial's surfSwitch, in NAR effectively a JRA->NAR
           transfer proxy; positive direction). The raw previous /
           current surfaces and the any-switch flag are stored on
           every C row so subsets can be rebuilt at judgment time.
     C is tracked forward only, from 2026-12-06, and is judged on
     2026-12-20 together with A/B (same pass conditions, applied to
     C's own halves 12-06..12-13 / 12-14..12-20), using both the
     trial's verification numbers and the forward tracking. C is
     NOT part of the 2026-12-09 interim check (no material yet).

Inputs (all read-only):
  - Static API day pack + race details (results, final odds/popularity,
    body-weight change, each horse's past-run dates).
  - rewrite/data/research/combo_odds/<date>.jsonl (if present)
  - rewrite/data/research/odds_bands/<date>.jsonl (if present)

Outputs:
  - rewrite/data/research/candidate_tracking/<date>.jsonl
      one row per qualifying horse (a horse can appear for A and B),
      plus a leading {"kind": "coverage", ...} row.
  - rewrite/data/research/candidate_tracking/summary.json
      cumulative aggregates over all tracked dates >= 2026-12-04,
      split into the fixed judgment windows (first: 12-04..12-11,
      second: 12-12..12-20) and overall.

Idempotent per date: re-running a date replaces that date's rows.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request

API_BASE = "https://4b89h4fydd-ship-it.github.io/keiba-predictor/api-static"
TRACKING_START = "2026-12-04"
WINDOW_FIRST = ("2026-12-04", "2026-12-11")
WINDOW_SECOND = ("2026-12-12", "2026-12-20")

# Candidate C (NAR only, forward tracking from 2026-12-06).
C_TRACKING_START = "2026-12-06"
C_WINDOW_FIRST = ("2026-12-06", "2026-12-13")
C_WINDOW_SECOND = ("2026-12-14", "2026-12-20")
C1_MIN_DAYS_SINCE = 49      # trial NAR tataki threshold (rest)
C1_MIN_WEIGHT_CHANGE = 6    # trial NAR tataki threshold (kg gained)
C2_WINDOW_DAYS = 45         # trial dense window
C2_MIN_STARTS = 2           # trial dense >= 2 flag

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESEARCH = os.path.join(REPO_ROOT, "rewrite", "data", "research")
OUT_DIR = os.path.join(RESEARCH, "candidate_tracking")


def fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "arvexq-candidate-tracking"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_jsonl(path: str):
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def baseline_popularity(date: str, race_id: str):
    """Morning popularity {horseNumber: rank} + source label, or (None, None)."""
    combo = load_jsonl(os.path.join(RESEARCH, "combo_odds", f"{date}.jsonl"))
    for label in ("0800", "0900", "1200"):
        for row in combo:
            if row.get("kind") == "checkpoint" and str(row.get("label")) == label \
                    and row.get("race") == race_id and row.get("winPopularity"):
                return {int(k): int(v) for k, v in row["winPopularity"].items()}, f"combo-{label}"
    bands = load_jsonl(os.path.join(RESEARCH, "odds_bands", f"{date}.jsonl"))
    race_bands = [r for r in bands if r.get("race") == race_id and r.get("popularity")]
    for band in (30, 10, 5, 2):
        for row in race_bands:
            if row.get("band") == band:
                return {int(k): int(v) for k, v in row["popularity"].items()}, f"band{band}"
    return None, None


def payout_for(payouts, ptype, horse_number):
    for p in payouts or []:
        if p.get("type") == ptype and str(p.get("combination")) == str(horse_number):
            try:
                return float(p.get("amount", 0)) / 100.0
            except (TypeError, ValueError):
                return 0.0
    return 0.0


def track_date(date: str):
    day = fetch_json(f"{API_BASE}/day/{date}.json")
    races = day.get("races") or []
    rows = []
    coverage = {
        "kind": "coverage", "date": date, "racesTotal": len(races),
        "racesWithResult": 0, "racesWithBaseline": 0,
        "qualifiersA": 0, "qualifiersB": 0,
        "qualifiersC": 0, "qualifiersC1": 0, "qualifiersC2": 0,
        "qualifiersC3": 0, "racesNar": 0,
        "generatedAt": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(),
    }
    target = dt.date.fromisoformat(date)
    for race in races:
        race_id = race.get("id")
        if not race_id:
            continue
        url = f"{API_BASE}/race/{urllib.parse.quote(race_id, safe='')}.json"
        try:
            detail = fetch_json(url).get("detail") or {}
        except Exception:
            continue
        result = detail.get("result") or {}
        finishers = result.get("finishers") or []
        if not finishers:
            continue
        coverage["racesWithResult"] += 1
        if race.get("circuit") == "地方":
            coverage["racesNar"] += 1
        payouts = result.get("payouts") or []
        field_size = len(finishers)
        place_cut = 3 if field_size >= 8 else 2
        implied = {}
        for f in finishers:
            try:
                odds = float(f.get("winOdds") or 0)
            except (TypeError, ValueError):
                odds = 0.0
            implied[f["horseNumber"]] = (1.0 / odds) if odds > 0 else 0.0
        implied_sum = sum(implied.values()) or 1.0

        horses = {h.get("horseNumber"): h for h in detail.get("horses") or []}
        base_pop, base_src = baseline_popularity(date, race_id)
        if base_pop:
            coverage["racesWithBaseline"] += 1

        for f in finishers:
            num = f.get("horseNumber")
            finish = f.get("finish")
            if finish is None:
                continue
            won = finish == 1
            placed = finish <= place_cut
            common = {
                "date": date, "race": race_id,
                "track": race.get("track"), "raceNumber": race.get("raceNumber"),
                "circuit": race.get("circuit"),
                "horseNumber": num, "name": f.get("name"),
                "finish": finish, "fieldSize": field_size,
                "finalOdds": f.get("winOdds"), "finalPopularity": f.get("popularity"),
                "won": won, "placed": placed,
                "expectedWin": implied.get(num, 0.0) / implied_sum,
                "expectedWinRaw": implied.get(num, 0.0),
                "winReturn": payout_for(payouts, "単勝", num) if won else 0.0,
                "placeReturn": payout_for(payouts, "複勝", num) if placed else 0.0,
            }
            # Candidate A: popularity improved by >= 2 vs the morning baseline.
            if base_pop and num in base_pop and f.get("popularity") is not None:
                if base_pop[num] - f["popularity"] >= 2:
                    row = dict(common)
                    row.update({
                        "kind": "qualifier", "candidate": "A",
                        "baselinePopularity": base_pop[num], "baselineSource": base_src,
                    })
                    rows.append(row)
                    coverage["qualifiersA"] += 1
            # Candidate B: >= 60 days since last start AND weight change >= +10.
            change = f.get("bodyWeightChange")
            horse = horses.get(num) or {}
            past_dates = []
            prev_surface = None
            latest_past = None
            for run in horse.get("allPastRuns") or []:
                dstr = (run or {}).get("date")
                if dstr:
                    try:
                        dprev = dt.date.fromisoformat(dstr)
                    except ValueError:
                        continue
                    if dprev < target:
                        past_dates.append(dprev)
                        if latest_past is None or dprev > latest_past:
                            latest_past = dprev
                            prev_surface = (run or {}).get("surface")
            days_since = (target - max(past_dates)).days if past_dates else None
            if days_since is not None and days_since >= 60 \
                    and change is not None and change >= 10:
                row = dict(common)
                row.update({
                    "kind": "qualifier", "candidate": "B",
                    "daysSinceLast": days_since, "bodyWeightChange": change,
                    "bodyWeight": f.get("bodyWeight"),
                })
                rows.append(row)
                coverage["qualifiersB"] += 1
            # Candidate C (NAR only, forward from C_TRACKING_START):
            # rotation composite. Each element gets its own row and
            # the union gets a "C" row, so the 2026-12-20 judgment can
            # tell which elements survived.
            if date >= C_TRACKING_START and race.get("circuit") == "地方":
                starts_45 = sum(1 for d in past_dates
                                if (target - d).days <= C2_WINDOW_DAYS)
                surface_today = race.get("surface")
                surf_switch_any = (
                    prev_surface is not None and surface_today is not None
                    and prev_surface != surface_today)
                elements = []
                if days_since is not None \
                        and days_since >= C1_MIN_DAYS_SINCE \
                        and change is not None \
                        and change >= C1_MIN_WEIGHT_CHANGE:
                    elements.append("C1")
                if starts_45 >= C2_MIN_STARTS:
                    elements.append("C2")
                if prev_surface == "芝" and surface_today == "ダート":
                    elements.append("C3")
                if elements:
                    evidence = {
                        "daysSinceLast": days_since,
                        "bodyWeightChange": change,
                        "bodyWeight": f.get("bodyWeight"),
                        "startsInPrior45Days": starts_45,
                        "prevSurface": prev_surface,
                        "surface": surface_today,
                        "surfSwitchAny": surf_switch_any,
                    }
                    for el in elements:
                        row = dict(common)
                        row.update({"kind": "qualifier", "candidate": el})
                        row.update(evidence)
                        rows.append(row)
                        coverage[f"qualifiers{el}"] += 1
                    row = dict(common)
                    row.update({"kind": "qualifier", "candidate": "C",
                                "elements": elements})
                    row.update(evidence)
                    rows.append(row)
                    coverage["qualifiersC"] += 1
    return coverage, rows


def aggregate(rows):
    def agg(sub):
        n = len(sub)
        if n == 0:
            return {"n": 0, "wins": 0, "expectedWins": 0.0, "oe": None,
                    "oeRaw": None, "winROI": None, "placeROI": None}
        wins = sum(1 for r in sub if r["won"])
        exp = sum(r["expectedWin"] for r in sub)
        exp_raw = sum(r["expectedWinRaw"] for r in sub)
        return {
            "n": n, "wins": wins,
            "expectedWins": round(exp, 3),
            "oe": round(wins / exp, 3) if exp > 0 else None,
            "oeRaw": round(wins / exp_raw, 3) if exp_raw > 0 else None,
            "winROI": round(sum(r["winReturn"] for r in sub) / n, 3),
            "placeROI": round(sum(r["placeReturn"] for r in sub) / n, 3),
        }

    def in_window(r, window):
        return window[0] <= r["date"] <= window[1]

    cand_windows = {
        "A": (WINDOW_FIRST, WINDOW_SECOND),
        "B": (WINDOW_FIRST, WINDOW_SECOND),
        "C": (C_WINDOW_FIRST, C_WINDOW_SECOND),
        "C1": (C_WINDOW_FIRST, C_WINDOW_SECOND),
        "C2": (C_WINDOW_FIRST, C_WINDOW_SECOND),
        "C3": (C_WINDOW_FIRST, C_WINDOW_SECOND),
    }
    out = {}
    for cand, (w_first, w_second) in cand_windows.items():
        sub = [r for r in rows if r["candidate"] == cand]
        out[cand] = {
            "overall": agg(sub),
            "firstWindow": agg([r for r in sub if in_window(r, w_first)]),
            "secondWindow": agg([r for r in sub if in_window(r, w_second)]),
        }
    return out


def rebuild_summary():
    all_rows = []
    coverage = {}
    if os.path.isdir(OUT_DIR):
        for name in sorted(os.listdir(OUT_DIR)):
            if not name.endswith(".jsonl"):
                continue
            date = name[:-6]
            if date < TRACKING_START:
                continue
            for row in load_jsonl(os.path.join(OUT_DIR, name)):
                if row.get("kind") == "qualifier":
                    all_rows.append(row)
                elif row.get("kind") == "coverage":
                    coverage[date] = row
    summary = {
        "version": "arvexq-candidate-tracking-v2",
        "trackingStart": TRACKING_START,
        "windows": {"first": list(WINDOW_FIRST), "second": list(WINDOW_SECOND)},
        "judgment": "pass = win/place ROI around or above 1.0 in BOTH windows "
                    "(interim 2026-12-09, final 2026-12-20)",
        "candidateC": {
            "trackingStart": C_TRACKING_START,
            "circuit": "地方 (NAR only)",
            "windows": {"first": list(C_WINDOW_FIRST),
                        "second": list(C_WINDOW_SECOND)},
            "definition": {
                "C1": f"days since last start >= {C1_MIN_DAYS_SINCE} AND "
                      f"body-weight change >= +{C1_MIN_WEIGHT_CHANGE} kg",
                "C2": f">= {C2_MIN_STARTS} previous starts within "
                      f"{C2_WINDOW_DAYS} days",
                "C3": "previous start on 芝 -> today on ダート",
                "C": "union of C1/C2/C3 (elements listed on each row)",
            },
            "judgment": "final 2026-12-20 only (NOT in the 2026-12-09 "
                        "interim check: no material yet). Same pass "
                        "conditions as A/B applied to C's own halves, "
                        "judged on the user-flow trial verification "
                        "numbers plus forward tracking from 2026-12-06.",
        },
        "candidates": aggregate(all_rows),
        "coverage": coverage,
        "updatedAt": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(),
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (default: today JST)")
    args = ap.parse_args()
    date = args.date or dt.datetime.now(
        dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    coverage, rows = track_date(date)
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, f"{date}.jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(coverage, ensure_ascii=False) + "\n")
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = rebuild_summary()
    print(json.dumps({"coverage": coverage, "summary": summary["candidates"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
