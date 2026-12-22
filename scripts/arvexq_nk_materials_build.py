#!/usr/bin/env python3
"""Build one date's production nk-materials file from the forward
collection outputs.

The publish lane (scripts/arvexq_rewrite_publish.py) reads
``rewrite/data/nk_materials/<date>.json`` — the transport that
carries the collected netkeiba materials into GitHub Actions,
in the same style as the v8 extras. This builder is the
normaliser between the collection side and that file; its inputs:

  --speed-index       speed-index.json from the forward
                      collection (per netkeiba race_id, per horse:
                      nk_best / nk_avg5 / nk_dist / nk_course /
                      nk_recent — the speed page's full columns)
  --course-analysis   course-analysis.json (per netkeiba race_id:
                      the course-analysis tables as collected)
  --targets           course-analysis-targets.json (the netkeiba
                      race_id <-> ARVEXQ race_id mapping)
  --circuit           optional circuit filter for per-circuit
                      builds (jra / nar)
  --race-details-dir  (optional, v2) a directory of per-race
                      detail JSONs named <arvexq_race_id>.json in
                      the production API's shape (either the full
                      response with a "detail" object or the detail
                      itself). Supplies each runner's past runs,
                      from which bestTime and headToHead are
                      computed with exactly the data-analysis
                      tab's definitions (see below).
  --horse-profiles    (optional, v2) the date's horse-profiles
                      JSON (arvexq-horse-profiles-v1: per netkeiba
                      horse_id: name / sire / dam / damSire /
                      siblings). Joined to runners by name (names
                      are unique within a date; a collision drops
                      the join rather than guessing).
  --newspaper         (optional, v2) per-horse newspaper marks in
                      the shape {"races": {<netkeiba race_id>:
                      {"horses": {<number>: <verbatim entry>}}}};
                      entries are carried through untouched as the
                      horse's "press" field.
  --pace-forecast     (optional, v4) the forward collection's
                      pace-forecast.json (arvexq-pace-forecast-v1:
                      per netkeiba race_id: "pace" label (H/M/S)
                      and "positions" — the AI pace forecast's
                      start / corner3 / corner4 group diagrams,
                      each a list of groups of horse numbers from
                      the forecast front to the back). Converted
                      per horse to forecast position rank (1 =
                      forecast front) and percentile (rank /
                      field size) per phase, carried as the
                      horse's "pace" field; the race's label is
                      carried as the entry's "paceLabel". From
                      2026-11-26 (builder v13) the entry's
                      "horses_extra" block (the collection's
                      A-2 addition) is read too: each horse's
                      running-style classification and
                      straight-stretch rating are carried as
                      the horse's "styleClass" / "stretch"
                      fields for the adapter's v15 style terms.
                      One race's diagram saved under
                      "positions_groups" (grouped instead of
                      flattened) is accepted as the same
                      positions input.
  --nk-judgements     (optional, v6) per-horse netkeiba
                      judgements in the shape {"races":
                      {<netkeiba race_id>: {"horses":
                      {<number>: {"nkFormDev": <number>,
                      "nkAiScore": <number>}}}}}; the two values
                      are carried verbatim per horse as the
                      "nkFormDev" / "nkAiScore" fields. The
                      nkFormDev half is produced by
                      scripts/arvexq_nk_page_collect.py
                      --barometer (the JRA 調子偏差値 page;
                      2026-11-21 fix2). nkAiScore remains
                      unproduced: its source (the AI総合スコア
                      page) is gated behind netkeiba's Master
                      course, outside the current plan.
  --stable-comments   (optional, 2026-11-21 fix2) per-horse stable
                      comments (厩舎コメント), the shape
                      scripts/arvexq_nk_page_collect.py writes:
                      {"races": {<netkeiba race_id>: {"horses":
                      {<number>: {"comment": text}},
                      "published": bool}}}. A race with
                      "published": false has no comments in the
                      source (掲載は新馬戦・特別レースのみ) — the
                      correct state, recorded as no comment, never
                      as a failure. The builder joins them by
                      (race, horse number) into each horse's
                      "comment_text" (the integrated evaluation's
                      comment input) and carries the text verbatim
                      as "stableComment". A newspaper short comment
                      (短評) saved in the press entry fills
                      comment_text only where no stable comment
                      exists. The press entry's 調教評価 letter is
                      also extracted into "grade" (the integrated
                      evaluation's grade input, until now never
                      populated by any build) and a saved press
                      "rating" into "pressRating".
  --odds              (optional, v6) per-horse odds snapshots.
                      May be given more than once (2026-11-21
                      fix2): the files are successive snapshots
                      in argument order, and _normalise_odds_
                      snapshots merges them — the FIRST actual
                      win line becomes publishWin and the LAST
                      becomes finalWin, so the odds-drift term
                      finally has its two points (前夜保存→朝に
                      比較). A single snapshot behaves exactly as
                      before (finalWin only). Provenance is kept:
                      forecast lines never become actual cells.
                      Two collected shapes are accepted (see
                      _normalise_odds_races): the dict shape
                      {"races": {<netkeiba race_id>: {"horses":
                      {<number>: {"publishWin": ..., "finalWin":
                      ..., "placeLow": ..., "placeHigh": ...}}}}
                      (the 2026-11-18 collection's shape, produced
                      from the actual odds pages), and the list
                      shape {"races": {<netkeiba race_id>:
                      {"kind": ..., "horses": [{"no": ...,
                      "win_odds": ..., "place_min": ...,
                      "place_max": ...}]}}} (the 2026-11-19
                      collection's shape). Provenance is never
                      blurred: a "forecast" race's win line is
                      netkeiba's published forecast odds and is
                      carried as "forecastWin" only — it is NOT
                      promoted to finalWin (the market's actual
                      odds), so the odds-movement terms keep
                      yesterday's definitions and simply stay
                      unlit on a forecast-only file.
  --horse-analysis    (optional, 2026-11-19) the forward
                      collection's per-horse data-analysis
                      judgements (horse-analysis.json:
                      {"races": {<netkeiba race_id>: {"horses":
                      {<number>: {"総合評価": <grade>, <section>:
                      {"判定": <mark>, ...}}}}}}). Only the
                      judgements are carried — the overall grade
                      and each section's 判定, verbatim, as the
                      horse's "horseAnalysis" block
                      ({"overall": ..., "sections": {<section>:
                      <mark>}}); the sections' inner tables
                      restate the course aggregates and the
                      horse's own past runs, which reach the
                      file through the other inputs already.
  --race-entries      (optional, 2026-11-23) per-horse race
                      entries in the shape {"races": {<netkeiba
                      race_id>: {"horses": {<number>: {"name":
                      ..., "jockey": ..., "trainer": ...}}}}}
                      — the entered horses' jockey / trainer
                      names as collected from the race's entry
                      (shutuba) page. Together with the course-
                      analysis persons FULL tables （得意な騎手 /
                      得意な調教師 carried in --course-analysis)
                      it supplies each horse's coursePersons
                      record by a name join, for the days the
                      per-horse course-persons rows were not
                      collected. A name that does not appear in
                      the course's table has no record there —
                      the horse simply carries no row, never an
                      estimated one. Race-details runners carry
                      the same names and are used the same way
                      when no entries file covers the race.
  --course-persons    (optional, 2026-11-19) the forward
                      collection's course-persons.json (the
                      course-analysis persons tables — 得意な
                      騎手・調教師・種牡馬 — as per-entered-horse
                      rows). Its sire rows are a FALLBACK source
                      for pedigree.sireCourse when the race's
                      course entry carries no full sire table
                      (得意な種牡馬): the row is the same
                      course's record for the horse's own sire,
                      collected per horse, so the conversion is
                      a reshape, never an estimate. The full
                      table's record wins whenever both exist.
                      The jockey / trainer rows are carried as
                      each horse's "coursePersons" block
                      ({"jockey": {...}, "trainer": {...}} —
                      the person's name and course record) for
                      the adapter's course-persons trial terms
                      (nk-materials-v10); same-shaped rows on
                      the course-analysis race entry itself are
                      read as a second source, with this file
                      winning on a duplicate.

Output format (version "nk-materials-v15"):

  {"version": "nk-materials-v15", "date": ..., "source": ...,
   "generatedAt": ...,
   "fieldCoverage": {<per-field horse counts over the file>},
   "zeroCoverage": [<names of the expected fields whose count
                    is 0 — the uncollected list, on the record
                    in the file itself and in the build log, so
                    a zero can never pass silently>],
   "zeroCoverageExplained": {<field: reason for the zeros whose
                    absence is positively established from the
                    build inputs — see _classify_zero_coverage>},
   "zeroCoverageUnexplained": [<zero fields with no established
                    reason: missing material. main() exits
                    non-zero when this is non-empty>],
   "races": {<arvexq_race_id>: {
       "netkeibaRaceId": <netkeiba race_id>,
       "paceLabel": <"H"|"M"|"S"|null>,
       "firstCornerMeters": <number|null>,
       "horses": {<horse number as str>: {
           "nk_best": int|null, "nk_avg5": int|null,
           "nk_dist": int|null, "nk_course": int|null,
           "nk_recent": [int|null, ...] | null,
           "nk_recent5": [int|null, ...] | null,
           "nk_best_src": {track, surface, distance, value} | null,
           "nk_best_context": {circuit ("jra"|"nar"), track,
                    identified (bool), runsAgo, finish,
                    marginSeconds} | null,
           "nkFormDev": number|null, "nkAiScore": number|null,
           "odds": {"publishWin": number|null,
                    "finalWin": number|null,
                    "placeLow": number|null,
                    "placeHigh": number|null,
                    "forecastWin": number (present only when
                    the collection carried netkeiba's forecast
                    win odds for the horse)} | null,
           "horseAnalysis": {"overall": <grade str>|null,
                    "sections": {<section>: <mark str>},
                    "scores": {<section>: number} (present only
                    when the collection carried the tab's numeric
                    section scores)} | null,
           "pace": {"start": {"rank": int, "pct": float},
                    "corner3": {...}, "corner4": {...}} | null,
           "styleClass": <"逃げ"|"先行"|"差し"|"追込"> | null,
           "stretch": <3|2|1> | null,
           "bestTime": {<the data-analysis tab's best-time pick:
               seconds, tier (1-4 in the tab's fallback order),
               track, surface, distance, date, finish,
               condition>} | null,
           "headToHead": {meetings, opponents, duels, ahead,
               aheadRate} | null,
           "pedigree": {sire, dam, damSire,
               "sireCourse": {starts, wins, top3, winRate} | null,
               "siblings": {count, wins} | null} | null,
           "press": <verbatim newspaper entry> | null}},
       "courseAnalysis": {<the collected course-analysis entry,
                           minus its arvexq_race_id echo>} | null}}}

Definitions (identical to the app's data-analysis tab, PR #564):

  bestTime — the runner's past runs are allPastRuns + recentRaces
  deduped on date|track|distance|raceId (first occurrence wins),
  restricted to runs with a positive timeSeconds; the pick is the
  fastest run in the first non-empty tier of (1) same track +
  same surface kind + same distance, (2) same track + same
  surface kind, (3) same surface kind anywhere, (4) any timed
  run. Surface kind: 芝… -> turf, ダ… -> dirt, else none.

  headToHead — two of today's runners met when their past runs
  share date + track + race number + distance (a run without a
  race number never joins; a key whose runs disagree on the race
  title is dropped as ambiguous). Per horse: meetings (shared
  races it ran in), opponents (distinct rivals met), duels
  (pairwise comparisons where both finishes are known), ahead
  (duels it finished in front), aheadRate = ahead / duels.

  pedigree.sireCourse — the horse's sire looked up in today's
  course-analysis sire table (得意な種牡馬, which is per venue +
  distance + surface): starts / wins / top-3 finishes and the
  win rate recomputed from those counts. A sire absent from the
  table has no course record — null, never estimated.
  The v3 label also marks the adjustment definition that
  consumes the file (the course-analysis tables feed the
  weighted course terms: NAR at its fit+calib-selected
  weights, JRA at the same weights as a trial; see
  rewrite/analysis/nk_materials.py). The v4 label adds the
  pace fields above: the AI pace forecast's per-horse
  positions feed the adapter's pace term — a TRIAL term,
  UNVALIDATED because no historical pace-forecast data
  exists to validate against (the diagrams are published
  only around race day). The v6 label adds the nkFormDev /
  nkAiScore / odds fields above (null until a collection
  supplies them) and the derived-speed coverage counts in
  fieldCoverage (speedSlope / speedDev / speedVol / speedSd /
  speedOverlap / speedFit / speedBias — how many horses the
  adapter's v6 speed-derived terms can stand on, computed
  with integrated_eval's own feature functions from the raw
  columns; the derivation itself stays inside integrate(), so
  no derived values are duplicated into this file). The v13
  label adds the styleClass / stretch fields above (from the
  pace-forecast entry's horses_extra block) and accepts a
  pace diagram saved under "positions_groups". The v14
  label adds the entry's firstCornerMeters: the standing
  course-geometry record's run to the first corner for the
  race's own (track, surface, distance), joined from
  rewrite/data/course_geometry.json (or the file named by
  --course-geometry); a course with no record carries null
  — never estimated. The
  publish lane's parser does not gate on the version string,
  so v1/v2/v3 files load the same (their horses simply carry
  no pace field).

Rules: values are carried verbatim from the collection (nulls
stay null — a "-" / 未 cell is missing material, never imputed);
a race present in the targets but missing from a collection file
keeps the other file's data with the missing side null/empty; a
race in NO input file is omitted. Nothing is estimated. The v1
fields (speed columns, courseAnalysis) are produced exactly as
before; the v2 fields are additive and null whenever their input
was not supplied or the value does not exist.

Usage:
  python3 scripts/arvexq_nk_materials_build.py --date 2026-11-17 \
      --speed-index <path> --course-analysis <path> \
      --targets <path> [--race-details-dir <dir>] \
      [--horse-profiles <path>] [--newspaper <path>] \
      [--pace-forecast <path>] [--course-geometry <path>] \
      [--out rewrite/data/nk_materials/2026-11-17.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rewrite.analysis.integrated_eval import (  # noqa: E402
    band_overlap_share, speed_aptitude_features,
    speed_trend_features)

SPEED_COLUMNS = ("nk_best", "nk_avg5", "nk_dist", "nk_course")
V2_HORSE_FIELDS = ("bestTime", "headToHead", "pedigree", "press")
V6_HORSE_FIELDS = ("nkFormDev", "nkAiScore", "odds")
ODDS_CELLS = ("publishWin", "finalWin", "placeLow", "placeHigh")
PACE_PHASES = ("start", "corner3", "corner4")


# ------------------------------------------------------------------
# Past-run helpers (mirroring the data-analysis tab's definitions)
# ------------------------------------------------------------------


def _nk_scratched(entries_races, nk_id, number) -> bool:
    """netkeiba's entry table marked this horse 取消/除外."""
    h = ((entries_races or {}).get(nk_id) or {}).get("horses") or {}
    e = h.get(str(number)) if isinstance(h, dict) else None
    return bool(isinstance(e, dict) and e.get("scratched"))

def _surface_kind(surface) -> str:
    s = str(surface or "")
    if s.startswith("芝"):
        return "turf"
    if s.startswith("ダ"):
        return "dirt"
    return ""


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _past_runs(horse: dict) -> list:
    """allPastRuns + recentRaces deduped on
    date|track|distance|raceId, first occurrence wins — the tab's
    pastRunsForDetail fallback merge."""
    seen: set = set()
    out: list = []
    runs = list(horse.get("allPastRuns") or []) + \
        list(horse.get("recentRaces") or [])
    for run in runs:
        if not isinstance(run, dict):
            continue
        key = (str(run.get("date") or ""), str(run.get("track") or ""),
               str(run.get("distance") or ""), str(run.get("raceId") or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(run)
    return out


JRA_TRACKS = {"札幌", "函館", "福島", "新潟", "東京", "中山",
              "中京", "京都", "阪神", "小倉"}


def _restore_recent_signs(values, avg5):
    """Sign restoration for the Past view's 近5走 series.

    The 近5走 cells are text ("東京芝1600 S -51 (-20)" loses its
    minus when only the digits are read), so the collected
    nk_recent5 holds magnitudes.  nk_avg5 is netkeiba's own mean
    of the same five runs; the sign assignment whose mean lands
    closest to it wins.  Returns None when even the best
    assignment is off by more than a point (the series is then
    unusable for locating a run)."""
    vals = []
    for v in values or []:
        n = _num(v)
        vals.append(abs(n) if n is not None else None)
    idx = [i for i, v in enumerate(vals) if v is not None]
    if not idx or avg5 is None:
        return None
    best = None
    for mask in range(1 << len(idx)):
        total = sum(vals[i] if (mask >> j) & 1 else -vals[i]
                    for j, i in enumerate(idx))
        err = abs(total / len(idx) - avg5)
        if best is None or err < best[0]:
            best = (err, mask)
    if best is None or best[0] > 1.0:
        return None
    out = list(vals)
    for j, i in enumerate(idx):
        out[i] = vals[i] if (best[1] >> j) & 1 else -vals[i]
    return out


def _margin_seconds(run):
    """着差 (seconds behind the winner) from a past run's
    marginText when it is a plain number; None otherwise
    (lengths text and 大差 are not converted — never estimated)."""
    mt = run.get("marginText") if isinstance(run, dict) else None
    if isinstance(mt, bool):
        return None
    if isinstance(mt, (int, float)):
        return float(mt)
    if isinstance(mt, str):
        try:
            return float(mt.strip())
        except ValueError:
            return None
    return None


def _best_context(speed: dict, runs: list):
    """The context of the race that produced this horse's
    nk_best (タイム指数の最高値）, as far as the collected
    material establishes it.

    The Past summary's best cell names the track itself
    (nk_best_src, captured by the collection), so the circuit
    is known even when the race is older than the recent-5
    window.  Inside the window the race is located by matching
    nk_best against the sign-restored recent series, aligned
    positionally from the newest past run; a candidate whose
    track contradicts the source cell is rejected rather than
    guessed.  Returns None when nothing is established."""
    if not isinstance(speed, dict):
        return None
    nk_best = _num(speed.get("nk_best"))
    if nk_best is None:
        return None
    src = speed.get("nk_best_src")
    if not isinstance(src, dict) or _num(src.get("value")) != nk_best:
        src = None
    src_track = src.get("track") if src else None
    series5 = speed.get("nk_recent5")
    series = None
    if isinstance(series5, list) \
            and any(v is not None for v in series5):
        series = _restore_recent_signs(
            series5, _num(speed.get("nk_avg5"))) or list(series5)
    elif isinstance(speed.get("nk_recent"), list):
        series = list(speed["nk_recent"])
    if series:
        ordered = sorted(
            (r for r in runs if isinstance(r, dict)),
            key=lambda r: str(r.get("date") or ""), reverse=True)
        for k in range(len(series)):
            v = _num(series[len(series) - 1 - k])
            if v is None or v != nk_best or k >= len(ordered):
                continue
            run = ordered[k]
            track = run.get("track")
            if src_track and track and track != src_track:
                continue
            track = track or src_track
            fin = _num(run.get("finish"))
            return {"circuit": "jra" if track in JRA_TRACKS
                    else "nar",
                    "track": track, "identified": True,
                    "runsAgo": k + 1,
                    "finish": int(fin) if fin is not None else None,
                    "marginSeconds": _margin_seconds(run)}
    if src_track:
        return {"circuit": "jra" if src_track in JRA_TRACKS
                else "nar",
                "track": src_track, "identified": False,
                "runsAgo": None, "finish": None,
                "marginSeconds": None}
    return None


def _best_time(detail: dict, runs: list):
    """The tab's bestTimePick: fastest timed run in the first
    non-empty fallback tier; the winning run's own conditions are
    recorded so a fallback time is never mistaken for a
    same-course one."""
    timed = [r for r in runs if (_num(r.get("timeSeconds")) or 0) > 0]
    if not timed:
        return None
    kind = _surface_kind(detail.get("surface"))
    track = detail.get("track")
    dist = _num(detail.get("distance")) or 0

    def _best(candidates):
        return min(candidates, key=lambda r: r["timeSeconds"])

    tiers = [
        [r for r in timed if track and r.get("track") == track
         and (not kind or _surface_kind(r.get("surface")) == kind)
         and dist and (_num(r.get("distance")) or 0) == dist],
        [r for r in timed if track and r.get("track") == track
         and (not kind or _surface_kind(r.get("surface")) == kind)],
        [r for r in timed
         if not kind or _surface_kind(r.get("surface")) == kind],
        timed,
    ]
    for tier_no, candidates in enumerate(tiers, start=1):
        if not candidates:
            continue
        picked = _best(candidates)
        finish = _num(picked.get("finish"))
        return {
            "seconds": picked["timeSeconds"],
            "tier": tier_no,
            "track": picked.get("track"),
            "surface": picked.get("surface"),
            "distance": _num(picked.get("distance")),
            "date": picked.get("date"),
            "finish": int(finish) if finish else None,
            "condition": picked.get("condition"),
        }
    return None


def _head_to_head(runners: list) -> dict:
    """Meetings among today's runners, keyed exactly as the tab's
    headToHeadSection keys them. Returns {horse number: aggregate}
    for horses that met at least one opponent."""
    by_key: dict = {}
    for number, runs in runners:
        seen: set = set()
        for run in runs:
            race_no = _num(run.get("raceNumber")) or 0
            if not run.get("date") or not run.get("track") or not race_no:
                continue
            key = (str(run["date"]), str(run["track"]), race_no,
                   _num(run.get("distance")) or 0)
            if key in seen:
                continue
            seen.add(key)
            by_key.setdefault(key, []).append((number, run))
    aggregates: dict = {}
    for entries in by_key.values():
        if len(entries) < 2:
            continue
        titles = {str(r.get("title")) for _, r in entries if r.get("title")}
        if len(titles) > 1:
            continue  # ambiguous key — dropped, never guessed
        for number, run in entries:
            agg = aggregates.setdefault(number, {
                "meetings": 0, "opponents": set(), "duels": 0, "ahead": 0})
            agg["meetings"] += 1
            my_finish = _num(run.get("finish")) or 0
            for other, other_run in entries:
                if other == number:
                    continue
                agg["opponents"].add(other)
                other_finish = _num(other_run.get("finish")) or 0
                if my_finish > 0 and other_finish > 0:
                    agg["duels"] += 1
                    if my_finish < other_finish:
                        agg["ahead"] += 1
    out: dict = {}
    for number, agg in aggregates.items():
        duels = agg["duels"]
        out[number] = {
            "meetings": agg["meetings"],
            "opponents": len(agg["opponents"]),
            "duels": duels,
            "ahead": agg["ahead"],
            "aheadRate": round(agg["ahead"] / duels, 4) if duels else None,
        }
    return out


# ------------------------------------------------------------------
# Pedigree
# ------------------------------------------------------------------

def _profiles_by_name(profiles) -> dict:
    """{horse name: profile}; a name carried by two profiles is
    dropped (ambiguous join) rather than guessed."""
    horses = (profiles or {}).get("horses")
    if not isinstance(horses, dict):
        return {}
    by_name: dict = {}
    ambiguous: set = set()
    for profile in horses.values():
        if not isinstance(profile, dict):
            continue
        name = profile.get("name")
        if not name:
            continue
        if name in by_name:
            ambiguous.add(name)
        by_name[name] = profile
    for name in ambiguous:
        by_name.pop(name, None)
    return by_name


def _int_cell(value):
    """A count cell: ints pass through, pure-digit strings are
    converted (the Kanazawa collection arrived as strings), and
    anything else is not a count."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _sire_course(course_entry, sire):
    """The sire's record in today's course-analysis sire table
    (per venue + distance + surface). None when the table or the
    sire is absent — no record exists, nothing is estimated."""
    if not isinstance(course_entry, dict) or not sire:
        return None
    table = course_entry.get("得意な種牡馬")
    if not isinstance(table, dict):
        return None
    for row in table.get("行") or []:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            continue
        if str(row[0]) != str(sire):
            continue
        first = _int_cell(row[1])
        second = _int_cell(row[2])
        third = _int_cell(row[3])
        starts = _int_cell(row[5])
        if first is None or starts is None or starts <= 0:
            return None
        top3 = first + (second or 0) + (third or 0)
        return {"starts": starts, "wins": first, "top3": top3,
                "winRate": round(first / starts, 4)}
    return None


def _person_table_index(course_entry, table_key) -> dict:
    """{person name: {"name", "starts", "wins", "top3",
    "winRate"}} from one course-analysis persons FULL table
    （得意な騎手 / 得意な調教師） of today's course. The rows
    carry the same column layout as the sire table (name,
    1st, 2nd, 3rd, others, starts, ...) that _sire_course
    reads. A row whose counts cannot be read is dropped,
    never repaired."""
    out: dict = {}
    if not isinstance(course_entry, dict):
        return out
    table = course_entry.get(table_key)
    if not isinstance(table, dict):
        return out
    for row in table.get("行") or []:
        if not isinstance(row, (list, tuple)):
            continue
        # Current race-page rows include rank and selection cells
        # before the person name; older flattened rows start with
        # the name itself.
        live_layout = (len(row) >= 8
                       and _int_cell(row[0]) is not None
                       and _int_cell(row[3]) is not None)
        name_idx, first_idx = ((2, 3) if live_layout else (0, 1))
        second_idx, third_idx = first_idx + 1, first_idx + 2
        starts_idx = first_idx + 4 if live_layout else 5
        if len(row) <= starts_idx:
            continue
        name = row[name_idx]
        if not isinstance(name, str) or not name:
            continue
        first = _int_cell(row[first_idx])
        second = _int_cell(row[second_idx])
        third = _int_cell(row[third_idx])
        starts = _int_cell(row[starts_idx])
        if first is None or starts is None or starts <= 0:
            continue
        out[name] = {"name": name, "starts": starts,
                     "wins": first,
                     "top3": first + (second or 0) + (third or 0),
                     "winRate": round(first / starts, 4)}
    return out


def _person_horse_table_index(course_entry, table_key) -> dict:
    """{entered horse name: person course record} from live
    course-analysis rows, whose final cell is the horse name."""
    out: dict = {}
    if not isinstance(course_entry, dict):
        return out
    table = course_entry.get(table_key)
    if not isinstance(table, dict):
        return out
    for row in table.get("行") or []:
        if not isinstance(row, (list, tuple)) or len(row) < 14:
            continue
        if _int_cell(row[0]) is None or _int_cell(row[3]) is None:
            continue
        name = row[2]
        horse_name = row[-1]
        if not isinstance(name, str) or not name \
                or not isinstance(horse_name, str) or not horse_name:
            continue
        first = _int_cell(row[3])
        second = _int_cell(row[4])
        third = _int_cell(row[5])
        starts = _int_cell(row[7])
        if first is None or starts is None or starts <= 0:
            continue
        out[horse_name] = {
            "name": name, "starts": starts, "wins": first,
            "top3": first + (second or 0) + (third or 0),
            "winRate": round(first / starts, 4)}
    return out


def _person_name(value, strip_affiliation: bool = False):
    """A person's name from an entry / runner cell, or None.
    Trainer cells on the race record carry the affiliation as
    a leading token ("栗東 加藤公", "美浦 上原佑", NAR yards
    the same way); the course tables key on the bare name, so
    for trainers the LAST whitespace-separated token is the
    name. Anything else passes through stripped — an unmatched
    name simply finds no table row, never a guessed one."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if strip_affiliation:
        parts = text.split()
        if len(parts) > 1:
            text = parts[-1]
    return text or None


def _pedigree(profile, course_entry):
    if not isinstance(profile, dict):
        return None
    siblings = profile.get("siblings")
    sibling_summary = None
    if isinstance(siblings, list):
        wins = sum(w for w in
                   (_int_cell(s.get("wins")) if isinstance(s, dict)
                    else None for s in siblings) if w is not None)
        sibling_summary = {"count": len(siblings), "wins": wins}
    return {
        "sire": profile.get("sire"),
        "dam": profile.get("dam"),
        "damSire": profile.get("damSire"),
        "sireCourse": _sire_course(course_entry, profile.get("sire")),
        "siblings": sibling_summary,
    }


# ------------------------------------------------------------------
# Pace forecast (v4)
# ------------------------------------------------------------------

def _pace_positions(pace_entry) -> tuple:
    """({horse number as str: {phase: {"rank", "pct"}}}, label)
    from one race's pace-forecast entry. Rank runs sequentially
    through the phase's groups from the forecast front (group
    order, then order within the group); pct = rank / field
    size, the field size being the phase's own horse count. A
    phase that is missing or malformed is simply absent; a
    horse absent from a phase carries no cell for it. Nothing
    is estimated — a group diagram that does not cover the
    field is carried as-is.

    Two collected shapes are accepted (2026-11-23): the build
    shape (positions keyed start / corner3 / corner4, each a
    list of groups, label under "pace") and the collection's
    raw shape (positions keyed start / c3 / c4, each a FLAT
    list of horse numbers in forecast order — every horse its
    own group — label under "pace_ai"). The collection cron
    names the raw file in its builder invocation, so accepting
    only the build shape silently zeroed the pace coverage
    whenever the conversion step was skipped; the conversion
    is a reshape of the same diagram, never an estimate."""
    if not isinstance(pace_entry, dict):
        return {}, None
    positions = pace_entry.get("positions")
    if not isinstance(positions, dict):
        # The 2026-11-26 collection saved one race's diagram
        # under "positions_groups" — the same group diagram,
        # grouped instead of flattened. Read it as the same
        # input (a reshape, never an estimate); "positions"
        # wins when both are present.
        positions = pace_entry.get("positions_groups")
    if not isinstance(positions, dict):
        return {}, None
    label = pace_entry.get("pace")
    if not isinstance(label, str):
        label = pace_entry.get("pace_ai")
    phase_keys = {"start": "start", "corner3": "corner3",
                  "corner4": "corner4", "c3": "corner3",
                  "c4": "corner4"}
    out: dict = {}
    for raw_key, phase in phase_keys.items():
        groups = positions.get(raw_key)
        if not isinstance(groups, list):
            continue
        flat: list = []
        for group in groups:
            if isinstance(group, int) and not isinstance(group, bool):
                flat.append(group)  # raw shape: flat order list
                continue
            if not isinstance(group, list):
                continue
            for number in group:
                if isinstance(number, int) and not isinstance(number, bool):
                    flat.append(number)
        if not flat:
            continue
        size = len(flat)
        for rank, number in enumerate(flat, start=1):
            out.setdefault(str(number), {})[phase] = {
                "rank": rank, "pct": round(rank / size, 4)}
    return out, (label if isinstance(label, str) else None)


# The pace page's old-style running-style classifications —
# the only labels the collection saves (2026-11-26).
_STYLE_CLASS_LABELS = ("逃げ", "先行", "差し", "追込")


def _pace_extra(pace_entry) -> dict:
    """{horse number as str: {"styleClass": str, "stretch": num}}
    from one race's pace-forecast "horses_extra" block (the
    collection's 2026-11-26 A-2 addition): the pace page's
    per-horse running-style classification （逃げ / 先行 /
    差し / 追込） and its straight-stretch rating (3 = 大きく
    伸びる, 2 = 伸びる, 1 = 少し伸びる). Each value is carried
    only when it reads cleanly — an unknown style label or an
    out-of-range stretch is dropped, never guessed; a horse
    with neither readable value carries no entry."""
    if not isinstance(pace_entry, dict):
        return {}
    extra = pace_entry.get("horses_extra")
    if not isinstance(extra, dict):
        return {}
    out: dict = {}
    for key, values in extra.items():
        if not isinstance(values, dict):
            continue
        cell: dict = {}
        style = values.get("style_class")
        if isinstance(style, str) \
                and style.strip() in _STYLE_CLASS_LABELS:
            cell["styleClass"] = style.strip()
        stretch = _num(values.get("stretch"))
        if stretch is not None and 1 <= stretch <= 3:
            cell["stretch"] = stretch
        if cell:
            out[str(key)] = cell
    return out


# ------------------------------------------------------------------
# Odds normalisation (2026-11-19: the second collected shape)
# ------------------------------------------------------------------

def _normalise_odds_races(odds) -> dict:
    """{netkeiba race_id: {horse number as str: odds cells}} from
    either collected odds shape (see the module docstring).

    The dict shape (2026-11-18) passes its four cells through
    verbatim. The list shape (2026-11-19) is converted by the
    race's own "kind" label, which is the collection's
    provenance statement:

      "actual"      the values are the market's actual odds as
                    read from the odds page: win_odds ->
                    finalWin, place_min / place_max -> placeLow
                    / placeHigh (exactly the cells the dict
                    shape carries from the same pages).
      "forecast"    the values are netkeiba's published
                    FORECAST odds: the win line is carried as
                    forecastWin under its own name and the place
                    range is not carried at all — none of it may
                    wear the actual-odds cells' names.
      "actual_zero" the odds page showed 0.0 for every horse
                    (not yet published): no data, nothing carried.
      anything else an unlabelled list is treated like
                    "forecast" — unknown provenance is never
                    promoted to actual odds.

    A win line of 0.0 is "not published", never an odds value,
    in every shape. Cells a race cannot supply stay absent, so
    the odds-movement features keep their definitions and a
    forecast-only file lights neither of them."""
    races = (odds.get("races") if isinstance(odds, dict)
             else None) or {}
    out: dict = {}
    for nk_id, entry in races.items():
        if not isinstance(entry, dict):
            continue
        raw = entry.get("horses")
        cells_by_number: dict = {}
        if isinstance(raw, dict):
            for key, values in raw.items():
                if not isinstance(values, dict):
                    continue
                cells = {c: _num(values.get(c)) for c in ODDS_CELLS}
                forecast = _num(values.get("forecastWin"))
                if forecast is not None:
                    cells["forecastWin"] = forecast
                if any(v is not None for v in cells.values()):
                    cells_by_number[str(key)] = cells
        elif isinstance(raw, list):
            kind = entry.get("kind")
            for row in raw:
                if not isinstance(row, dict):
                    continue
                number = row.get("no")
                if not isinstance(number, int) \
                        or isinstance(number, bool):
                    continue
                win = _num(row.get("win_odds"))
                if win is not None and win <= 0:
                    win = None  # 0.0 = not published, not odds
                cells: dict = {}
                if kind == "actual":
                    if win is not None:
                        cells["finalWin"] = win
                    low = _num(row.get("place_min"))
                    high = _num(row.get("place_max"))
                    if low is not None and low > 0:
                        cells["placeLow"] = low
                    if high is not None and high > 0:
                        cells["placeHigh"] = high
                elif kind == "actual_zero":
                    pass  # the page showed 0.0 throughout: no data
                else:
                    if win is not None:
                        cells["forecastWin"] = win
                if cells:
                    cells_by_number[str(number)] = cells
        if cells_by_number:
            out[str(nk_id)] = cells_by_number
    return out


def _normalise_odds_snapshots(odds) -> dict:
    """{netkeiba race_id: {number: odds cells}} from one odds
    payload (the legacy behaviour of _normalise_odds_races) or a
    LIST of payloads read as successive snapshots in order
    (2026-11-21 fix2, audit B4: the odds-drift term needs TWO
    actual-odds points and no collection ever wrote publishWin).

    Merge rule per horse, over the snapshots in order:
      - every snapshot's actual win line (a list-shape "actual"
        race's win_odds, or a dict shape's finalWin cell) is one
        observation; the LAST observation becomes finalWin and,
        when at least two observations exist, the FIRST becomes
        publishWin — the evening save compared against the
        morning save, exactly the two-stage snapshot the audit
        prescribed;
      - a dict shape's explicit publishWin cell is a sealed
        publish-time value and always wins over the derived one;
      - placeLow / placeHigh come from the last snapshot that
        carried them;
      - forecastWin is carried from the last snapshot that had
        one and is never promoted to an actual cell.
    A single snapshot therefore behaves exactly as the legacy
    normaliser did (finalWin only, no publishWin)."""
    if not isinstance(odds, list):
        return _normalise_odds_races(odds)
    merged: dict = {}
    for payload in odds:
        snap = _normalise_odds_races(payload)
        for nk_id, horses in snap.items():
            target = merged.setdefault(str(nk_id), {})
            for number, cells in horses.items():
                cur = target.setdefault(str(number), {})
                observations = cur.setdefault("_actualWins", [])
                if cells.get("finalWin") is not None:
                    observations.append(cells["finalWin"])
                if cells.get("publishWin") is not None \
                        and cur.get("publishWin") is None:
                    cur["publishWin"] = cells["publishWin"]
                for cell in ("placeLow", "placeHigh", "forecastWin"):
                    if cells.get(cell) is not None:
                        cur[cell] = cells[cell]
    for horses in merged.values():
        for cur in horses.values():
            observations = cur.pop("_actualWins", [])
            if observations:
                cur["finalWin"] = observations[-1]
                if cur.get("publishWin") is None \
                        and len(observations) >= 2:
                    cur["publishWin"] = observations[0]
    return merged


# ------------------------------------------------------------------
# Press comment / grade extraction (2026-11-21 fix2, audit B6/B7)
# ------------------------------------------------------------------

_CHOKYO_GRADE_RE = re.compile(r"([ABCD])\s*$")
_PRESS_COMMENT_KEYS = ("tanpyo", "short_comment", "comment")


def _press_grade(press) -> str | None:
    """The training-evaluation grade letter from a newspaper
    entry: an explicit "grade" the collection saved, else the
    trailing letter of the 調教評価 text ("好気配B" -> "B") the
    newspaper collection has always carried inside "chokyo".
    The letter set is the page's own (A-D); the integrated
    evaluation scores A/B/C and treats anything else as
    unscored — the builder carries the letter verbatim either
    way, never a mapped substitute."""
    if not isinstance(press, dict):
        return None
    grade = press.get("grade")
    if isinstance(grade, str) and grade.strip() in ("A", "B", "C", "D"):
        return grade.strip()
    chokyo = press.get("chokyo")
    if isinstance(chokyo, str):
        m = _CHOKYO_GRADE_RE.search(chokyo.strip())
        if m:
            return m.group(1)
    return None


def _press_comment(press) -> str | None:
    """The newspaper short comment (短評) from a press entry,
    under whichever key a collection saved it. None when the
    entry carries none (today's collections save none — the
    short comment lives in the premium newspaper view — so this
    lights up the moment a collection adds the key)."""
    if not isinstance(press, dict):
        return None
    for key in _PRESS_COMMENT_KEYS:
        text = press.get(key)
        if isinstance(text, str) and text.strip():
            return text.strip()
    return None


def _press_rating(press):
    """The newspaper rating (レーティング) from a press entry,
    numeric only, else None. Carried as the horse's pressRating;
    no integrated-evaluation term reads it yet — it is recorded
    in the materials file (and counted in fieldCoverage) so the
    collected value is on record, not silently dropped."""
    if not isinstance(press, dict):
        return None
    return _num(press.get("rating"))


# ------------------------------------------------------------------
# Horse analysis (each horse's data-analysis judgements, 2026-11-19)
# ------------------------------------------------------------------

def _horse_analysis_block(entry):
    """{"overall": grade|None, "sections": {section: mark},
    "scores": {section: number}} from one horse's collected
    horse-analysis entry: the overall grade (総合評価) and
    each section's judgement (判定), verbatim. A section is
    any dict-valued key carrying a 判定 — the section set is
    the page's, not a hardcoded list. The sections' inner
    tables are not carried (see the module docstring); the
    tab's numeric section score (the radar value) is carried
    as "scores" when the collection has it (2026-12-20: the
    original index reads the data-analysis numbers, not only
    the marks). "scores" is omitted when no section carries
    a readable score. None when the entry carries no readable
    judgement at all."""
    if not isinstance(entry, dict):
        return None
    overall = entry.get("総合評価")
    if not isinstance(overall, str) or not overall:
        overall = None
    sections: dict = {}
    scores: dict = {}
    for name, section in entry.items():
        if not isinstance(section, dict):
            continue
        mark = section.get("判定")
        if isinstance(mark, str) and mark:
            sections[name] = mark
        raw_score = section.get("score")
        score = _num(raw_score)
        if score is None and isinstance(raw_score, str):
            try:
                score = float(raw_score)
            except ValueError:
                score = None
        if score is not None:
            scores[name] = score
    if overall is None and not sections:
        return None
    block = {"overall": overall, "sections": sections}
    if scores:
        block["scores"] = scores
    return block


# ------------------------------------------------------------------
# Course persons (sire-row fallback for sireCourse; jockey /
# trainer rows for the course-persons terms, 2026-11-19)
# ------------------------------------------------------------------


def _person_record(row):
    """{"name", "starts", "wins", "top3", "winRate"} from one
    course-persons row — the page's counts (past-3-years window,
    as the page states) for that person at today's course, in
    the same counts the full persons tables carry. A row whose
    counts cannot be read is dropped, never repaired."""
    if not isinstance(row, dict):
        return None
    finishes = row.get("finishes")
    starts = _int_cell(row.get("starts"))
    if not isinstance(finishes, dict) \
            or starts is None or starts <= 0:
        return None
    first = _int_cell(finishes.get("1st"))
    second = _int_cell(finishes.get("2nd"))
    third = _int_cell(finishes.get("3rd"))
    if first is None:
        return None
    return {"name": row.get("name"), "starts": starts,
            "wins": first,
            "top3": first + (second or 0) + (third or 0),
            "winRate": round(first / starts, 4)}


def _persons_kind_index(course_persons, course_analysis, kind):
    """{(netkeiba race_id, horse number as str): record} for
    one persons kind ("jockeys" / "trainers") from the
    course-persons collection's per-horse rows. The
    course-analysis race entry's own same-shaped rows (a
    collection may store them there instead) are a second
    source; the dedicated course-persons file wins on a
    duplicate."""
    out: dict = {}
    for source in (course_analysis, course_persons):
        races = (source.get("races")
                 if isinstance(source, dict) else None)
        if not isinstance(races, dict):
            # course_analysis is keyed by race id directly.
            races = source if isinstance(source, dict) else {}
        for nk_id, entry in races.items():
            if not isinstance(entry, dict):
                continue
            for row in entry.get(kind) or []:
                if not isinstance(row, dict):
                    continue
                number = row.get("no")
                if not isinstance(number, int) \
                        or isinstance(number, bool):
                    continue
                record = _person_record(row)
                if record is not None:
                    out[(str(nk_id), str(number))] = record
    return out

def _persons_sire_index(course_persons) -> dict:
    """{(netkeiba race_id, horse number as str): {"sire": name,
    "sireCourse": {starts, wins, top3, winRate}}} from the
    course-persons collection's per-horse sire rows — each row
    is today's course's record (past-3-years window, as the
    page states) for that horse's own sire, in the same counts
    the full sire table （得意な種牡馬） carries. A row whose
    counts cannot be read is dropped, never repaired."""
    races = (course_persons.get("races")
             if isinstance(course_persons, dict) else None) or {}
    out: dict = {}
    for nk_id, entry in races.items():
        if not isinstance(entry, dict):
            continue
        for row in entry.get("sires") or []:
            if not isinstance(row, dict):
                continue
            number = row.get("no")
            finishes = row.get("finishes")
            starts = _int_cell(row.get("starts"))
            if not isinstance(number, int) \
                    or isinstance(number, bool):
                continue
            if not isinstance(finishes, dict) \
                    or starts is None or starts <= 0:
                continue
            first = _int_cell(finishes.get("1st"))
            second = _int_cell(finishes.get("2nd"))
            third = _int_cell(finishes.get("3rd"))
            if first is None:
                continue
            out[(str(nk_id), str(number))] = {
                "sire": row.get("name"),
                "sireCourse": {
                    "starts": starts, "wins": first,
                    "top3": first + (second or 0) + (third or 0),
                    "winRate": round(first / starts, 4)}}
    return out


def _analysis_sire_index(analysis_races) -> dict:
    """{(race id, horse number): sire and course counts} from the
    AplFreqSum sire rows. win_val is the source's 1st-2nd-3rd-other
    count tuple; malformed or empty tuples are not repaired."""
    out: dict = {}
    if not isinstance(analysis_races, dict):
        return out
    for race_id, entry in analysis_races.items():
        horses = (entry.get("horses")
                  if isinstance(entry, dict) else None)
        if not isinstance(horses, dict):
            continue
        for number, horse in horses.items():
            api = horse.get("api") if isinstance(horse, dict) else None
            sire = api.get("freq_sire") \
                if isinstance(api, dict) else None
            if not isinstance(sire, dict):
                continue
            match = re.fullmatch(
                r"\s*(\d+)\s*-\s*(\d+)\s*-\s*(\d+)\s*-\s*(\d+)\s*",
                str(sire.get("win_val") or ""))
            if match is None:
                continue
            first, second, third, other = (
                int(value) for value in match.groups())
            starts = first + second + third + other
            if starts <= 0:
                continue
            out[(str(race_id), str(number))] = {
                "sire": sire.get("sire_name"),
                "sireCourse": {
                    "starts": starts, "wins": first,
                    "top3": first + second + third,
                    "winRate": round(first / starts, 4)}}
    return out


# ------------------------------------------------------------------
# Derived-speed coverage (v6)
# ------------------------------------------------------------------

def _derived_coverage(race_horses: list) -> dict:
    """Per-field horse counts for the adapter's v6 speed-derived
    terms, computed with integrated_eval's own feature functions
    over the same sanitised inputs integrate() will see (the
    publish parser's _num view of the raw columns). The counts
    answer "how many horses can this term stand on" at build
    time; the derivation itself stays inside integrate()."""
    trends = []
    for h in race_horses:
        recent = h.get("nk_recent")
        recent = ([_num(v) for v in recent]
                  if isinstance(recent, list) else None)
        trends.append(speed_trend_features(
            recent, _num(h.get("nk_avg5")), _num(h.get("nk_best"))))
    apts = [speed_aptitude_features(
        _num(h.get("nk_dist")), _num(h.get("nk_course")),
        t["last"], _num(h.get("nk_avg5")))
        for h, t in zip(race_horses, trends)]
    overlap = band_overlap_share([
        (t["mean_recent"], t["sd"])
        if t["mean_recent"] is not None and t["sd"] is not None
        else None for t in trends])
    return {
        "speedSlope": sum(1 for t in trends if t["slope"] is not None),
        "speedDev": sum(1 for t in trends
                        if t["last_minus_avg5"] is not None),
        "speedVol": sum(1 for t in trends if t["vol"] is not None),
        "speedSd": sum(1 for t in trends if t["sd"] is not None),
        "speedOverlap": sum(1 for v in overlap if v is not None),
        "speedFit": sum(1 for a in apts if a["fit_edge"] is not None),
        "speedBias": sum(1 for a in apts
                         if a["course_minus_dist"] is not None),
    }


# ------------------------------------------------------------------
# Build
# ------------------------------------------------------------------

# ------------------------------------------------------------------
# Zero-coverage classification (2026-11-25, collection-circuit
# audit S4).  A zero is "explained" only when the reason is
# positively established from the build's own inputs — never
# assumed.  Everything else stays unexplained, and main() exits
# non-zero on any unexplained zero, so a whole missing material
# (2026-11-24: bestTime / headToHead / horseAnalysis / grade all 0
# and placed anyway) stops the placing procedure on a
# machine-readable signal instead of an agent reading stdout.
# ------------------------------------------------------------------

def _pro_index_races(payload) -> dict:
    """{netkeiba race id: {"maria": {number: value},
    "baba": {number: value}}} from the forward collection's
    pro-index file (the pro-forecast opinion pages' Maria
    index / track-aptitude index, yosoka_id 19 / 20).
    Accepts the wrapped shape ({"races": {...}}) and the
    flat shape the collectors save ({race_id: {...}});
    anything unreadable indexes nothing."""
    if not isinstance(payload, dict):
        return {}
    races = payload.get("races")
    if not isinstance(races, dict):
        races = payload
    out: dict = {}
    for race_id, entry in races.items():
        if not isinstance(entry, dict):
            continue
        cell: dict = {}
        for key in ("maria", "baba"):
            values = entry.get(key)
            if isinstance(values, dict):
                cell[key] = {str(n): _num(v)
                             for n, v in values.items()
                             if _num(v) is not None}
        publication = entry.get("publication")
        if isinstance(publication, dict):
            cell["publication"] = {
                key: value for key, value in publication.items()
                if key in ("maria", "baba")
                and value in ("published", "unpublished",
                              "collection_failed")}
        if cell:
            out[str(race_id)] = cell
    return out


def _classify_zero_coverage(zero_fields, *, jra_present,
                            odds_snapshots, stable_unpublished_only,
                            pace_supplied=True,
                            geometry_supplied=True,
                            pro_index_supplied=True,
                            pro_unpublished_fields=(),
                            best_src_supplied=True):
    explained: dict = {}
    unexplained: list = []
    # 2026-12-13 本人決定で廃止した3材料は、ゼロカバレッジを恒常
    # 説明として登録する（中央・地方とも未説明ゼロ＝ビルド失敗に
    # ならないようにする。再開時はこの登録を外す）。
    retired_reasons = {
        "mariaIndex": ("retired on 2026-12-13 by the owner's "
                       "decision: the Maria index is no longer "
                       "collected or materialised"),
        "pressRating": ("retired on 2026-12-13 by the owner's "
                        "decision: the newspaper rating is no "
                        "longer collected or materialised"),
        "nkFormDev": ("retired on 2026-12-13 by the owner's "
                      "decision: the form deviation value is no "
                      "longer collected or materialised"),
    }
    for field in zero_fields:
        reason = None
        if field in retired_reasons:
            reason = retired_reasons[field]
        elif field in ("styleClass", "stretch") and not pace_supplied:
            # The style / stretch values ride the pace-forecast
            # file's horses_extra block; a build given no pace
            # forecast has no source for them.
            reason = ("no pace forecast supplied to this build "
                      "(the style / stretch values ride the "
                      "pace-forecast file)")
        elif field in ("mariaIndex", "babaIndex") \
                and not pro_index_supplied:
            # The pro indices ride the forward collection's
            # pro-index file (the pro-forecast opinion
            # pages); a build given no such file has no
            # source for them.
            reason = ("no pro-index file supplied to this build "
                      "(the Maria / track-aptitude indices ride "
                      "the pro-forecast opinion pages)")
        elif field == "mariaIndex" \
                and "maria" in pro_unpublished_fields:
            reason = ("all target races explicitly recorded the "
                      "Maria opinion as unpublished")
        elif field == "babaIndex" \
                and "baba" in pro_unpublished_fields:
            reason = ("all target races explicitly recorded the "
                      "track-aptitude opinion as unpublished")
        elif field == "firstCorner" and not geometry_supplied:
            # The first-corner distances ride the standing
            # course-geometry records; a build given no
            # geometry file has no source for them.
            reason = ("no course-geometry file supplied to "
                      "this build (the first-corner distances "
                      "ride the standing course-geometry "
                      "records)")
        elif field == "nkBestContext" and "speed" in zero_fields:
            # No indices at all in this build: the context of a
            # best that does not exist cannot be recorded either.
            reason = ("no speed indices in this build, so no "
                      "nk_best context can be established")
        elif field == "nkBestContext" and not best_src_supplied:
            # Legacy speed inputs (a replayed collection from
            # before the source capture) name no best race; the
            # context then stands only on a best inside the
            # recent-5 window, which a whole day can miss.
            reason = ("speed inputs predate the nk_best source "
                      "capture (no nk_best_src in the "
                      "speed-index file) and no best race fell "
                      "inside a recent-5 window")
        elif field == "nkBestSrc" and "speed" not in zero_fields:
            # Speed indices reached the build, but no horse's
            # best carried its source. The count itself is the
            # on-the-record signal; the collection side stamps
            # the same count in the speed-index coverage.
            reason = ("speed indices are present but the speed "
                      "inputs carry no nk_best_src (the inputs "
                      "predate the nk_best source capture, or "
                      "the capture regressed)")
        elif field == "nkAiScore":
            # The AI総合スコア page is gated behind netkeiba's
            # Master course, outside the current plan; the field
            # is never produced (see the --nk-judgements note).
            reason = ("master-course-only source, outside the "
                      "current plan; never produced")
        elif field == "pressRating" and not jra_present:
            # The newspaper rating column exists only in JRA
            # papers; an all-NAR day has no rating to collect.
            reason = ("no JRA races in this build: NAR newspapers "
                      "carry no rating column")
        elif field in ("oddsDrift", "oddsWpGap", "oddsForecast") \
                and odds_snapshots == 0:
            reason = "no odds snapshot supplied to this build"
        elif field == "oddsDrift" and odds_snapshots == 1:
            reason = ("single odds snapshot: drift needs a first "
                      "and a last point")
        elif field == "stableComment" and stable_unpublished_only:
            reason = ("the source published no stable comments "
                      "for these races (published=false)")
        if reason:
            explained[field] = reason
        else:
            unexplained.append(field)
    return explained, unexplained


def _stable_unpublished_only(stable_races: dict, target_rows) -> bool:
    """True when every race this build covers recorded its stable
    comments as published=false.

    Judged over the build's own target races, not the whole
    stable-comments file: a day file also carries races outside
    a race_ids-restricted build, and their published comments
    must not turn a target race's legitimate absence into an
    unexplained zero (2026-12-01: 東京12R unpublished, while
    other 2026-11-30 JRA races in the file were published). A
    target race missing from the file is not explained.
    """
    if not stable_races:
        return False
    ids = [str(t.get("netkeiba_race_id") or "")
           for t in (target_rows or [])]
    ids = [i for i in ids if i]
    entries = ([stable_races.get(i) for i in ids] if ids
               else list(stable_races.values()))
    return bool(entries) and all(
        isinstance(e, dict) and e.get("published") is False
        for e in entries)


def _course_geometry_index(payload) -> dict:
    """{(track, surface, distance): firstCornerDistanceMeters}
    from the standing course-geometry records
    (rewrite/data/course_geometry.json) — the publish lane's
    own indexing rule (the first record per key wins; see
    scripts/arvexq_rewrite_publish.py,
    _load_course_geometry). An absent or unreadable payload
    indexes nothing: every race then carries null, and the
    build records the absence (see
    _classify_zero_coverage)."""
    records = payload.get("records") \
        if isinstance(payload, dict) else payload
    index: dict = {}
    if isinstance(records, list):
        for record in records:
            if not isinstance(record, dict):
                continue
            try:
                key = (str(record.get("track") or ""),
                       str(record.get("surface") or ""),
                       int(record.get("distance")))
            except (TypeError, ValueError):
                continue
            value = _num(record.get("firstCornerDistanceMeters"))
            if value is None or value <= 0:
                continue
            index.setdefault(key, value)
    return index


def build(date: str, speed_index: dict, course_analysis: dict,
          targets: dict, race_details: dict | None = None,
          horse_profiles: dict | None = None,
          newspaper: dict | None = None,
          pace_forecast: dict | None = None,
          nk_judgements: dict | None = None,
          odds: dict | list | None = None,
          horse_analysis: dict | None = None,
          course_persons: dict | None = None,
          stable_comments: dict | None = None,
          race_entries: dict | None = None,
          course_geometry: dict | None = None,
          pro_index: dict | None = None,
          circuit: str | None = None) -> dict:
    if circuit not in (None, "jra", "nar"):
        raise ValueError(f"unsupported circuit: {circuit}")
    speed_races = (speed_index.get("races")
                   if isinstance(speed_index, dict) else None) or {}
    profiles = _profiles_by_name(horse_profiles)
    press_races = (newspaper.get("races")
                   if isinstance(newspaper, dict) else None) or {}
    pace_races = (pace_forecast.get("races")
                  if isinstance(pace_forecast, dict) else None) or {}
    judgement_races = (nk_judgements.get("races")
                       if isinstance(nk_judgements, dict)
                       else None) or {}
    pro_races = _pro_index_races(pro_index)
    stable_races = (stable_comments.get("races")
                    if isinstance(stable_comments, dict)
                    else None) or {}
    odds_races = _normalise_odds_snapshots(odds)
    analysis_races = (horse_analysis.get("races")
                      if isinstance(horse_analysis, dict)
                      else None) or {}
    analysis_sires = _analysis_sire_index(analysis_races)
    persons_sires = _persons_sire_index(course_persons)
    persons_jockeys = _persons_kind_index(
        course_persons, course_analysis, "jockeys")
    persons_trainers = _persons_kind_index(
        course_persons, course_analysis, "trainers")
    entries_races = (race_entries.get("races")
                     if isinstance(race_entries, dict)
                     else None) or {}
    geometry_index = _course_geometry_index(course_geometry)
    races: dict = {}
    target_rows = targets.get("targets") or []
    if circuit is not None:
        prefix = f"{circuit}-"
        target_rows = [
            target for target in target_rows
            if str(target.get("arvexq_race_id") or "").startswith(prefix)
        ]
    for target in target_rows:
        nk_id = str(target.get("netkeiba_race_id") or "")
        aq_id = str(target.get("arvexq_race_id") or "")
        if not nk_id or not aq_id:
            continue
        speed_entry = speed_races.get(nk_id) or {}
        raw_horses = speed_entry.get("horses") or {}
        horses: dict = {}
        # The entered horses' names, by number — the roster the
        # details-independent joins below stand on (the speed
        # page and the newspaper both carry the name per number;
        # the speed entry wins, the press entry fills).
        names: dict = {}
        for key, values in raw_horses.items():
            if not isinstance(values, dict):
                continue
            horse = {col: values.get(col) for col in SPEED_COLUMNS}
            src_cell = values.get("nk_best_src")
            horse["nk_best_src"] = src_cell \
                if isinstance(src_cell, dict) else None
            if isinstance(values.get("name"), str) \
                    and values["name"].strip():
                names[str(key)] = values["name"].strip()
            # nk-materials-v8 (2026-11-19, user instruction: put ALL
            # of the collected data into the forecast): when the
            # collection carries the 5-run sequence (nk_recent5,
            # oldest -> newest, from the speed page's 近5走 view),
            # the derived-feature window widens to it — nk_recent
            # carries the 5-run sequence and nk_recent5 keeps the
            # provenance. Horses without it keep the 3-run sequence.
            # Weights are unchanged from v7; only the input window
            # of the speed-derived features (slope / vol / sd /
            # overlap) widens. Trial adoption, unvalidated (no
            # historical 5-run corpus exists to validate against).
            recent5 = values.get("nk_recent5")
            horse["nk_recent"] = (recent5 if recent5
                                  else values.get("nk_recent"))
            horse["nk_recent5"] = recent5
            horses[str(key)] = horse
        course = None
        raw_course = (course_analysis or {}).get(nk_id)
        if isinstance(raw_course, dict):
            course = {k: v for k, v in raw_course.items()
                      if k != "arvexq_race_id"}
        # --- v2 additions -------------------------------------
        detail = (race_details or {}).get(aq_id)
        press_horses = (press_races.get(nk_id) or {}).get("horses") or {}
        runners: list = []
        if isinstance(detail, dict):
            for runner in detail.get("horses") or []:
                if not isinstance(runner, dict):
                    continue
                number = runner.get("horseNumber")
                if not isinstance(number, int) or number <= 0:
                    continue
                if runner.get("scratched") or _nk_scratched(
                        entries_races, nk_id, number):
                    continue  # not a runner today (the tab agrees)
                runners.append((number, runner, _past_runs(runner)))
        h2h = _head_to_head([(n, runs) for n, _, runs in runners]) \
            if runners else {}
        for number, runner, runs in runners:
            horse = horses.setdefault(str(number), {
                col: None for col in SPEED_COLUMNS} | {"nk_recent": None})
            horse["nk_best_context"] = _best_context(horse, runs)
            horse["bestTime"] = _best_time(detail, runs)
            horse["headToHead"] = h2h.get(number)
            horse["pedigree"] = _pedigree(
                profiles.get(runner.get("name") or ""), course)
            press = press_horses.get(str(number))
            horse["press"] = press if isinstance(press, dict) else None
        # The entered horses' jockey / trainer names, by number
        # — from the race-entries collection when it covers the
        # race, else from the race-details runners. These names
        # drive the course-persons full-table join below.
        persons_by_number: dict = {}
        entries_horses = (entries_races.get(nk_id)
                          or {}).get("horses") or {}
        if isinstance(entries_horses, dict):
            for key, entry_e in entries_horses.items():
                if not isinstance(entry_e, dict):
                    continue
                persons_by_number[str(key)] = {
                    "name": (entry_e.get("name")
                             if isinstance(entry_e.get("name"), str)
                             else None),
                    "jockey": _person_name(entry_e.get("jockey")),
                    "trainer": _person_name(
                        entry_e.get("trainer"),
                        strip_affiliation=True),
                }
        for number, runner, _runs in runners:
            cell = persons_by_number.setdefault(
                str(number), {"jockey": None, "trainer": None})
            if cell["jockey"] is None:
                cell["jockey"] = _person_name(runner.get("jockey"))
            if cell["trainer"] is None:
                cell["trainer"] = _person_name(
                    runner.get("trainer"), strip_affiliation=True)
        # --- v4 addition: AI pace-forecast positions --------
        pace_by_number, pace_label = _pace_positions(
            pace_races.get(nk_id))
        for key, pace in pace_by_number.items():
            horse = horses.setdefault(key, {
                col: None for col in SPEED_COLUMNS} | {"nk_recent": None})
            horse["pace"] = pace
        # --- 2026-11-26 addition (builder v13): the pace
        # page's per-horse style classification and stretch
        # rating, carried from the same pace-forecast entry's
        # horses_extra block for the adapter's v15 style
        # terms. A horse the extra block does not cover simply
        # lacks the fields (uniform nulls below) — not
        # collected, never estimated.
        for key, cell in _pace_extra(pace_races.get(nk_id)).items():
            horse = horses.setdefault(key, {
                col: None for col in SPEED_COLUMNS} | {"nk_recent": None})
            if "styleClass" in cell:
                horse["styleClass"] = cell["styleClass"]
            if "stretch" in cell:
                horse["stretch"] = cell["stretch"]
        # --- 2026-11-27 addition: the pro-forecast indices
        # (Maria index / track-aptitude index) from the
        # forward collection's pro-index file, carried per
        # horse as mariaIndex / babaIndex for the adapter's
        # v18 pro-index terms. A horse the pro pages do not
        # list simply lacks the fields (uniform nulls
        # below) — not collected, never estimated.
        pro_cell = pro_races.get(nk_id) or {}
        for key, horse in horses.items():
            # 2026-12-13 本人決定: マリア指数は廃止し材料化を停止
            # する（現行本番のどこにも接続がない）。フィールドは
            # null のまま残し、ゼロカバレッジは恒常説明で処理する
            # （_classify_zero_coverage）。baba は対象外なので従来
            # どおり付与する。再開する場合は maria の付与を戻す。
            baba = (pro_cell.get("baba") or {}).get(key)
            if baba is not None:
                horse["babaIndex"] = baba
        # --- v6 additions: netkeiba judgements / odds -------
        # Carried verbatim (numbers only) when a collection
        # supplies them; no current collection does, so on
        # today's files every horse takes the uniform nulls
        # below and the adapter's armed terms stay inert. The
        # odds side reads the normalised map (either collected
        # shape — see _normalise_odds_races).
        judged = (judgement_races.get(nk_id) or {}).get("horses") or {}
        odds_horses = odds_races.get(nk_id) or {}
        for key, horse in horses.items():
            entry_j = judged.get(key)
            if isinstance(entry_j, dict):
                # 2026-12-13 本人決定: 調子偏差値（nkFormDev）は
                # 廃止し材料化を停止する。フィールドは null の
                # まま残し、入力が無くても生成は落ちず、欠け・
                # 欠陥のアラーム対象にもしない（ゼロカバレッジは
                # 恒常説明で処理する）。nkAiScore は従来どおり。
                # 再開する場合は nkFormDev の付与を戻す。
                horse["nkAiScore"] = _num(entry_j.get("nkAiScore"))
            entry_o = odds_horses.get(key)
            if isinstance(entry_o, dict):
                cells = {c: entry_o.get(c) for c in ODDS_CELLS}
                if entry_o.get("forecastWin") is not None:
                    cells["forecastWin"] = entry_o["forecastWin"]
                horse["odds"] = (cells if any(
                    v is not None for v in cells.values()) else None)
            # The newspaper marks join on (race, horse number)
            # alone — they never needed the race-details input.
            # Until v6 they were assigned only inside the
            # details runners loop above, so a build without
            # details (the 2026-11-18 collection run) silently
            # dropped every collected mark (press coverage 0
            # despite 279 marked horses on file). Assign here
            # for every horse the details loop did not reach.
            if horse.get("press") is None:
                entry_p = press_horses.get(key)
                horse["press"] = (entry_p
                                  if isinstance(entry_p, dict)
                                  else None)
            # --- 2026-11-21 fix2 (B6/B7): the comment / grade
            # inputs the integrated evaluation has always read
            # (comment_text at weight 0.25, grade at 0.20) but no
            # build ever populated — the adapter read them from
            # the horse block and the builder never wrote them,
            # so both terms were structurally dark on every race.
            press = horse.get("press")
            if isinstance(press, dict):
                grade = _press_grade(press)
                if grade is not None:
                    horse["grade"] = grade
                # 2026-12-13 本人決定: 新聞レーティング
                # （pressRating）は廃止し材料化を停止する（旧
                # アダプタ専用で現行本番に接続がない）。フィールド
                # は null のまま残し、ゼロカバレッジは恒常説明で
                # 処理する。grade・comment_text は別材料なので
                # 従来どおり。再開する場合は rating の付与を戻す。
                short = _press_comment(press)
                if short is not None:
                    horse["comment_text"] = short
            stable = (stable_races.get(nk_id)
                      or {}).get("horses") or {}
            entry_s = stable.get(key) \
                if isinstance(stable, dict) else None
            if isinstance(entry_s, dict):
                text = entry_s.get("comment")
                if isinstance(text, str) and text.strip():
                    horse["stableComment"] = text.strip()
                    # The stable's own words are the comment
                    # input's primary source; a newspaper short
                    # comment only fills a horse without one.
                    horse["comment_text"] = text.strip()
        # --- 2026-11-19: each horse's data-analysis judgements
        # Join on (race, horse number) like the pace positions:
        # the judgements never needed the race-details input.
        analysis_horses = (analysis_races.get(nk_id)
                           or {}).get("horses") or {}
        if isinstance(analysis_horses, dict):
            for key, entry_a in analysis_horses.items():
                block = _horse_analysis_block(entry_a)
                if block is None:
                    continue
                horse = horses.setdefault(str(key), {
                    col: None for col in SPEED_COLUMNS}
                    | {"nk_recent": None})
                horse["horseAnalysis"] = block
        # --- 2026-11-23: the details-independent pedigree join.
        # Until now the pedigree block was assigned ONLY inside
        # the race-details runners loop above, so a build with
        # no details input (2026-11-23: the API was down, no
        # details directory existed) produced pedigree = 0 and
        # sireCourse = 0 even though the date's horse profiles
        # (690 horses, sire / dam / siblings complete) and the
        # course-analysis sire table were both on file. The
        # roster does not need the details: the speed page and
        # the newspaper carry every entered horse's name by
        # number. Join profiles by that name, exactly as the
        # details loop did by the runner's name. This pass runs
        # after the pace loop has seeded every entered horse
        # into the roster (the maiden races have no speed
        # entries), and before the sire-row fallback below, so
        # the full table's record still wins.
        for key, horse in horses.items():
            if horse.get("pedigree") is not None:
                continue
            name = names.get(key)
            if name is None:
                press = press_horses.get(key)
                if isinstance(press, dict) \
                        and isinstance(press.get("name"), str) \
                        and press["name"].strip():
                    name = press["name"].strip()
            if name is None:
                continue
            pedigree = _pedigree(profiles.get(name), course)
            if pedigree is not None:
                horse["pedigree"] = pedigree
        # --- 2026-11-19: course-persons sire rows as the
        # sireCourse fallback. The full sire table's record
        # (already inside pedigree, from _pedigree) wins; a
        # persons row fills only a horse whose sireCourse is
        # still missing. A horse with no profile at all gains a
        # minimal pedigree block carrying the row's sire name
        # and record (the rest stays null — not collected).
        for key, horse in horses.items():
            record = persons_sires.get((nk_id, key))
            if record is None:
                continue
            pedigree = horse.get("pedigree")
            if isinstance(pedigree, dict):
                if pedigree.get("sireCourse") is not None:
                    continue
                pedigree = dict(pedigree)
                pedigree["sireCourse"] = record["sireCourse"]
                horse["pedigree"] = pedigree
            else:
                horse["pedigree"] = {
                    "sire": record["sire"], "dam": None,
                    "damSire": None,
                    "sireCourse": record["sireCourse"],
                    "siblings": None}
        # AplFreqSum also carries the sire's condition-specific
        # finish counts. Use these only when the full course table
        # and course-persons rows did not supply a record.
        for key, horse in horses.items():
            record = analysis_sires.get((nk_id, key))
            if record is None:
                continue
            pedigree = horse.get("pedigree")
            if isinstance(pedigree, dict):
                if pedigree.get("sireCourse") is not None:
                    continue
                pedigree = dict(pedigree)
                pedigree["sireCourse"] = record["sireCourse"]
                if not pedigree.get("sire") and record.get("sire"):
                    pedigree["sire"] = record["sire"]
                horse["pedigree"] = pedigree
            else:
                horse["pedigree"] = {
                    "sire": record.get("sire"), "dam": None,
                    "damSire": None,
                    "sireCourse": record["sireCourse"],
                    "siblings": None}
        # --- 2026-11-19: course persons — this race's jockey /
        # trainer and their records at today's course, carried
        # verbatim for the adapter's course-persons trial terms.
        # A horse with no collected row for a kind simply lacks
        # that kind (not collected, never estimated).
        # --- 2026-11-23: the course-persons full-table join.
        # The collected per-horse rows (above) win; a kind they
        # do not cover is filled from the course-analysis FULL
        # table （得意な騎手 / 得意な調教師） by the entered
        # horse's own jockey / trainer name. Until now the
        # builder carried only the per-horse rows, so a day
        # whose rows were not collected (2026-11-23: rows all
        # empty) produced courseJockey / courseTrainer = 0
        # even though the full tables were on file for every
        # course. The join is a reshape of the table's real
        # rows — a person absent from the table has no record
        # at this course and the horse carries none.
        jockey_table = _person_table_index(course, "得意な騎手")
        trainer_table = _person_table_index(course, "得意な調教師")
        jockey_horse_table = _person_horse_table_index(
            course, "得意な騎手")
        trainer_horse_table = _person_horse_table_index(
            course, "得意な調教師")
        for key, horse in horses.items():
            block: dict = {}
            jockey = persons_jockeys.get((nk_id, key))
            if jockey is not None:
                block["jockey"] = jockey
            trainer = persons_trainers.get((nk_id, key))
            if trainer is not None:
                block["trainer"] = trainer
            entry_names = persons_by_number.get(key) or {}
            if "jockey" not in block \
                    and entry_names.get("jockey") is not None:
                record = jockey_table.get(entry_names["jockey"])
                if record is not None:
                    block["jockey"] = record
            if "jockey" not in block:
                horse_name = names.get(key) or entry_names.get("name")
                record = jockey_horse_table.get(horse_name)
                if record is not None:
                    block["jockey"] = record
            if "trainer" not in block \
                    and entry_names.get("trainer") is not None:
                record = trainer_table.get(entry_names["trainer"])
                if record is not None:
                    block["trainer"] = record
            if "trainer" not in block:
                horse_name = names.get(key) or entry_names.get("name")
                record = trainer_horse_table.get(horse_name)
                if record is not None:
                    block["trainer"] = record
            if block:
                horse["coursePersons"] = block
        # Every horse carries every v2 field; a horse the detail
        # input did not cover (or a race with no detail input at
        # all) gets uniform nulls — not collected, never zero.
        for horse in horses.values():
            for field in V2_HORSE_FIELDS \
                    + ("pace", "horseAnalysis", "coursePersons") \
                    + V6_HORSE_FIELDS \
                    + ("grade", "comment_text", "stableComment",
                       "pressRating", "styleClass", "stretch",
                       "mariaIndex", "babaIndex"):
                horse.setdefault(field, None)
        if not horses and course is None:
            continue
        try:
            geometry_key = (str(target.get("track") or ""),
                            str(target.get("surface") or ""),
                            int(target.get("distance")))
        except (TypeError, ValueError):
            geometry_key = None
        first_corner = (geometry_index.get(geometry_key)
                        if geometry_key is not None else None)
        for key, entry_e in ((entries_races.get(nk_id) or {})
                             .get("horses") or {}).items():
            if isinstance(entry_e, dict) and entry_e.get("scratched") \
                    and isinstance(horses.get(str(key)), dict):
                horses[str(key)]["scratched"] = True
        races[aq_id] = {"netkeibaRaceId": nk_id, "horses": horses,
                        "courseAnalysis": course,
                        "paceLabel": pace_label,
                        "firstCornerMeters": first_corner}
    coverage: dict = {}
    all_horses = [h for r in races.values() for h in r["horses"].values()]
    coverage["horses"] = len(all_horses)
    coverage["speed"] = sum(1 for h in all_horses
                            if h.get("nk_avg5") is not None)
    # 2026-12-13 (builder v15): the nk_best context — how many
    # horses have the circuit of their best-index race on the
    # record (identified or not).
    coverage["nkBestContext"] = sum(
        1 for h in all_horses
        if isinstance(h.get("nk_best_context"), dict)
        and h["nk_best_context"].get("circuit"))
    # 2026-12-13: how many horses' speed inputs carried the
    # best-index source (nk_best_src) at all. Zero here while
    # speed indices are present means the context above could
    # stand only on the recent-5 window — the absence is named
    # in the coverage instead of passing silently (the first
    # v15 day was collected before the capture shipped, and
    # nobody could see that from the materials).
    coverage["nkBestSrc"] = sum(
        1 for h in all_horses
        if isinstance(h.get("nk_best_src"), dict))
    for field in V2_HORSE_FIELDS:
        coverage[field] = sum(1 for h in all_horses
                              if h.get(field) is not None)
    coverage["sireCourse"] = sum(
        1 for h in all_horses
        if isinstance(h.get("pedigree"), dict)
        and h["pedigree"].get("sireCourse") is not None)
    # 2026-11-23: the siblings block joins the counted fields —
    # it is carried inside pedigree and (from nk-materials-v14)
    # read by the adapter's siblings term, so its coverage is
    # on the record like every other expected field.
    coverage["siblings"] = sum(
        1 for h in all_horses
        if isinstance(h.get("pedigree"), dict)
        and isinstance(h["pedigree"].get("siblings"), dict))
    coverage["pace"] = sum(1 for h in all_horses
                           if h.get("pace") is not None)
    # 2026-11-26 (builder v13): the pace page's style /
    # stretch values, counted like every other expected field
    # so a missing extra block is an on-the-record zero.
    coverage["styleClass"] = sum(1 for h in all_horses
                                 if h.get("styleClass") is not None)
    coverage["stretch"] = sum(1 for h in all_horses
                              if h.get("stretch") is not None)
    # 2026-11-27: the pro-forecast indices, counted like
    # every other expected field so a missing pro-index
    # file is an on-the-record zero.
    coverage["mariaIndex"] = sum(1 for h in all_horses
                                 if h.get("mariaIndex") is not None)
    coverage["babaIndex"] = sum(1 for h in all_horses
                                if h.get("babaIndex") is not None)
    # 2026-11-26 (builder v14): the first-corner distance is
    # a race-level value; the count is the horses of the
    # races that carry one — the horses the adapter's
    # first_corner term can stand on.
    coverage["firstCorner"] = sum(
        len(r["horses"]) for r in races.values()
        if r.get("firstCornerMeters") is not None)
    # v6: the judgements / odds fields (0 until a collection
    # supplies them) and the derived-speed coverage, summed
    # race by race (the overlap feature is a race-level
    # computation, so it cannot be counted horse by horse).
    coverage["nkFormDev"] = sum(1 for h in all_horses
                                if h.get("nkFormDev") is not None)
    coverage["nkAiScore"] = sum(1 for h in all_horses
                                if h.get("nkAiScore") is not None)
    coverage["oddsDrift"] = sum(
        1 for h in all_horses if isinstance(h.get("odds"), dict)
        and h["odds"].get("publishWin") is not None
        and h["odds"].get("finalWin") is not None)
    coverage["oddsWpGap"] = sum(
        1 for h in all_horses if isinstance(h.get("odds"), dict)
        and h["odds"].get("finalWin") is not None
        and h["odds"].get("placeLow") is not None
        and h["odds"].get("placeHigh") is not None)
    # 2026-11-19 additions: the forecast-odds lines (carried
    # under their own name; they light no odds-movement term)
    # and the per-horse data-analysis judgements.
    coverage["oddsForecast"] = sum(
        1 for h in all_horses if isinstance(h.get("odds"), dict)
        and h["odds"].get("forecastWin") is not None)
    coverage["horseAnalysis"] = sum(
        1 for h in all_horses if h.get("horseAnalysis") is not None)
    # 2026-11-21 fix2 (B6/B7): the comment / grade wiring. grade
    # and commentText count what actually reached the integrated
    # evaluation's inputs; stableComment and pressRating count
    # the verbatim records.
    coverage["grade"] = sum(1 for h in all_horses if h.get("grade"))
    coverage["commentText"] = sum(
        1 for h in all_horses if h.get("comment_text"))
    coverage["stableComment"] = sum(
        1 for h in all_horses if h.get("stableComment"))
    coverage["pressRating"] = sum(
        1 for h in all_horses if h.get("pressRating") is not None)
    # 2026-11-19 additions: the course persons (this race's
    # jockey / trainer records at today's course).
    coverage["courseJockey"] = sum(
        1 for h in all_horses
        if isinstance(h.get("coursePersons"), dict)
        and h["coursePersons"].get("jockey") is not None)
    coverage["courseTrainer"] = sum(
        1 for h in all_horses
        if isinstance(h.get("coursePersons"), dict)
        and h["coursePersons"].get("trainer") is not None)
    for race in races.values():
        for key, count in _derived_coverage(
                list(race["horses"].values())).items():
            coverage[key] = coverage.get(key, 0) + count
    # Zero detection (2026-11-19, the user's standing
    # instruction: collected material must ALL reach the
    # forecast): every expected field whose count is 0 is named
    # in the output itself, so a missing material is an
    # on-the-record "uncollected", never a silent zero.
    zero_coverage = [field for field, count in coverage.items()
                     if field != "horses" and count == 0]
    pro_unpublished_fields = set()
    if target_rows:
        for key in ("maria", "baba"):
            if all((pro_races.get(str(target.get(
                    "netkeiba_race_id") or "")) or {})
                   .get("publication", {}).get(key) == "unpublished"
                   for target in target_rows):
                pro_unpublished_fields.add(key)
    explained, unexplained = _classify_zero_coverage(
        zero_coverage,
        jra_present=any(str(rid).startswith("jra-") for rid in races)
        or any((d or {}).get("circuit") == "中央"
               for d in (race_details or {}).values()),
        odds_snapshots=(len(odds) if isinstance(odds, list)
                        else 1 if odds else 0),
        stable_unpublished_only=_stable_unpublished_only(
            stable_races, target_rows),
        pace_supplied=bool(pace_races),
        geometry_supplied=course_geometry is not None,
        pro_index_supplied=pro_index is not None,
        pro_unpublished_fields=pro_unpublished_fields,
        best_src_supplied=any(
            isinstance(h, dict)
            and isinstance(h.get("nk_best_src"), dict)
            for r in (speed_races or {}).values()
            if isinstance(r, dict)
            for h in (r.get("horses") or {}).values()))

    # Keep every zero in zeroCoverage; promote it to "explained"
    # only when the collected files themselves establish the absence.
    def explain_if(field, condition, reason):
        if condition and field in unexplained:
            explained[field] = reason
            unexplained.remove(field)

    def all_targets(predicate):
        return bool(target_rows) and all(
            predicate(str(target.get("netkeiba_race_id") or ""),
                      target)
            for target in target_rows)

    explain_if(
        "styleClass",
        all_targets(lambda rid, _target: (
            isinstance(pace_races.get(rid), dict)
            and isinstance(pace_races[rid].get("horses_extra"), dict)
            and bool(pace_races[rid]["horses_extra"])
            and all(not (row or {}).get("style_class")
                    for row in pace_races[rid]["horses_extra"].values()))),
        "the collected pace pages returned no per-horse style labels; "
        "nulls are preserved in pace-forecast.json")
    explain_if(
        "stretch",
        all_targets(lambda rid, _target: (
            isinstance(pace_races.get(rid), dict)
            and isinstance(pace_races[rid].get("horses_extra"), dict)
            and bool(pace_races[rid]["horses_extra"])
            and all(_num((row or {}).get("stretch")) is None
                    for row in pace_races[rid]["horses_extra"].values()))),
        "the collected pace pages returned no per-horse stretch ratings; "
        "nulls are preserved in pace-forecast.json")
    explain_if(
        "firstCorner",
        bool(target_rows) and course_geometry is not None
        and all(
            (str(target.get("track") or ""),
             str(target.get("surface") or ""),
             _int_cell(target.get("distance")))
            not in geometry_index
            and target.get("track") and target.get("surface")
            and _int_cell(target.get("distance")) is not None
            for target in target_rows),
        "no exact track/surface/distance match exists in the supplied "
        "course-geometry records")
    explain_if(
        "oddsForecast",
        all_targets(lambda rid, _target: (
            isinstance(odds_races.get(rid), dict)
            and any(_num(value) is not None
                    for horse in odds_races[rid].values()
                    if isinstance(horse, dict)
                    for value in horse.values())
            and not any(_num((horse or {}).get("forecastWin")) is not None
                        for horse in odds_races[rid].values()))),
        "collected odds snapshots contain actual odds but no forecastWin "
        "values for these races")
    explain_if(
        "oddsWpGap",
        all_targets(lambda rid, _target: (
            isinstance(odds_races.get(rid), dict)
            and bool(odds_races[rid])
            and not any(
                _num((horse or {}).get(cell)) is not None
                for horse in odds_races[rid].values()
                for cell in ("placeLow", "placeHigh")))),
        "collected odds snapshots contain no place-odds cells")
    no_collected_comments = all_targets(lambda rid, _target: (
        not any(_press_comment(horse)
                for horse in (press_races.get(rid) or {})
                .get("horses", {}).values())
        and (circuit == "nar"
             or (stable_races.get(rid) or {}).get("published") is False)))
    if circuit == "nar":
        comment_reason = ("no newspaper short comments were present; "
                          "NAR stable comments were not collected")
    else:
        comment_reason = ("no newspaper short comments or published "
                          "stable comments were present in the records")
    explain_if("commentText", no_collected_comments, comment_reason)
    explain_if(
        "stableComment",
        circuit == "nar" and all_targets(
            lambda rid, _target: rid not in stable_races),
        "the stable-comments phase is currently JRA-only; no NAR "
        "stable-comment records were collected")
    explain_if(
        "grade",
        circuit == "nar" and all_targets(lambda rid, _target: (
            isinstance(press_races.get(rid), dict)
            and bool((press_races[rid].get("horses") or {}))
            and all(_press_grade(horse) is None
                    for horse in press_races[rid]["horses"].values()))),
        "the collected NAR newspaper rows contain no training-grade "
        "values")
    explain_if(
        "pressRating",
        all_targets(lambda rid, _target: (
            isinstance(press_races.get(rid), dict)
            and bool((press_races[rid].get("horses") or {}))
            and all(_press_rating(horse) is None
                    for horse in press_races[rid]["horses"].values()))),
        "the collected newspaper rows contain no numeric rating values")
    explain_if(
        "nkFormDev",
        circuit == "nar" and all_targets(
            lambda rid, _target: rid not in judgement_races),
        "the nkFormDev collection source is currently JRA-only; no NAR "
        "judgement record exists")
    course_rows = (course_analysis.get("races")
                   if isinstance(course_analysis, dict) else None)
    if not isinstance(course_rows, dict):
        course_rows = course_analysis \
            if isinstance(course_analysis, dict) else {}
    explain_if(
        "courseJockey",
        all_targets(lambda rid, _target: (
            isinstance(course_rows.get(rid), dict)
            and not _person_table_index(
                course_rows[rid], "得意な騎手")
            and not any(key[0] == rid for key in persons_jockeys))),
        "no course-level jockey counts were returned; raw AplFreqSum "
        "jockey records remain preserved in horse-analysis.json")
    return {
        "version": "nk-materials-v15",
        "date": date,
        "source": "netkeiba-forward-collection",
        "generatedAt": datetime.now(JST).isoformat(timespec="seconds"),
        "fieldCoverage": coverage,
        "zeroCoverage": zero_coverage,
        "zeroCoverageExplained": explained,
        "zeroCoverageUnexplained": unexplained,
        "races": races,
    }


def load_race_details(directory) -> dict:
    """{arvexq_race_id: detail} from a directory of per-race
    detail JSONs. Accepts the API response shape ({"detail": ...})
    or a bare detail object; the race id is the detail's own id,
    falling back to the file name."""
    out: dict = {}
    if not directory:
        return out
    for path in sorted(Path(directory).glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        detail = payload.get("detail") if isinstance(payload, dict) \
            else None
        if not isinstance(detail, dict):
            detail = payload if isinstance(payload, dict) else None
        if not isinstance(detail, dict) or "horses" not in detail:
            continue
        race_id = detail.get("id") or path.stem
        out[str(race_id)] = detail
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    parser.add_argument("--speed-index", required=True)
    parser.add_argument("--course-analysis", required=True)
    parser.add_argument("--targets", required=True)
    parser.add_argument("--circuit", choices=("jra", "nar"))
    parser.add_argument("--race-details-dir")
    parser.add_argument("--horse-profiles")
    parser.add_argument("--newspaper")
    parser.add_argument("--pace-forecast")
    parser.add_argument("--nk-judgements")
    parser.add_argument("--odds", action="append")
    parser.add_argument("--horse-analysis")
    parser.add_argument("--course-persons")
    parser.add_argument("--race-entries")
    parser.add_argument("--stable-comments")
    parser.add_argument("--course-geometry")
    parser.add_argument("--pro-index")
    parser.add_argument("--out")
    args = parser.parse_args()

    def _load(path):
        if not path:
            return {}
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    # 2026-11-21 fix2: an input a collection saved into the same
    # forward directory is picked up even when the caller did not
    # name it — a saved material must not sit unused because an
    # argument was never added (the judgements and horse-analysis
    # files spent days in exactly that state). An explicit
    # argument always wins over discovery.
    base_dir = None
    for candidate in (args.newspaper, args.speed_index,
                      args.pace_forecast):
        if candidate:
            base_dir = Path(candidate).parent
            break

    def _discover(name, given):
        if given or base_dir is None:
            return given
        sibling = base_dir / name
        return str(sibling) if sibling.exists() else given

    args.nk_judgements = _discover("nk-judgements.json",
                                   args.nk_judgements)
    args.horse_analysis = _discover("horse-analysis.json",
                                    args.horse_analysis)
    args.stable_comments = _discover("stable-comments.json",
                                     args.stable_comments)
    args.race_entries = _discover("race-entries.json",
                                  args.race_entries)
    args.pro_index = _discover("pro-index.json",
                               args.pro_index)
    # Odds snapshots: every odds*.json sibling joins the named
    # ones, each file once, in file-mtime order (collection
    # order) — the two-stage snapshot merge then has its evening
    # and morning points without a caller change.
    odds_paths = list(args.odds or [])
    if base_dir is not None:
        known = {Path(p).resolve() for p in odds_paths}
        odds_paths += [str(p) for p in base_dir.glob("odds*.json")
                       if p.resolve() not in known]

    def _mtime(path):
        try:
            return Path(path).stat().st_mtime
        except OSError:
            return 0.0

    odds_paths.sort(key=_mtime)
    odds_payloads = [_load(p) for p in odds_paths]
    if len(odds_payloads) > 1:
        print("odds snapshots merged in order: "
              + ", ".join(Path(p).name for p in odds_paths))
    odds_arg = (odds_payloads if len(odds_payloads) != 1
                else odds_payloads[0] if odds_payloads else None)

    # The standing course-geometry records: named
    # explicitly, else the repository's own file. A build
    # with neither carries firstCornerMeters null on every
    # race and records the absence as explained (see
    # _classify_zero_coverage) — the distances are a
    # standing file, not a per-date collection, so their
    # absence is a build-input fact, not an uncollected
    # material.
    geometry_path = args.course_geometry
    if not geometry_path:
        default_geometry = (ROOT / "rewrite" / "data"
                            / "course_geometry.json")
        if default_geometry.exists():
            geometry_path = str(default_geometry)
    geometry_payload = (_load(geometry_path)
                        if geometry_path else None)
    if isinstance(geometry_payload, dict) \
            and not geometry_payload:
        geometry_payload = None
    speed_payload = _load(args.speed_index)
    targets_payload = _load(args.targets)
    if not (targets_payload.get("targets") or []) \
            and (speed_payload.get("races") or {}):
        # 2026-12-22: a missing course-analysis-targets.json (the
        # collector writes it at the end of its run; a run killed
        # by the job time cap never wrote it) loaded as {} and the
        # build read that as "no races today", wrote an empty
        # materials file and reported success - the whole day then
        # generated no originals.  A speed index that has races
        # but a targets file with none is a broken input, not an
        # empty card: fail here so the placing procedure stops
        # instead of shipping an empty material.
        print("::error::targets file has no races but the speed "
              "index has "
              f"{len(speed_payload.get('races') or {})} races: "
              "the collection's targets file is missing or empty "
              "- refusing to build an empty materials file")
        return 2
    payload = build(args.date, speed_payload,
                    _load(args.course_analysis), targets_payload,
                    race_details=load_race_details(args.race_details_dir),
                    horse_profiles=_load(args.horse_profiles),
                    newspaper=_load(args.newspaper),
                    pace_forecast=_load(args.pace_forecast),
                    nk_judgements=_load(args.nk_judgements),
                    odds=odds_arg,
                    horse_analysis=_load(args.horse_analysis),
                    course_persons=_load(args.course_persons),
                    stable_comments=_load(args.stable_comments),
                    race_entries=_load(args.race_entries),
                    course_geometry=geometry_payload,
                    pro_index=(_load(args.pro_index)
                               if args.pro_index else None),
                    circuit=args.circuit)
    out = (Path(args.out) if args.out else
           ROOT / "rewrite" / "data" / "nk_materials" / f"{args.date}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    coverage = payload["fieldCoverage"]
    print(f"wrote {out}: {len(payload['races'])} races, "
          f"{coverage['horses']} horses, coverage={coverage}")
    if payload["zeroCoverage"]:
        print("ZERO COVERAGE (expected fields with no data — "
              "uncollected, never silently zero): "
              + ", ".join(payload["zeroCoverage"]))
    explained = payload.get("zeroCoverageExplained") or {}
    if explained:
        print("ZERO COVERAGE EXPLAINED (known absences, on the "
              "record): " + "; ".join(
                  f"{field}: {reason}"
                  for field, reason in explained.items()))
    unexplained = payload.get("zeroCoverageUnexplained") or []
    if unexplained and not payload.get("races"):
        # A circuit with no races that day (JRA midweek) has nothing to
        # cover: every zero is the empty card, not a missing material.
        print("NO RACES for this circuit on this date — empty build, "
              "nothing to place")
        return 0
    if unexplained:
        # The file above stays on disk as the record, but the
        # build is NOT a success: the placing procedure must stop
        # here instead of shipping a material with whole fields
        # missing (collection-circuit audit S4).
        print("ZERO COVERAGE UNEXPLAINED (missing material with "
              "no registered reason — do not place this build): "
              + ", ".join(unexplained))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
