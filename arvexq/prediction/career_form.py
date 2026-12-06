"""Cumulative jockey / trainer career form from the results archive.

The odds-free lanes' feature contract (oddsfree_nar.nar_feat_raw)
reads four career cells per runner — jock_starts / jock_top3 and
trainer_starts / trainer_wins — but the forward packs carry only
the rider's and trainer's names, never their totals, so the day
record builders left the cells permanently absent and the model
trained and served with them missing. This module is the missing
source: the same results archive jockey_form reads
(rewrite/data/research/results/<date>.json), indexed as cumulative
per-person series.

Walk-forward discipline, identical to jockey_form: a total stamped
for a race date is computed from the races dated strictly before
it only, so a record never sees its own date's, or any later,
results. No collection is added: the archive is already updated by
the daily results lane, so the form stays current on its own.

Name matching: jockeys are matched as written (the packs and the
archive spell them the same way). Archive trainer strings carry an
affiliation prefix ("大井 小野寺晋", "岩手 木村暁") while the packs
carry the bare name, so trainer series are keyed by the bare name
(the last whitespace-separated token) on both sides. A name the
archive has never seen simply has no form ((0, 0)), never an
estimate. A start is a finisher with a recorded finish of 1 or
better (scratched / excluded runners carry no finish and never
count).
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

_CACHE: dict[str, "CareerForm | None"] = {}


def results_dir() -> str:
    return os.environ.get("ARVEXQ_CAREER_FORM_DIR") \
        or DEFAULT_RESULTS_DIR


def bare_trainer_name(name: Any) -> str:
    """The bare trainer name: the archive's affiliation-prefixed
    spelling ("大井 小野寺晋") and the packs' bare spelling key the
    same series."""
    parts = str(name or "").split()
    return parts[-1] if parts else ""


class CareerForm:
    """Per-jockey (starts, top3) and per-trainer (starts, wins)
    cumulative series indexed by race date."""

    def __init__(self, path: str):
        # name -> (sorted dates, cumulative first counts,
        #          cumulative second counts)
        self._jockey: dict[str, tuple[list[str], list[int],
                                      list[int]]] = {}
        self._trainer: dict[str, tuple[list[str], list[int],
                                       list[int]]] = {}
        self._build(path)

    def _build(self, path: str) -> None:
        files = sorted(p for p in glob.glob(os.path.join(path, "*.json"))
                       if _DATE_FILE.match(os.path.basename(p)))
        cumulative: dict[str, dict[str, list[int]]] = {
            "jockey": {}, "trainer": {}}
        for file_path in files:
            day = os.path.basename(file_path)[:-5]
            try:
                payload = json.load(open(file_path, encoding="utf-8"))
            except (OSError, ValueError):
                print("CAREER_FORM_SKIP_FILE", file_path)
                continue
            races = payload.get("races") if isinstance(payload, dict) \
                else None
            if not isinstance(races, dict):
                continue
            day_totals: dict[str, dict[str, list[int]]] = {
                "jockey": {}, "trainer": {}}
            for race in races.values():
                if not isinstance(race, dict):
                    continue
                for fin in race.get("finishers") or []:
                    if not isinstance(fin, dict):
                        continue
                    finish = fin.get("finish")
                    if not isinstance(finish, int) \
                            or isinstance(finish, bool) or finish < 1:
                        continue
                    jockey = str(fin.get("jockey") or "").strip()
                    if jockey:
                        totals = day_totals["jockey"].setdefault(
                            jockey, [0, 0])
                        totals[0] += 1
                        totals[1] += int(finish <= 3)
                    trainer = bare_trainer_name(fin.get("trainer"))
                    if trainer:
                        totals = day_totals["trainer"].setdefault(
                            trainer, [0, 0])
                        totals[0] += 1
                        totals[1] += int(finish == 1)
            for kind, series in (("jockey", self._jockey),
                                 ("trainer", self._trainer)):
                for name, (first, second) in day_totals[kind].items():
                    cum = cumulative[kind].setdefault(name, [0, 0])
                    cum[0] += first
                    cum[1] += second
                    dates, firsts, seconds = series.setdefault(
                        name, ([], [], []))
                    dates.append(day)
                    firsts.append(cum[0])
                    seconds.append(cum[1])

    # -- lookups ---------------------------------------------------

    @staticmethod
    def _as_of(series, name, before_date):
        entry = series.get(name)
        if not entry:
            return (0, 0)
        dates, firsts, seconds = entry
        idx = bisect.bisect_left(dates, str(before_date or "")) - 1
        if idx < 0:
            return (0, 0)
        return (firsts[idx], seconds[idx])

    def jockey_starts_top3(self, name: Any,
                           before_date: Any) -> tuple[int, int]:
        """(starts, top-3 finishes) over archive races dated before
        the date; (0, 0) for a rider the archive has never seen."""
        return self._as_of(self._jockey,
                           str(name or "").strip(), before_date)

    def trainer_starts_wins(self, name: Any,
                            before_date: Any) -> tuple[int, int]:
        """(starts, wins) over archive races dated before the date;
        (0, 0) for a trainer the archive has never seen. The name
        may be given bare (the packs' spelling) or affiliation-
        prefixed (the archive's); both key the same series."""
        return self._as_of(self._trainer, bare_trainer_name(name),
                           before_date)


def load(path: str | None = None) -> CareerForm | None:
    """The shared CareerForm for the results dir (None when absent).

    Cached per directory: the daily lanes load it once per process
    however many dates they score."""
    path = path or results_dir()
    key = os.path.abspath(path)
    if key not in _CACHE:
        _CACHE[key] = CareerForm(path) if os.path.isdir(path) else None
    return _CACHE[key]
