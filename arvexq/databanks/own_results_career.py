"""Career start counts counted from our own results archive (JRA runners).

2026-12-11 (owner: 案A): db.netkeiba.com refuses the runners and jra.go.jp
refuses the app, so JRA runners had no date-bound start count.  The app has
archived every result since 2025-01-01 (rewrite/data/research/results/), and
results_coverage.json proves, date by date, that every race on netkeiba's
race lists is in the archive.

A horse cannot start before 1 January of the year it turns two, so for a
horse born in year B the whole career lies in [B+2-01-01, race date).  When
every date in that window is proven complete, the starts are exactly the
archive's rows for the horse.  Evidence is emitted only then, and only when:

* every finish-0 row carries a label telling a start (中止・失格) from a
  non-start (取消・除外);
* the horse appears at most once per date;
* every past run already known for the horse is in the archive.

Older horses (window before the archive) get nothing from this source.
"""
from __future__ import annotations

import glob
import json
import os
import re
import threading
from datetime import date as Date, timedelta
from typing import Any

from arvexq.ingest.full_career import date_key, merge_career

SOURCE = "own_results_ledger"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESEARCH = os.path.join(ROOT, "rewrite", "data", "research")
_NOT_STARTED = ("取", "除", "不")
_NON_FINISH = ("中", "失")

_lock = threading.Lock()
_state: dict[str, Any] = {}


def _load(research: str) -> dict[str, Any]:
    with _lock:
        if _state.get("root") == research:
            return _state
        runs: dict[str, list[dict[str, Any]]] = {}
        for path in sorted(glob.glob(os.path.join(research, "results", "*.json"))):
            try:
                data = json.load(open(path, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            day = date_key(data.get("date"))
            for rid, race in (data.get("races") or {}).items():
                fins = race.get("finishers") or []
                for f in fins:
                    name = str(f.get("name") or "").strip()
                    if not name:
                        continue
                    row = {"date": day, "raceId": rid, "track": race.get("track"),
                           "raceNumber": race.get("raceNumber"), "title": race.get("title"),
                           "fieldSize": len(fins)}
                    for k in ("distance", "surface", "condition", "weather"):
                        if race.get(k) not in (None, ""):
                            row[k] = race[k]
                    for k in ("finish", "finishLabel", "horseNumber", "frameNumber", "timeSeconds",
                              "cornerPositions", "winOdds", "popularity", "bodyWeight",
                              "bodyWeightChange", "marginText", "jockey", "carriedWeight"):
                        if f.get(k) not in (None, "", []):
                            row[k] = f[k]
                    if f.get("last3FSeconds") is not None:
                        row["last3f"] = row["last3fSeconds"] = f["last3FSeconds"]
                    runs.setdefault(name, []).append(row)
        try:
            cov = json.load(open(os.path.join(research, "results_coverage.json"), encoding="utf-8"))
            # A date counts as complete for this source (JRA runners)
            # when no JRA race of it is missing.  NAR gaps remain on
            # some dates (races called off for weather, 2026-12-11
            # check: 27 dates, all NAR); a JRA runner's start in such a
            # NAR race would already be among its known runs, which the
            # check below requires to be in the archive.
            days = {d for d, v in (cov.get("days") or {}).items()
                    if isinstance(v, dict) and isinstance(v.get("expected"), list)
                    and not any(str(m).startswith("jra-") for m in (v.get("missing") or []))}
        except (OSError, ValueError, AttributeError):
            days = set()
        _state.clear()
        _state.update({"root": research, "runs": runs, "complete": days})
        return _state


def _window_complete(complete: set[str], start: Date, end: Date) -> bool:
    day = start
    while day < end:
        if day.isoformat() not in complete:
            return False
        day += timedelta(days=1)
    return True


def _birth_year(horse: dict[str, Any], cutoff: str) -> int | None:
    m = re.search(r"\d+", str(horse.get("age") or ""))
    if not m or not cutoff:
        return None
    age = int(m.group())
    return int(cutoff[:4]) - age if 2 <= age <= 20 else None


def _kind(row: dict[str, Any]) -> str:
    fin = row.get("finish")
    if isinstance(fin, int) and fin > 0:
        return "finished"
    label = str(row.get("finishLabel") or "").strip()
    if label.startswith(_NOT_STARTED):
        return "not-started"
    if label.startswith(_NON_FINISH):
        return "non-finish"
    return "unknown"


def fetch_ledger_career(horse: dict[str, Any], race: dict[str, Any], limit: int = 1000,
                        research: str = RESEARCH) -> dict[str, Any]:
    name = str(horse.get("name") or horse.get("horseName") or "").strip()
    cutoff = date_key(race.get("date") or race.get("raceDate"))
    born = _birth_year(horse, cutoff)
    if not name or not cutoff or born is None:
        return {}
    start, end = Date(born + 2, 1, 1), Date.fromisoformat(cutoff)
    state = _load(research)
    if not _window_complete(state["complete"], start, end):
        return {}
    rows = [r for r in state["runs"].get(name, []) if start.isoformat() <= r["date"] < cutoff]
    kinds = [(r, _kind(r)) for r in rows]
    if any(k == "unknown" for _, k in kinds):
        return {}
    if len({r["date"] for r in rows}) != len(rows):
        return {}   # two rows on one date: a namesake or a duplicate
    starts = sorted(r["date"] for r, k in kinds if k != "not-started")
    listed = {r["date"] for r in rows}
    known = {r["date"] for r in merge_career(horse.get("allPastRuns"), horse.get("recentRaces"), cutoff)}
    if not known <= listed:
        return {}
    evidence = {
        "starts": len(starts), "asOfRaceDate": cutoff, "startDates": starts,
        "nonFinishStarts": sum(k == "non-finish" for _, k in kinds),
        "source": SOURCE, "basis": "archive-covers-whole-career",
        "windowStart": start.isoformat(), "listedStarts": len(starts),
        "sourceTotalStarts": len(starts),
    }
    out: dict[str, Any] = {"careerStartEvidence": evidence}
    past = []
    for r, k in kinds:
        if k == "not-started":
            past.append({"date": r["date"], "scratched": True,
                         "resultStatus": r.get("finishLabel"), "source": "own results archive"})
            continue
        run = {key: v for key, v in r.items() if key not in ("finishLabel",)}
        if k == "non-finish":
            run["finish"] = 0
            run["resultStatus"] = r.get("finishLabel")
        run["source"] = "own results archive"
        past.append(run)
    past.sort(key=lambda x: x["date"], reverse=True)
    if past:
        out["allPastRuns"] = past[:max(1, int(limit or 1000))]
        out["recentRaces"] = [p for p in past if not p.get("scratched")][:5]
    return out
