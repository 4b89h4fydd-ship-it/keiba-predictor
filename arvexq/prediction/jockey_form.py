"""Cumulative jockey form from the system's own results archive.

The results archive (rewrite/data/research/results/<date>.json,
written by scripts/arvexq_results_archive.py from settled results)
carries every finisher's jockey name and finish. A jockey's record
*as of* a race date is computed from the races dated strictly before
it only — the walk-forward discipline the odds-free lanes train
under — so a rate stamped for a date never sees that date's, or any
later, results. No collection is added: the archive is already
updated by the daily results lane, so the form stays current on its
own.

Debut detection for a settled race: a runner whose name appears in
no earlier archive race, whose first appearance is exactly this
race. (The 2026-12-03 debut-materials investigation verified this
matches the forward packs' "no past runs" judgement for NAR/JRA;
帯広 is the known exception — its packs cannot fetch past runs —
and stays out of scope for the debut paths built on this module.)

A start is a finisher with a recorded finish of 1 or better
(scratched / excluded runners carry no finish and never count).
Names are matched as written in the archive; a spelling the archive
has never seen simply has no form (None), never an estimate.
"""
from __future__ import annotations

import bisect
import glob
import json
import os
import re
from typing import Any

_REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
DEFAULT_RESULTS_DIR = os.path.join(_REPO_ROOT, "rewrite", "data",
                                   "research", "results")
_DATE_FILE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")

_CACHE: dict[str, "JockeyForm | None"] = {}


def results_dir() -> str:
    return os.environ.get("ARVEXQ_JOCKEY_FORM_DIR") \
        or DEFAULT_RESULTS_DIR


class JockeyForm:
    """Per-jockey cumulative (starts, wins) indexed by race date."""

    def __init__(self, path: str):
        # name -> (sorted riding dates, cumulative starts, cumulative wins)
        self._series: dict[str, tuple[list[str], list[int], list[int]]] = {}
        # race_id -> {horse_number: (horse name, jockey name)}
        self._races: dict[str, dict[int, tuple[str, str]]] = {}
        # horse name -> (first date, first race_id)
        self._first: dict[str, tuple[str, str]] = {}
        self._build(path)

    def _build(self, path: str) -> None:
        files = sorted(p for p in glob.glob(os.path.join(path, "*.json"))
                       if _DATE_FILE.match(os.path.basename(p)))
        cumulative: dict[str, list[int]] = {}
        for file_path in files:
            day = os.path.basename(file_path)[:-5]
            try:
                payload = json.load(open(file_path, encoding="utf-8"))
            except (OSError, ValueError):
                print("JOCKEY_FORM_SKIP_FILE", file_path)
                continue
            races = payload.get("races") if isinstance(payload, dict) \
                else None
            if not isinstance(races, dict):
                continue
            day_totals: dict[str, list[int]] = {}
            for race_id, race in races.items():
                if not isinstance(race, dict):
                    continue
                runners: dict[int, tuple[str, str]] = {}
                for fin in race.get("finishers") or []:
                    if not isinstance(fin, dict):
                        continue
                    name = str(fin.get("name") or "").strip()
                    jockey = str(fin.get("jockey") or "").strip()
                    try:
                        number = int(fin.get("horseNumber"))
                    except (TypeError, ValueError):
                        continue
                    if name:
                        runners[number] = (name, jockey)
                        if name not in self._first:
                            self._first[name] = (day, str(race_id))
                    finish = fin.get("finish")
                    if not jockey or not isinstance(finish, int) \
                            or isinstance(finish, bool) or finish < 1:
                        continue
                    totals = day_totals.setdefault(jockey, [0, 0])
                    totals[0] += 1
                    totals[1] += int(finish == 1)
                if runners:
                    self._races[str(race_id)] = runners
            for jockey, (starts, wins) in day_totals.items():
                cum = cumulative.setdefault(jockey, [0, 0])
                cum[0] += starts
                cum[1] += wins
                dates, starts_cum, wins_cum = self._series.setdefault(
                    jockey, ([], [], []))
                dates.append(day)
                starts_cum.append(cum[0])
                wins_cum.append(cum[1])

    # -- jockey record ------------------------------------------------

    def starts_wins(self, name: Any, before_date: Any) -> tuple[int, int]:
        """(starts, wins) over archive races dated before the date."""
        series = self._series.get(str(name or "").strip())
        if not series:
            return (0, 0)
        dates, starts_cum, wins_cum = series
        idx = bisect.bisect_left(dates, str(before_date or "")) - 1
        if idx < 0:
            return (0, 0)
        return (starts_cum[idx], wins_cum[idx])

    def win_rate(self, name: Any, before_date: Any) -> float | None:
        """Win rate strictly before the date; None with no prior start."""
        starts, wins = self.starts_wins(name, before_date)
        if starts <= 0:
            return None
        return wins / starts

    # -- settled-race lookups (training-side debut detection) ---------

    def race_runners(self, race_id: Any) -> dict[int, tuple[str, str]]:
        return self._races.get(str(race_id or ""), {})

    def debut_race_id(self, horse_name: Any) -> str | None:
        """The race of the horse's first archive appearance, if any."""
        first = self._first.get(str(horse_name or "").strip())
        return first[1] if first else None


def load(path: str | None = None) -> JockeyForm | None:
    """The shared JockeyForm for the results dir (None when absent).

    Cached per directory: the daily lanes load it once per process
    however many dates they score."""
    path = path or results_dir()
    key = os.path.abspath(path)
    if key not in _CACHE:
        _CACHE[key] = JockeyForm(path) if os.path.isdir(path) else None
    return _CACHE[key]
