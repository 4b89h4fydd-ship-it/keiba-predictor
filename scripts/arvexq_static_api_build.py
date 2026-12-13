"""Build same-origin static JSON packs that mirror the public read API.

The app historically read everything from the D1-backed Worker API
(``/api/day``, ``/api/race/<id>?view=display``).  That Worker has a hard
daily request ceiling, so the read path is being moved to static files
generated from the very payloads the sync/publish lanes already build:

* ``day/<date>.json``       -- body equivalent of ``GET /api/day?date=D&details=0``
* ``race/<race_id>.json``   -- body equivalent of ``GET /api/race/<id>?view=display``
* ``index.json``            -- manifest of generated dates
* ``day-full/<date>.json``  -- body equivalent of ``GET /api/day?date=D``
  (only with ``--with-day-full``; a full day is ~35MB, above the Workers
  Assets per-file limit, so it is a local/audit artifact, never deployed)

A day's race packs are ~30MB in git, so ``--prune-days N`` drops packs
older than N days (counted from the built date) out of the tree; the app
falls back to the API / static racecards for pruned dates.

Accepted inputs (auto-detected):

* sync payload   -- ``{"summaries": [...], "details": [...], "odds_current": [...]}``
  (the POST /api/sync body the lanes build, e.g. prefetch-payload.json)
* official snapshot -- ``{"results": [{"id": ..., "detail": <GET /api/race response>}]}``
  (the auto-publish official snapshot format)
* day response   -- ``{"races": [...], "details": [...]}`` (full /api/day body)

Forecast carry-over guard: a full build regenerates details from the
analyzed prefetch payload, whose sealed originals record prediction /
bet absent for every race, so the build alone would strip the sealed
forecast blocks of every race an earlier run published — and the
post-build merge only re-overlays the races the CURRENT run
(re)published, leaving earlier-published (frozen) races stripped
(2026-11-24 pack incident: 24 frozen races + 1 resulted race lost
their blocks while the lane counted them published).  Before writing,
``carry_over_forecast_blocks`` grafts the sealed forecast blocks from
the existing pack onto any incoming forecast-less detail for the same
race.  Nothing is invented: a race with no published pack keeps its
incoming detail untouched.

Day-status carry-over guard: lane payload summaries are built
before the races run and carry no ``raceStatus``, so a full build
rewrote every day row's status to "" — erasing the 確定/速報 the
result lane had already published until the next result merge
restored it.  ``carry_over_day_statuses`` heals an empty incoming
status from the race's own existing day pack; a non-empty incoming
status always wins.

Result carry-over + phantom-roster guard: a full build of an
already-run day regenerates details from stored pre-race facts, so
it also wiped the final results the result lane had published and
restored whatever roster the morning collection had stored —
including phantom duplicates (the same horse under two numbers),
which the result lane could never heal because its merge protects
the stored roster verbatim (2026-11-28 Kyoto 9R: the cleaned
13-row pack was overwritten at 19:06 by a 16-row phantom rebuild,
and finisher_completeness then failed the race on every ingest
run).  ``carry_over_results`` restores a published final result
onto an incoming detail that carries no result content at all,
and ``reconcile_phantom_rosters`` drops phantom duplicate rows
from every roster block, keyed by horse name with the official
result as the identity authority (the same reconciliation the
result-repair lane applies).  The same pass also clears scratch
markings the stored facts recorded wrongly: a horse the official
result records with a finish position ran, so a ``scratched`` /
除外 marking on its roster rows is a reading error that a rebuild
must not resurrect over a hand-cleaned pack (2026-11-28 Tokyo 9R:
officially 6th in a dead heat, republished as 除外）.  The same
pass also imposes the official result's numbering on rosters
whose numbering itself is a permuted morning reading (no
duplicates, so nothing to drop): when the roster's name set is
exactly the result's, every roster block is renumbered by horse
name and a genuine scratch's lost marking is restored
(2026-11-28 Kyoto 1R/4R/10R/11R).  Clean details are untouched.

Research evidence carry-over guard: the observed mineta/margin
evidence (``horses[].researchEvidence``, attached by the prefetch
analyze stage) reaches a lane payload only when that stage decorated
the race in that run.  On the retired D1 path the stored detail was
protected by ``arvexq_protect_sync``; the pack lanes have no such
guard, so an undecorated full build erased the evidence day after
day (2026-11-22..25) and the app showed every horse as unevaluated.
``carry_over_research_evidence`` applies the same rule as
protect_sync at pack build time: an incoming horse that lacks the
evidence block regains the block from the race's own existing pack;
an incoming value is never replaced, and a race whose pack never
carried evidence is left untouched.

Research evidence self-heal guard: carry-over can only restore what
a race's pack carried before, so a race whose payload arrives
undecorated on every lane (the analyze stage never decorated it, or
never ran for it) still published with every horse unevaluated —
the 2026-11-26 recurrence, where 47 of 48 races had never carried
evidence in any committed pack version.  ``heal_missing_research_
evidence`` therefore runs the analyze stage's own decoration
procedure (margin completion from the stored packs, then
``attach_evidence``) on any detail that still has horses without an
evidence block — or with a block whose items are all unavailable,
which is the same unevaluated state on screen (2026-11-26, Urawa
3R: the one residual horse carried an empty block, so a heal keyed
on missing blocks alone never picked her up) — right before the
packs are written, whichever lane produced the payload.  The
procedure's transitive import closure is stdlib-only (verified
2026-11-26), so the lanes — which run this script with setup-python
only — can import it from the checkout.
The heal is idempotent, never rewrites a block that has available
items, replaces an empty block only when the recompute yields at
least one available item (otherwise the original block is kept
verbatim), and never touches forecast or result content.  Horses
that remain evidence-empty afterwards are reported machine-readably to
``evidence-residual/<date>.json`` next to the packs (plus stdout
and the Actions job summary) instead of passing silently; the file
is written on every build, with an explicit zero count on clean
days.  The build itself never fails on a residual: issuance
continues, but the abnormality is immediately visible.

Career readiness refresh: the history carry-over restores a horse's
full runs and audit, but the ``careerReadiness`` summary on the
incoming detail was computed from the thin view the lane had at the
time.  ``refresh_career_readiness`` therefore re-runs the analyze
stage's own ``attach_career_readiness`` on every assembled detail
at the same final point, so the summary always describes the
histories actually in the pack (2026-12-01 Oi 8R / Kanazawa 6R:
7 horses whose audit was complete while readiness stayed blocked).
The recompute reads only the stored evidence and invents nothing;
a horse whose evidence is genuinely incomplete stays blocked.

Stable-comment attach: the day-ahead collection lane stores each
JRA race's stable (camp) comments — netkeiba's per-race comment
page, the material file self-reports ``source:
race.sp.netkeiba.com/?pid=comment`` — as
``rewrite/data/nk_forward/<date>/jra/stable-comments.json``, but no
lane carried them into the packs, so neither the app nor the
per-horse diagnosis ever saw them (2026-12-06: the day's diagnosis
ran with comments absent).  ``attach_stable_comments`` therefore
grafts the comment text onto the assembled detail's horses at the
same final point, keyed by the detail's netkeiba race id and the
horse number, with a name check so a permuted roster can never
receive another horse's comment.  It is display / diagnosis
material only — never a forecast input — and it invents nothing:
a race netkeiba published no comment table for, and every NAR
race (the collection lane does not gather comments there), keeps
its horses comment-less.

Speed-index attach: the same collection lane stores each JRA
race's netkeiba speed index table as
``rewrite/data/nk_forward/<date>/jra/speed-index.json``, and the
materials build already folds the values into the original
model's features — but the assembled packs' horses carried none
of them, so the app could not show the numbers the reading used.
``attach_speed_index`` therefore grafts the values (nk_best /
nk_avg5 / nk_dist / nk_course / nk_recent) onto the detail's
horses at the same final point, with the same keying and name
check as the stable comments.  Display material only — never a
forecast input — and a horse whose table row is entirely empty
keeps no block.

Training attach: the keibabook lane stores the JRA training
report (final-work arrow and summary, plus the card's stable
talk) as ``rewrite/data/kb_forward/<date>/training.json``, keyed
by the pack race id itself.  The original model reads the file
directly, but again the packs' horses carried none of it.
``attach_training`` grafts arrow / summary / danwa onto the
detail's horses at the same final point, with the same name
check.  Display material only; NAR races (whose rows in the
file are empty by construction) stay without.

NAR official attach: the keiba.go.jp data download (the NAR's
own official CSV service, programmatic use permitted by its
manual) carries per-horse material the netkeiba collection
never had for local racing — the pre-race body weight and its
change, the horse's own record at this course and at this
distance, its dirt left- / right-handed records and its best
time — as of before the race.  ``arvexq_nar_official_materials
_build`` converts a downloaded horselist CSV into
``rewrite/data/nar_official/<date>/horselist.json``, and
``attach_nar_official`` grafts the values onto the assembled
NAR details at the same final point.  The CSV has no horse id,
so a horse is matched by race (track + race number) and horse
number, and the row is handed over only when the CSV name
agrees with the roster name and the CSV age agrees with the
roster age whenever both are present; the birth date travels
in the block as the identity evidence.  Display material
only — these figures were all verified as already priced by
the market (2026-12-13 signal verification), so they are
never a forecast input, never touch the marks or the bets.
A race or horse the CSV does not cover stays without.

Original view: at the same final point, after the comments,
``attach_researched_original`` grafts the app's second forecast
(オリジナル) from the morning's horse-by-horse researched
reading — the owner's own odds-free procedure, read one runner
at a time on the Muse side and committed as
``rewrite/data/original_researched/<date>.json``.  A race the
reading has not covered carries no original at all: the
computed approximation that used to fill those races in was
abolished by the owner (2026-12-06, "機械版はいらん。調べた
版だけでいい"), so this build never attaches it.  The block is
display-only: it never changes the issued forecast, the marks,
the bets or any post.

With ``--merge-existing`` the input model is overlaid on the packs
already in ``--out-dir`` for the same date instead of replacing them.
Delta payloads (the realtime sync lane's ``live-payload.json`` carries
only the races it updated; the rewrite publish lane emits only the
races it published) can therefore refresh their races without shrinking
the day pack to the delta.  Entries present in the input win; entries
absent from it keep their existing pack content.

Banei (Obihiro) races are excluded on every path, matching the API.
Files whose canonical content is unchanged are not rewritten, so
regeneration does not create commit churn.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

VERSION = "arvexq-static-api-v1"
JST = ZoneInfo("Asia/Tokyo")
BANEI_TRACKS = ("帯広", "帯広ば")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_banei(race_id: str, track: str) -> bool:
    return track in BANEI_TRACKS or "帯広" in (race_id or "")


def _day_row_from_db_row(r: dict) -> dict:
    """Replicates worker_default /api/day summary mapping (race_summaries row)."""
    return {
        "id": r.get("race_id"),
        "date": r.get("race_date"),
        "circuit": r.get("circuit"),
        "track": r.get("track"),
        "raceNumber": r.get("race_no"),
        "startTime": r.get("start_time"),
        "scheduledStartTime": r.get("start_time"),
        "title": r.get("title"),
        "surface": r.get("surface"),
        "distance": r.get("distance"),
        "weather": r.get("weather"),
        "condition": r.get("condition"),
        "volatility": {"label": r.get("volatility_label") or "",
                       "score": r.get("volatility_score")},
        "raceStatus": r.get("race_status") or "",
        "updatedAtEpoch": r.get("updated_at"),
    }


def _day_row_from_summary(s: dict) -> dict:
    """Normalizes a lane-built summary object (camelCase or DB-row shape)."""
    if "race_id" in s and "id" not in s:
        return _day_row_from_db_row(s)
    vol = s.get("volatility")
    if not isinstance(vol, dict):
        vol = {"label": s.get("volatility_label") or s.get("volatilityLabel") or "",
               "score": s.get("volatility_score", s.get("volatilityScore"))}
    return {
        "id": s.get("id"),
        "date": s.get("date"),
        "circuit": s.get("circuit"),
        "track": s.get("track"),
        "raceNumber": s.get("raceNumber", s.get("race_no")),
        "startTime": s.get("startTime", s.get("start_time")),
        "scheduledStartTime": s.get("scheduledStartTime", s.get("startTime", s.get("start_time"))),
        "title": s.get("title"),
        "surface": s.get("surface"),
        "distance": s.get("distance"),
        "weather": s.get("weather"),
        "condition": s.get("condition"),
        "volatility": vol,
        "raceStatus": s.get("raceStatus", s.get("race_status")) or "",
        "updatedAtEpoch": s.get("updatedAtEpoch", s.get("updated_at")),
    }


def _sort_key(row: dict):
    return (str(row.get("circuit") or ""), str(row.get("track") or ""),
            int(row.get("raceNumber") or 0))


class DayModel:
    def __init__(self, date: str):
        self.date = date
        self.summaries: dict[str, dict] = {}   # race_id -> day row (camelCase)
        self.details: dict[str, dict] = {}     # race_id -> detail payload
        self.odds: dict[str, list] = {}        # race_id -> odds_current rows
        self.analysis_ready: dict[str, bool] = {}
        self.detail_updated_at: dict[str, Any] = {}
        self.skipped_banei = 0


def _add_detail(model: DayModel, payload: Any, odds=None,
                analysis_ready=None, updated_at=None) -> None:
    if not isinstance(payload, dict):
        return
    rid = str(payload.get("id") or payload.get("race_id") or payload.get("raceId") or "")
    if not rid:
        return
    if _is_banei(rid, str(payload.get("track") or "")):
        model.skipped_banei += 1
        return
    model.details[rid] = payload
    if odds is not None:
        model.odds[rid] = odds
    if analysis_ready is None:
        analysis_ready = bool((payload.get("preparedMeta") or {}).get("diagnosisReady"))
    model.analysis_ready[rid] = bool(analysis_ready)
    if updated_at is not None:
        model.detail_updated_at[rid] = updated_at


def model_from_sync_payload(payload: dict) -> DayModel:
    date = ""
    for s in payload.get("summaries") or []:
        if isinstance(s, dict):
            date = str(s.get("date") or s.get("race_date") or date)
    for d in payload.get("details") or []:
        if isinstance(d, dict) and not date:
            date = str(d.get("date") or "")
    model = DayModel(date)
    for s in payload.get("summaries") or []:
        if not isinstance(s, dict):
            continue
        row = _day_row_from_summary(s)
        rid = str(row.get("id") or "")
        if not rid:
            continue
        if _is_banei(rid, str(row.get("track") or "")):
            model.skipped_banei += 1
            continue
        model.summaries[rid] = row
    odds_rows = payload.get("odds_current") or payload.get("oddsCurrent") or []
    odds_by_id: dict[str, list] = {}
    for o in odds_rows:
        if isinstance(o, dict):
            odds_by_id.setdefault(str(o.get("race_id") or o.get("raceId") or ""), []).append(o)
    for row in payload.get("details") or []:
        if not isinstance(row, dict):
            continue
        # Sync detail rows may wrap the payload ({payload: {...}}) or be the
        # payload itself.  analysis_ready mirrors the /api/sync handler:
        # row.analysis_ready ?? row.analysisReady ?? preparedMeta.diagnosisReady.
        detail = row.get("payload") or row.get("detail") or row
        if isinstance(detail, str):
            try:
                detail = json.loads(detail)
            except Exception:
                continue
        if not isinstance(detail, dict):
            continue
        rid = str(row.get("race_id") or row.get("raceId") or row.get("id")
                  or detail.get("id") or detail.get("race_id") or "")
        ready = row.get("analysis_ready", row.get("analysisReady"))
        if ready is None:
            ready = (detail.get("preparedMeta") or {}).get("diagnosisReady")
        updated = row.get("updated_at", row.get("updatedAt", row.get("updatedAtEpoch")))
        _add_detail(model, detail, odds=odds_by_id.get(rid),
                    analysis_ready=bool(ready), updated_at=updated)
    # Odds rows for races whose detail is not in this payload (the live
    # lane's odds-only updates): keep them on the model so a
    # --merge-existing build can refresh that race's existing pack odds
    # without touching its detail.  Without a detail (and no existing
    # pack to merge into) they are simply never written.
    for rid, rows in odds_by_id.items():
        if rid and rid not in model.details and rid not in model.odds:
            track = str((model.summaries.get(rid) or {}).get("track") or "")
            if not _is_banei(rid, track):
                model.odds[rid] = rows
    return model


def model_from_official_snapshot(payload: dict) -> DayModel:
    model = DayModel(str(payload.get("date") or ""))
    for entry in payload.get("results") or []:
        if not isinstance(entry, dict):
            continue
        resp = entry.get("detail")
        if not isinstance(resp, dict):
            continue
        summary = resp.get("summary")
        if isinstance(summary, dict) and summary.get("race_id"):
            row = _day_row_from_db_row(summary)
            rid = str(row.get("id") or "")
            if _is_banei(rid, str(row.get("track") or "")):
                model.skipped_banei += 1
                continue
            model.summaries[rid] = row
        _add_detail(model, resp.get("detail"), odds=resp.get("odds"),
                    analysis_ready=resp.get("analysis_ready"),
                    updated_at=resp.get("detail_updated_at"))
    if not model.date and model.summaries:
        model.date = str(next(iter(model.summaries.values())).get("date") or "")
    return model


def model_from_day_response(payload: dict) -> DayModel:
    model = DayModel(str(payload.get("date") or ""))
    for s in payload.get("races") or []:
        if not isinstance(s, dict):
            continue
        row = _day_row_from_summary(s)
        rid = str(row.get("id") or "")
        if not rid:
            continue
        if _is_banei(rid, str(row.get("track") or "")):
            model.skipped_banei += 1
            continue
        model.summaries[rid] = row
    for d in payload.get("details") or []:
        _add_detail(model, d)
    return model


def detect_model(payload: dict) -> DayModel:
    if isinstance(payload.get("results"), list) and payload.get("results") and \
            isinstance(payload["results"][0], dict) and "detail" in payload["results"][0]:
        return model_from_official_snapshot(payload)
    if isinstance(payload.get("summaries"), list) or isinstance(payload.get("details"), list) \
            and not isinstance(payload.get("races"), list):
        return model_from_sync_payload(payload)
    if isinstance(payload.get("races"), list):
        return model_from_day_response(payload)
    if isinstance(payload.get("summaries"), list):
        return model_from_sync_payload(payload)
    raise ValueError("unrecognized payload shape: expected sync payload, "
                     "official snapshot, or full /api/day response")


def model_from_existing_packs(out_dir: Path, date: str) -> DayModel:
    """Seeds a model from packs already written under out_dir (the base
    for --merge-existing).  Missing/corrupt files simply yield an
    emptier base; nothing is invented."""
    model = DayModel(date)
    day_path = out_dir / "day" / f"{date}.json"
    try:
        day = json.loads(day_path.read_text(encoding="utf-8"))
    except Exception:
        return model
    race_ids = []
    for s in day.get("races") or []:
        if not isinstance(s, dict):
            continue
        row = _day_row_from_summary(s)
        rid = str(row.get("id") or "")
        if not rid:
            continue
        if _is_banei(rid, str(row.get("track") or "")):
            continue
        model.summaries[rid] = row
        race_ids.append(rid)
    for rid in race_ids:
        try:
            body = json.loads((out_dir / "race" / f"{rid}.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        odds = body.get("odds")
        _add_detail(model, body.get("detail"),
                    odds=odds if isinstance(odds, list) else None,
                    analysis_ready=body.get("analysis_ready"),
                    updated_at=body.get("detail_updated_at"))
    return model


def merge_models(base: DayModel, overlay: DayModel) -> DayModel:
    """Overlay wins per race; races only in base survive unchanged."""
    merged = DayModel(overlay.date or base.date)
    merged.summaries = {**base.summaries, **overlay.summaries}
    merged.details = {**base.details, **overlay.details}
    merged.odds = {**base.odds, **overlay.odds}
    merged.analysis_ready = {**base.analysis_ready, **overlay.analysis_ready}
    merged.detail_updated_at = {**base.detail_updated_at,
                                **overlay.detail_updated_at}
    merged.skipped_banei = base.skipped_banei + overlay.skipped_banei
    return merged


# Sealed forecast blocks a published detail carries (mirrors the
# publish lane's detail shape; cf. scripts/arvexq_sealed_restore.py).
FORECAST_CARRYOVER_KEYS = (
    "unifiedForecast", "prediction", "predictionMarks", "recommendedBets",
    "forecastText", "predictionModelVersion", "preRaceBet",
    "masterAnalysis", "massFeatureArchive", "massFeatureHash",
    "massFeatureSchemaVersion", "massFeatureSnapshotVersion", "biasPace",
)


# predictionStatus values that mark an existing detail as carrying
# the sealed forecast.  Two spellings name the same publication: the
# publish lane's own "ready" and the delivery projection's
# "unified-reference-ready" (arvexq/forecast/publication.py renames
# the status when it serves a verified unified product; app.py and
# scripts/arvexq_protect_sync.py both treat the two as equivalent).
# The result-ingest lane's payload details pass through that
# projection, so its merges rewrite the pack status to
# "unified-reference-ready" while keeping the blocks.  Accepting
# only "ready" here made the NEXT forecast-less build reject those
# packs as a carry-over source and strip their blocks — and once
# stripped, the pack's own "disabled" status disqualified it as a
# source forever (2026-11-24: restore "ready" 12:27 -> projection
# status 14:44 -> stripped 15:23, never healed again; 2026-11-25
# Sonoda 1R: ready 12:44 -> "unified-reference-ready" 12:45 ->
# disabled 14:41).
FORECAST_CARRYOVER_SOURCE_STATUSES = ("ready", "unified-reference-ready")


def _has_forecast(detail: Any) -> bool:
    return isinstance(detail, dict) and isinstance(
        detail.get("unifiedForecast"), dict)


def carry_over_forecast_blocks(model: DayModel, out_dir: Path) -> list[str]:
    """Graft sealed forecast blocks from the existing packs onto
    incoming forecast-less details for the same race.

    The full-build input (the analyzed prefetch payload) carries no
    forecast blocks for any race, and the publish lane's merge step
    only re-overlays the races the current run (re)published, so
    without this guard every full build strips the blocks of races
    published by earlier runs and frozen since.  Only a published
    existing detail (``predictionStatus`` in
    ``FORECAST_CARRYOVER_SOURCE_STATUSES`` with a sealed
    ``unifiedForecast``) is a carry-over source; races never published
    keep the incoming detail untouched.  Returns the healed race ids.
    """
    if not DATE_RE.match(model.date or ""):
        return []
    existing = model_from_existing_packs(out_dir, model.date)
    healed: list[str] = []
    identity_guarded: list[str] = []
    for rid, detail in model.details.items():
        prior = existing.details.get(rid)
        if _has_forecast(detail):
            # Identity guard: an incoming forecast whose roster
            # identity (name -> number) disagrees with the sealed
            # pack's was computed from a differently-numbered roster
            # — one of the two readings is scrambled, and a rebuild
            # must not let it overwrite the sealed publication
            # (2026-11-28: rebuilds from the garbled persisted facts
            # repeatedly replaced surgically repaired packs).  The
            # sealed blocks win; the disagreement is printed, never
            # silently mixed.  A genuine re-issue by the publish lane
            # is exempt: it carries a strictly newer rewritePublish
            # marker than the sealed pack it replaces.
            if _has_forecast(prior) and prior.get(
                    "predictionStatus") in FORECAST_CARRYOVER_SOURCE_STATUSES \
                    and not _is_fresher_reissue(detail, prior) \
                    and _identity_disagrees(_identity_map(detail),
                                            _identity_map(prior)):
                for key in FORECAST_CARRYOVER_KEYS:
                    if key in prior:
                        detail[key] = copy.deepcopy(prior[key])
                detail["predictionStatus"] = "ready"
                marker = (prior.get("preparedMeta") or {}).get("rewritePublish")
                if marker is not None:
                    detail.setdefault("preparedMeta", {})[
                        "rewritePublish"] = copy.deepcopy(marker)
                identity_guarded.append(rid)
            continue
        if not _has_forecast(prior):
            continue
        if prior.get("predictionStatus") not in FORECAST_CARRYOVER_SOURCE_STATUSES:
            continue
        for key in FORECAST_CARRYOVER_KEYS:
            if key in prior:
                detail[key] = copy.deepcopy(prior[key])
        detail["predictionStatus"] = "ready"
        marker = (prior.get("preparedMeta") or {}).get("rewritePublish")
        if marker is not None:
            detail.setdefault("preparedMeta", {})[
                "rewritePublish"] = copy.deepcopy(marker)
        healed.append(rid)
    if healed:
        print("STATIC_API_FORECAST_CARRYOVER", model.date,
              len(healed), sorted(healed))
    if identity_guarded:
        print("STATIC_API_FORECAST_IDENTITY_GUARD", model.date,
              len(identity_guarded), sorted(identity_guarded))
    return healed


# Top-level evidence stamps restored alongside the per-horse blocks
# (mirrors the protect_sync restore list for the same decoration).
EVIDENCE_CARRYOVER_KEYS = (
    "researchEvidenceVersion", "biasProvenance",
)


def _horse_number(horse: Any) -> int:
    if not isinstance(horse, dict):
        return 0
    try:
        return int(horse.get("horseNumber") or 0)
    except (TypeError, ValueError):
        return 0


def _horse_name(horse: Any) -> str:
    if not isinstance(horse, dict):
        return ""
    return str(horse.get("name") or "").strip()


def _identity_map(detail: Any) -> dict[str, int]:
    """name -> horseNumber for a detail's roster.

    Uses the canonical reconciliation module when the package is
    importable (same sys.path pattern as _decoration_impl); the local
    fallback is the same three lines, so the carry-over guards behave
    identically in lanes that cannot import the package.
    """
    horses = (detail or {}).get("horses") or []
    try:
        root = Path(__file__).resolve().parent.parent
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from arvexq.ingest.entry_reconcile import identity_map
        return identity_map(horses)
    except Exception:
        out: dict[str, int] = {}
        for h in horses:
            name = _horse_name(h)
            if name and name not in out:
                out[name] = _horse_number(h)
        return out


def _identity_disagrees(a: dict[str, int], b: dict[str, int]) -> bool:
    """True when two name->number maps put a shared horse on
    different numbers: one side's identity is scrambled."""
    for name, no in a.items():
        other = b.get(name)
        if other is not None and no > 0 and other > 0 and no != other:
            return True
    return False


def _published_at(detail: Any) -> str:
    marker = ((detail or {}).get("preparedMeta") or {}).get(
        "rewritePublish") or {}
    return str(marker.get("publishedAt") or "")


def _is_fresher_reissue(incoming: Any, prior: Any) -> bool:
    """True when the incoming detail is a publish-lane re-issue made
    after the sealed pack's publication (its rewritePublish marker
    is strictly newer).  Pass-through payloads — result-ingest
    details, rebuilds from stored facts — carry the sealed pack's
    own marker or none, so they never qualify."""
    new_stamp = _published_at(incoming)
    old_stamp = _published_at(prior)
    return bool(new_stamp) and bool(old_stamp) and new_stamp > old_stamp


def carry_over_research_evidence(model: DayModel, out_dir: Path) -> list[str]:
    """Graft the observed research evidence from the existing packs
    onto incoming details whose horses lack it.

    The evidence (``horses[].researchEvidence`` plus the top-level
    ``researchEvidenceVersion`` / ``researchEvidenceHorses`` /
    ``biasProvenance`` stamps) is decoration attached by the prefetch
    analyze stage (``attach_evidence``).  Lane payloads only carry it
    when that stage actually decorated the race in that run, so a full
    build from an undecorated payload — or a delta overlay whose
    detail never carried it — strips the evidence an earlier build
    published, and the app then renders every horse of the race as
    unevaluated (2026-11-22..25: the GitHub-only pack lanes have no
    equivalent of the protect_sync guard that kept the evidence alive
    on the retired D1 sync path).  The rule mirrors protect_sync: an
    incoming value is never replaced, only a missing one is restored
    from the race's own existing pack.  Nothing is invented: a race
    with no published evidence keeps its incoming detail untouched.
    Returns the healed race ids.
    """
    if not DATE_RE.match(model.date or ""):
        return []
    existing = model_from_existing_packs(out_dir, model.date)
    healed: list[str] = []
    for rid, detail in model.details.items():
        if not isinstance(detail, dict):
            continue
        prior = existing.details.get(rid)
        if not isinstance(prior, dict):
            continue
        # Graft by horse NAME, never by number: the evidence was
        # computed from a horse's own past runs, and the number-keyed
        # graft put one horse's evidence on another whenever the two
        # builds numbered the roster differently (2026-11-28).  When
        # the two sides disagree on a horse's number, that horse is
        # skipped — its identity must be reconciled first.
        prior_horses = {_horse_name(h): h for h in (prior.get("horses") or [])
                        if _horse_name(h)
                        and isinstance(h.get("researchEvidence"), dict)}
        if not prior_horses:
            continue
        grafted = False
        for horse in detail.get("horses") or []:
            if isinstance(horse.get("researchEvidence"), dict):
                continue
            source = prior_horses.get(_horse_name(horse))
            if source is None:
                continue
            if _horse_number(horse) > 0 and _horse_number(source) > 0 \
                    and _horse_number(horse) != _horse_number(source):
                continue
            horse["researchEvidence"] = copy.deepcopy(
                source["researchEvidence"])
            grafted = True
        if not grafted:
            continue
        for key in EVIDENCE_CARRYOVER_KEYS:
            if key not in detail and key in prior:
                detail[key] = copy.deepcopy(prior[key])
        count = sum(1 for h in (detail.get("horses") or [])
                    if isinstance(h.get("researchEvidence"), dict))
        if count:
            detail["researchEvidenceHorses"] = count
        healed.append(rid)
    if healed:
        print("STATIC_API_EVIDENCE_CARRYOVER", model.date,
              len(healed), sorted(healed))
    return healed


def carry_over_career_history(model: DayModel, out_dir: Path) -> list[str]:
    """Restore stored career history that an incoming detail thins.

    A horse's past-run lists (``_PAST_RUN_KEYS``) and its
    ``_careerHistoryAudit`` are accumulated facts: the full-career
    collection writes dozens of runs per horse, while a daytime
    refresh payload may carry only the recent-form view (five runs)
    for the same horse.  A full build regenerates the packs from the
    payload alone, so without this guard the first thin payload of
    the day overwrites the rich history the packs already hold
    (2026-11-27: a 09:43 JST full build cut 122 horses to exactly
    five stored runs — one from 65 — and the readiness stamps
    followed the thinner data down).  The rule mirrors the other
    carry-overs: history never shrinks.  For each horse and each
    past-run key the longer list wins, and the audit that observed
    more runs wins; an incoming value that is already at least as
    rich is never replaced.  The derived ``careerReadiness`` summary
    is re-derived from the restored histories by
    ``refresh_career_readiness`` at the end of the assembly (it is
    not recomputed here: this guard only restores facts).  Returns
    the healed race ids.
    """
    if not DATE_RE.match(model.date or ""):
        return []
    existing = model_from_existing_packs(out_dir, model.date)
    healed: list[str] = []
    for rid, detail in model.details.items():
        if not isinstance(detail, dict):
            continue
        prior = existing.details.get(rid)
        if not isinstance(prior, dict):
            continue
        # Graft by horse NAME with the same number-agreement rule
        # as the evidence carry-over: a career belongs to the horse,
        # and a number-keyed graft hands it to whichever horse
        # carries the number in the other build's numbering.
        prior_horses = {_horse_name(h): h for h in (prior.get("horses") or [])
                        if _horse_name(h)}
        if not prior_horses:
            continue
        grafted = False
        for horse in detail.get("horses") or []:
            source = prior_horses.get(_horse_name(horse))
            if source is None:
                continue
            if _horse_number(horse) > 0 and _horse_number(source) > 0 \
                    and _horse_number(horse) != _horse_number(source):
                continue
            for key in _PAST_RUN_KEYS:
                old_runs = source.get(key)
                new_runs = horse.get(key)
                if isinstance(old_runs, list) and (
                        not isinstance(new_runs, list)
                        or len(old_runs) > len(new_runs)):
                    horse[key] = copy.deepcopy(old_runs)
                    grafted = True
            old_audit = source.get("_careerHistoryAudit")
            new_audit = horse.get("_careerHistoryAudit")
            if isinstance(old_audit, dict) and (
                    not isinstance(new_audit, dict)
                    or (old_audit.get("observedRuns") or 0)
                    > (new_audit.get("observedRuns") or 0)):
                horse["_careerHistoryAudit"] = copy.deepcopy(old_audit)
                grafted = True
        if grafted:
            healed.append(rid)
    if healed:
        print("STATIC_API_CAREER_CARRYOVER", model.date,
              len(healed), sorted(healed))
    return healed


def refresh_career_readiness(model: DayModel) -> list[str]:
    """Re-derive the ``careerReadiness`` summary from the assembled detail.

    主因C (2026-12-01 大井8R・金沢6R): ``carry_over_career_history``
    restores a horse's full past-run lists and its
    ``_careerHistoryAudit`` from the race's own existing pack, but the
    derived ``careerReadiness`` summary on the incoming detail was
    computed from the thin five-run view the lane had at the time —
    and was left to "the next analyze/publish cycle", which never
    recomputes it before the pack is published.  The published pack
    therefore carried a complete audit next to a stale blocked
    summary: the 7 horses of 2026-12-01 (大井8R #1/#7/#8, 金沢6R
    #3/#4/#9/#10) had audits complete with reported == observed,
    while readiness still blocked them at observed=5.

    This runs at the same final point as the evidence heal, after
    every carry-over and after the margin completion inside the
    heal (which can itself change the stored runs): it re-runs the
    prefetch analyze stage's own ``attach_career_readiness`` on
    every assembled detail, so the summary always describes the
    histories actually in the pack.  The recompute reads only the
    stored evidence (runs + audit, plus the date's saved AplFreqSum
    absence from the forward collection for the 主因B debut proof)
    — it invents nothing, and a horse
    whose evidence is genuinely incomplete (true no-history, audit
    mismatch, unverified acquisition) stays blocked exactly as
    before.  Never raises: an unimportable readiness module or a
    per-race failure is logged and the detail keeps its incoming
    summary.  Returns the race ids whose summary changed.
    """
    try:
        root = Path(__file__).resolve().parent.parent
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from arvexq.prediction.career_readiness import (
            attach_career_readiness,
        )
    except Exception as exc:
        print("STATIC_API_CAREER_READINESS_REFRESH_UNAVAILABLE", repr(exc))
        return []
    try:
        from arvexq.prediction.debut_proof import (
            load_absent_map,
            stamp_debut_proofs,
        )
        nk_forward_root = root / "rewrite" / "data" / "nk_forward"
    except Exception as exc:
        print("STATIC_API_DEBUT_PROOF_UNAVAILABLE", repr(exc))
        load_absent_map = None
        stamp_debut_proofs = None
        nk_forward_root = None
    refreshed: list[str] = []
    for rid, detail in model.details.items():
        if not isinstance(detail, dict):
            continue
        before = json.dumps(detail.get("careerReadiness"), sort_keys=True,
                            ensure_ascii=False, default=str)
        # 主因B: the same debut-proof stamp the prefetch analyze
        # stage applies, re-applied at final assembly from the
        # date's saved collection, so a pack assembled before
        # the collection landed still picks the proof up here.
        # The stamp is evidence only; attach re-validates it.
        if load_absent_map is not None:
            try:
                absent = load_absent_map(
                    nk_forward_root, model.date, rid)
                if absent:
                    stamp_debut_proofs(detail, absent)
            except Exception as exc:
                print("STATIC_API_DEBUT_PROOF_WARN", rid, repr(exc))
        try:
            attach_career_readiness(detail)
        except Exception as exc:
            print("STATIC_API_CAREER_READINESS_REFRESH_WARN", rid, repr(exc))
            continue
        after = json.dumps(detail.get("careerReadiness"), sort_keys=True,
                           ensure_ascii=False, default=str)
        if after != before:
            refreshed.append(rid)
    if refreshed:
        print("STATIC_API_CAREER_READINESS_REFRESHED", model.date,
              len(refreshed), sorted(refreshed))
    return refreshed


def _forward_dir(out_dir: Path, name: str) -> Path | None:
    """Locate ``rewrite/data/<name>`` above the pack tree.

    Every lane builds with ``--out-dir arvexq/ui/static/api-static``
    inside a full checkout, so the materials tree is a sibling of
    the ``arvexq`` directory.  Walk up from the out dir until it
    appears; return None when the build runs outside a checkout
    (the attach then simply does nothing).
    """
    here = out_dir.resolve()
    for cand in (here, *here.parents):
        sub = cand / "rewrite" / "data" / name
        if sub.is_dir():
            return sub
    return None


def _nk_forward_dir(out_dir: Path) -> Path | None:
    """Locate ``rewrite/data/nk_forward`` above the pack tree."""
    return _forward_dir(out_dir, "nk_forward")


def _kb_forward_dir(out_dir: Path) -> Path | None:
    """Locate ``rewrite/data/kb_forward`` above the pack tree."""
    return _forward_dir(out_dir, "kb_forward")


def _nar_official_dir(out_dir: Path) -> Path | None:
    """Locate ``rewrite/data/nar_official`` above the pack tree."""
    return _forward_dir(out_dir, "nar_official")


def attach_stable_comments(model: DayModel, out_dir: Path) -> dict:
    """Graft the day-ahead stable comments onto JRA details.

    Source of truth is the collection lane's material file
    ``nk_forward/<date>/jra/stable-comments.json`` (netkeiba's
    per-race comment page; the file self-reports its source).
    A horse receives ``stableComment = {"text": ..., "source":
    "netkeiba"}`` only when its race's comment table was published,
    the horse number matches, and the material's horse name agrees
    with the roster name when both are present.  Horses without a
    comment stay without one — nothing is inferred.  Fail-soft:
    any problem leaves the model untouched.  Returns attach counts.
    """
    report = {"races": 0, "horses": 0}
    # 2026-12-09 (owner): netkeiba's stable comments are its premium
    # text and the packs are public (GitHub Pages), so they were no
    # longer grafted, and any already on a detail were removed.
    # 2026-12-13 (owner): reversed — the collected materials are to
    # be used to the fullest as reading material, so the graft is
    # ON by default again.  Setting ARVEXQ_PUBLISH_STABLE_COMMENTS
    # to 0 / off / false remains the kill switch: the strip below
    # then applies and nothing is grafted.
    if os.environ.get(
            "ARVEXQ_PUBLISH_STABLE_COMMENTS", "1").strip().lower() \
            in ("0", "off", "false", "no"):
        for detail in model.details.values():
            if isinstance(detail, dict):
                for h in detail.get("horses") or []:
                    if isinstance(h, dict):
                        h.pop("stableComment", None)
        return report
    if not DATE_RE.match(model.date or ""):
        return report
    try:
        nk_dir = _nk_forward_dir(out_dir)
        if nk_dir is None:
            return report
        path = nk_dir / model.date / "jra" / "stable-comments.json"
        if not path.is_file():
            return report
        material = json.loads(path.read_text(encoding="utf-8"))
        boxes = material.get("races") or {}
        if not isinstance(boxes, dict):
            return report
        for rid, detail in model.details.items():
            if not isinstance(detail, dict):
                continue
            if not (str(rid).startswith("jra-")
                    or detail.get("circuit") == "中央"):
                continue
            nk_id = str(detail.get("netkeibaRaceId") or "")
            box = boxes.get(nk_id)
            if not isinstance(box, dict) or not box.get("published"):
                continue
            entries = box.get("horses") or {}
            if not isinstance(entries, dict):
                continue
            attached = 0
            for horse in detail.get("horses") or []:
                no = _horse_number(horse)
                if no <= 0:
                    continue
                entry = entries.get(str(no))
                if not isinstance(entry, dict):
                    continue
                text = str(entry.get("comment") or "").strip()
                if not text:
                    continue
                entry_name = str(entry.get("name") or "").strip()
                if entry_name and _horse_name(horse) \
                        and entry_name != _horse_name(horse):
                    # Roster numbering disagrees with the material:
                    # never hand a horse another horse's comment.
                    continue
                horse["stableComment"] = {"text": text,
                                          "source": "netkeiba"}
                attached += 1
            if attached:
                detail["stableCommentHorses"] = attached
                report["races"] += 1
                report["horses"] += attached
    except Exception as exc:  # comments never block a build
        print("STATIC_API_STABLE_COMMENTS_WARN", repr(exc))
        return {"races": 0, "horses": 0}
    if report["horses"]:
        print("STATIC_API_STABLE_COMMENTS", model.date,
              "races", report["races"], "horses", report["horses"])
    return report


def _graft_disabled(env_name: str) -> bool:
    """True when a material graft's kill switch is set.

    Same switch shape as the stable comments (on by default;
    0 / off / false / no disables and strips).
    """
    return os.environ.get(env_name, "1").strip().lower() \
        in ("0", "off", "false", "no")


def _strip_horse_key(model: DayModel, key: str) -> None:
    for detail in model.details.values():
        if isinstance(detail, dict):
            for h in detail.get("horses") or []:
                if isinstance(h, dict):
                    h.pop(key, None)


def _is_jra_detail(rid: Any, detail: dict) -> bool:
    return str(rid).startswith("jra-") \
        or detail.get("circuit") == "中央"


_SPEED_INDEX_FIELDS = ("nk_best", "nk_avg5", "nk_dist", "nk_course",
                       "nk_recent")


def attach_speed_index(model: DayModel, out_dir: Path) -> dict:
    """Graft the collected netkeiba speed index onto JRA details.

    Source of truth is the collection lane's material file
    ``nk_forward/<date>/jra/speed-index.json``.  A horse receives
    ``speedIndex = {"nk_best": ..., "nk_avg5": ..., "nk_dist":
    ..., "nk_course": ..., "nk_recent": [...], "source":
    "netkeiba"}`` (only the values the table actually carries)
    when its race's table was collected, the horse number
    matches, and the material's horse name agrees with the
    roster name when both are present.  A row whose values are
    all empty grafts nothing.  Display material only — never a
    forecast input.  Fail-soft: any problem leaves the model
    untouched.  Returns attach counts.
    """
    report = {"races": 0, "horses": 0}
    # Same switch shape as the stable comments (2026-12-13,
    # owner: collected materials are reading material for the
    # packs): on by default; ARVEXQ_PUBLISH_SPEED_INDEX=0 / off /
    # false is the kill switch and strips any grafted block.
    if _graft_disabled("ARVEXQ_PUBLISH_SPEED_INDEX"):
        _strip_horse_key(model, "speedIndex")
        return report
    if not DATE_RE.match(model.date or ""):
        return report
    try:
        nk_dir = _nk_forward_dir(out_dir)
        if nk_dir is None:
            return report
        path = nk_dir / model.date / "jra" / "speed-index.json"
        if not path.is_file():
            return report
        material = json.loads(path.read_text(encoding="utf-8"))
        boxes = material.get("races") or {}
        if not isinstance(boxes, dict):
            return report
        for rid, detail in model.details.items():
            if not isinstance(detail, dict):
                continue
            if not _is_jra_detail(rid, detail):
                continue
            nk_id = str(detail.get("netkeibaRaceId") or "")
            box = boxes.get(nk_id)
            if not isinstance(box, dict):
                continue
            entries = box.get("horses") or {}
            if not isinstance(entries, dict):
                continue
            attached = 0
            for horse in detail.get("horses") or []:
                no = _horse_number(horse)
                if no <= 0:
                    continue
                entry = entries.get(str(no))
                if not isinstance(entry, dict):
                    continue
                entry_name = str(entry.get("name") or "").strip()
                if entry_name and _horse_name(horse) \
                        and entry_name != _horse_name(horse):
                    # Roster numbering disagrees with the material:
                    # never hand a horse another horse's index row.
                    continue
                block: dict[str, Any] = {}
                for field in _SPEED_INDEX_FIELDS:
                    value = entry.get(field)
                    if value is None:
                        continue
                    if isinstance(value, list) and not any(
                            v is not None for v in value):
                        continue
                    block[field] = value
                if not block:
                    continue
                block["source"] = "netkeiba"
                horse["speedIndex"] = block
                attached += 1
            if attached:
                detail["speedIndexHorses"] = attached
                report["races"] += 1
                report["horses"] += attached
    except Exception as exc:  # the index never blocks a build
        print("STATIC_API_SPEED_INDEX_WARN", repr(exc))
        return {"races": 0, "horses": 0}
    if report["horses"]:
        print("STATIC_API_SPEED_INDEX", model.date,
              "races", report["races"], "horses", report["horses"])
    return report


def attach_training(model: DayModel, out_dir: Path) -> dict:
    """Graft the collected keibabook training material onto JRA details.

    Source of truth is the keibabook lane's material file
    ``kb_forward/<date>/training.json``, whose races are keyed by
    the pack race id itself.  A horse receives ``training =
    {"arrow": ..., "summary": ..., "danwa": ..., "source":
    "keibabook"}`` (only the fields the material actually
    carries: the final-work arrow and summary from the training
    rows, the stable talk from the race card) when the horse
    number matches and the training row's horse name agrees with
    the roster name when both are present.  Display material
    only — never a forecast input.  Fail-soft: any problem
    leaves the model untouched.  Returns attach counts.
    """
    report = {"races": 0, "horses": 0}
    # Same switch shape as the stable comments (2026-12-13,
    # owner: collected materials are reading material for the
    # packs): on by default; ARVEXQ_PUBLISH_TRAINING=0 / off /
    # false is the kill switch and strips any grafted block.
    if _graft_disabled("ARVEXQ_PUBLISH_TRAINING"):
        _strip_horse_key(model, "training")
        return report
    if not DATE_RE.match(model.date or ""):
        return report
    try:
        kb_dir = _kb_forward_dir(out_dir)
        if kb_dir is None:
            return report
        path = kb_dir / model.date / "training.json"
        if not path.is_file():
            return report
        material = json.loads(path.read_text(encoding="utf-8"))
        boxes = material.get("races") or {}
        if not isinstance(boxes, dict):
            return report
        for rid, detail in model.details.items():
            if not isinstance(detail, dict):
                continue
            if not _is_jra_detail(rid, detail):
                continue
            box = boxes.get(str(rid)) \
                or boxes.get(str(detail.get("id") or ""))
            if not isinstance(box, dict):
                continue
            entries = box.get("horses") or {}
            if not isinstance(entries, dict):
                entries = {}
            card = box.get("card") or {}
            if not isinstance(card, dict):
                card = {}
            attached = 0
            for horse in detail.get("horses") or []:
                no = _horse_number(horse)
                if no <= 0:
                    continue
                entry = entries.get(str(no))
                if not isinstance(entry, dict):
                    entry = None
                if entry is not None:
                    entry_name = str(entry.get("name") or "").strip()
                    if entry_name and _horse_name(horse) \
                            and entry_name != _horse_name(horse):
                        # Roster numbering disagrees with the
                        # material: never hand a horse another
                        # horse's training row or stable talk.
                        continue
                block: dict[str, Any] = {}
                if entry is not None:
                    arrow = str(entry.get("arrow") or "").strip()
                    if arrow:
                        block["arrow"] = arrow
                    summary = str(entry.get("summary") or "").strip()
                    if summary:
                        block["summary"] = summary
                card_entry = card.get(str(no))
                if isinstance(card_entry, dict):
                    danwa = str(card_entry.get("danwa") or "").strip()
                    if danwa:
                        block["danwa"] = danwa
                if not block:
                    continue
                block["source"] = "keibabook"
                horse["training"] = block
                attached += 1
            if attached:
                detail["trainingHorses"] = attached
                report["races"] += 1
                report["horses"] += attached
    except Exception as exc:  # training never blocks a build
        print("STATIC_API_TRAINING_WARN", repr(exc))
        return {"races": 0, "horses": 0}
    if report["horses"]:
        print("STATIC_API_TRAINING", model.date,
              "races", report["races"], "horses", report["horses"])
    return report


def _is_nar_detail(rid: Any, detail: dict) -> bool:
    return str(rid).startswith("nar-") \
        or detail.get("circuit") == "地方"


_NAR_OFFICIAL_RECORD_FIELDS = (
    "courseRecord", "distanceRecord", "leftRecord", "rightRecord",
    "bestTime", "bestTimeGood")


def attach_nar_official(model: DayModel, out_dir: Path) -> dict:
    """Graft the keiba.go.jp official NAR material onto NAR details.

    Source of truth is the material file
    ``nar_official/<date>/horselist.json`` (converted from the
    official data-download horselist CSV by
    ``arvexq_nar_official_materials_build``).  A horse receives
    ``narOfficial = {"bodyWeight": ..., "bodyWeightChange": ...,
    "courseRecord": ..., "distanceRecord": ..., "leftRecord":
    ..., "rightRecord": ..., "bestTime": ..., "bestTimeGood":
    ..., "birthDate": ..., "source": "keiba.go.jp"}`` (only the
    values the CSV actually carries) when its race (track + race
    number) and horse number match, the CSV horse name agrees
    with the roster name when both are present, and the CSV age
    agrees with the roster age when both are present — the CSV
    has no horse id, so a row that cannot be tied to the roster
    horse with certainty is never handed over.  A row carrying
    no material value at all grafts nothing.  Display material
    only — never a forecast input: every figure here was
    verified as already priced by the market (2026-12-13).
    Fail-soft: any problem leaves the model untouched.  Returns
    attach counts.
    """
    report = {"races": 0, "horses": 0}
    # Same switch shape as the other grafts (2026-12-13, owner:
    # collected materials are reading material for the packs):
    # on by default; ARVEXQ_PUBLISH_NAR_OFFICIAL=0 / off /
    # false is the kill switch and strips any grafted block.
    if _graft_disabled("ARVEXQ_PUBLISH_NAR_OFFICIAL"):
        _strip_horse_key(model, "narOfficial")
        return report
    if not DATE_RE.match(model.date or ""):
        return report
    try:
        nar_dir = _nar_official_dir(out_dir)
        if nar_dir is None:
            return report
        path = nar_dir / model.date / "horselist.json"
        if not path.is_file():
            return report
        material = json.loads(path.read_text(encoding="utf-8"))
        boxes = material.get("races") or {}
        if not isinstance(boxes, dict):
            return report
        for rid, detail in model.details.items():
            if not isinstance(detail, dict):
                continue
            if not _is_nar_detail(rid, detail):
                continue
            track = str(detail.get("track") or "").strip()
            if _is_banei(str(rid), track):
                continue
            try:
                race_no = int(detail.get("raceNumber") or 0)
            except (TypeError, ValueError):
                continue
            if not track or race_no <= 0:
                continue
            box = boxes.get(f"{track}|{race_no}")
            if not isinstance(box, dict):
                continue
            entries = box.get("horses") or {}
            if not isinstance(entries, dict):
                continue
            attached = 0
            for horse in detail.get("horses") or []:
                no = _horse_number(horse)
                if no <= 0:
                    continue
                entry = entries.get(str(no))
                if not isinstance(entry, dict):
                    continue
                entry_name = str(entry.get("name") or "").strip()
                if entry_name and _horse_name(horse) \
                        and entry_name != _horse_name(horse):
                    # Roster numbering disagrees with the
                    # material: never hand a horse another
                    # horse's official row.
                    continue
                entry_age = entry.get("age")
                pack_age = horse.get("age") \
                    if isinstance(horse, dict) else None
                if isinstance(entry_age, int) \
                        and isinstance(pack_age, int) \
                        and entry_age != pack_age:
                    # Same name, different horse (the CSV has
                    # no horse id): without an age agreement the
                    # identity is not certain, so graft nothing.
                    continue
                block: dict[str, Any] = {}
                for field in ("bodyWeight", "bodyWeightChange"):
                    value = entry.get(field)
                    if isinstance(value, int):
                        block[field] = value
                for field in _NAR_OFFICIAL_RECORD_FIELDS:
                    value = entry.get(field)
                    if isinstance(value, str) and value.strip():
                        block[field] = value.strip()
                if not block:
                    continue
                birth = str(entry.get("birthDate") or "").strip()
                if birth:
                    block["birthDate"] = birth
                block["source"] = "keiba.go.jp"
                horse["narOfficial"] = block
                attached += 1
            if attached:
                detail["narOfficialHorses"] = attached
                report["races"] += 1
                report["horses"] += attached
    except Exception as exc:  # the material never blocks a build
        print("STATIC_API_NAR_OFFICIAL_WARN", repr(exc))
        return {"races": 0, "horses": 0}
    if report["horses"]:
        print("STATIC_API_NAR_OFFICIAL", model.date,
              "races", report["races"], "horses", report["horses"])
    return report


_RACE_GRADE_RE = re.compile(r"^(G|Jpn|JG)[123]$")


def attach_race_grade(model: DayModel, out_dir: Path) -> dict:
    """Graft netkeiba's own grade notation onto details + day rows.

    Source of truth is the collection lane's race-details material
    (``nk_forward/<date>/race-details/<raceId>.json``): the
    collector reads the grade straight off the race-card page
    title (``阪神ＪＦ(G1) 出馬表 | …``) and stores it as ``grade``
    on the material's summary / detail.  When the material carries
    a grade in the strict collected form, the pack detail and the
    day row receive ``raceGrade`` with that value; when it does
    not, any ``raceGrade`` already sitting on the detail / row is
    removed, so the published field is always the collected one
    or absent — an upstream lane's value (historically unreliable:
    ordinary JRA specials carried "G1") never survives into the
    packs.  The scope builder and the posting lane treat this
    field as the source of truth for the graded category and fall
    back to title judgment only when it is absent.  Fail-soft:
    any problem leaves the model untouched.  Returns attach counts.
    """
    report = {"races": 0}
    # Same switch shape as the other grafts (on by default;
    # ARVEXQ_PUBLISH_RACE_GRADE=0 / off / false / no is the kill
    # switch and strips the field).
    if _graft_disabled("ARVEXQ_PUBLISH_RACE_GRADE"):
        for detail in model.details.values():
            if isinstance(detail, dict):
                detail.pop("raceGrade", None)
        for row in model.summaries.values():
            if isinstance(row, dict):
                row.pop("raceGrade", None)
        return report
    if not DATE_RE.match(model.date or ""):
        return report
    try:
        nk_dir = _nk_forward_dir(out_dir)
        if nk_dir is None:
            return report
        details_dir = nk_dir / model.date / "race-details"
        if not details_dir.is_dir():
            return report
        for rid, detail in model.details.items():
            if not isinstance(detail, dict):
                continue
            grade = None
            path = details_dir / f"{rid}.json"
            if path.is_file():
                payload = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    for part in ("summary", "detail"):
                        block = payload.get(part)
                        if isinstance(block, dict):
                            g = str(block.get("grade") or "").strip()
                            if _RACE_GRADE_RE.match(g):
                                grade = g
                                break
            row = model.summaries.get(rid)
            if grade:
                detail["raceGrade"] = grade
                if isinstance(row, dict):
                    row["raceGrade"] = grade
                report["races"] += 1
            else:
                detail.pop("raceGrade", None)
                if isinstance(row, dict):
                    row.pop("raceGrade", None)
    except Exception as exc:  # the material never blocks a build
        print("STATIC_API_RACE_GRADE_WARN", repr(exc))
        return {"races": 0}
    if report["races"]:
        print("STATIC_API_RACE_GRADE", model.date,
              "races", report["races"])
    return report


def attach_four_pillar(model: DayModel, out_dir: Path) -> dict:
    """Attach the computed original forecast block.

    RETIRED from the build path (2026-12-06, user order
    "機械版はいらん。調べた版だけでいい"): main() no longer
    calls this.  The packs' original is the researched reading
    only (see attach_researched_original below); a race without
    a reading carries no original.  The function remains for
    the four-pillar module's own tests and for the derived-view
    builders the researched attach reuses.  Fail-soft: any
    problem leaves the model untouched.
    """
    try:
        here = Path(__file__).resolve().parent
        if str(here) not in sys.path:
            sys.path.insert(0, str(here))
        import arvexq_four_pillar
        return arvexq_four_pillar.attach_four_pillar(model, out_dir)
    except Exception as exc:  # the original view never blocks a build
        print("STATIC_API_FOUR_PILLAR_WARN", repr(exc))
        return {"races": 0, "horses": 0}


def carry_over_original_blocks(model: DayModel, out_dir: Path) -> list[str]:
    """Graft a published original from the existing packs onto
    incoming details that carry none.

    Every other published block type has a carry-over guard in
    main(); the original had none, and the researched attach
    below strips original keys from any race its reading file
    does not cover *in that run's checkout*.  A lane whose build
    started before the morning's original was committed (or
    whose payload was rebuilt from a pre-original bundle) thus
    un-published the whole day's originals, and the next
    original-lane graft restored them — the app flipped between
    original and no-original on every pack update (2026-12-13
    中京1R: grafted 11:22, stripped by the 11:44 result-ingest
    build, re-grafted 12:25).  Only a stamped, usable published
    block (see arvexq_researched_original._is_published_original)
    is a source; the computed approximation never qualifies, so
    a race never published keeps no original.  Returns the
    healed race ids."""
    if not DATE_RE.match(model.date or ""):
        return []
    try:
        here = Path(__file__).resolve().parent
        if str(here) not in sys.path:
            sys.path.insert(0, str(here))
        import arvexq_researched_original as ro
    except Exception as exc:
        print("STATIC_API_ORIGINAL_CARRYOVER_WARN", repr(exc))
        return []
    existing = model_from_existing_packs(out_dir, model.date)
    healed: list[str] = []
    for rid, detail in model.details.items():
        if not isinstance(detail, dict):
            continue
        if ro._is_published_original(detail.get("fourPillar")):
            continue
        prior = existing.details.get(rid)
        if not isinstance(prior, dict):
            continue
        if not ro._is_published_original(prior.get("fourPillar")):
            continue
        for key in ro.ORIGINAL_KEYS:
            if key in prior:
                detail[key] = copy.deepcopy(prior[key])
        healed.append(rid)
    if healed:
        print("STATIC_API_ORIGINAL_CARRYOVER", model.date,
              "races", len(healed))
    return healed


def attach_researched_original(model: DayModel, out_dir: Path) -> dict:
    """Attach the horse-by-horse researched reading as the
    race's original (2026-12-06, user order: the original is
    read one horse at a time, following the owner's procedure
    as written).  This is the only original the packs carry:
    the computed block in arvexq_four_pillar.py was abolished
    as a fallback the same night ("機械版はいらん。調べた版
    だけでいい"), so a race with no committed reading gets no
    original at all, and any original-shaped keys already on a
    detail are stripped.  The derived views (おすすめ /
    combined marks) are rebuilt from the researched marks
    inside the attach.  Fail-soft."""
    try:
        here = Path(__file__).resolve().parent
        if str(here) not in sys.path:
            sys.path.insert(0, str(here))
        import arvexq_researched_original
        return arvexq_researched_original.attach_researched_original(
            model, out_dir)
    except Exception as exc:  # the original view never blocks a build
        print("STATIC_API_RESEARCHED_ORIGINAL_WARN", repr(exc))
        return {"races": 0, "horses": 0}


def carry_over_day_statuses(model: DayModel, out_dir: Path) -> list[str]:
    """Preserve a published raceStatus when the incoming summary
    row carries none.

    Lane payload summaries are built before the races run (the
    prefetch payload's summaries carry no raceStatus at all), so a
    full build rewrites every day row's status to "" — erasing the
    確定/速報 the result lane had already published until the next
    result-ingest merge happens to restore it (2026-11-25 Sonoda 1R:
    day row "" at the 12:44 and 14:41 builds while the race detail
    already held the final result since 12:19).  Only an empty
    incoming status is healed, from the race's own existing day
    pack; a non-empty incoming status always wins, and a race with
    no published status keeps the incoming row untouched.  Returns
    the healed race ids.
    """
    if not DATE_RE.match(model.date or ""):
        return []
    existing = model_from_existing_packs(out_dir, model.date)
    healed: list[str] = []
    for rid, row in model.summaries.items():
        if str(row.get("raceStatus") or ""):
            continue
        prior = existing.summaries.get(rid)
        if not prior:
            continue
        status = str(prior.get("raceStatus") or "")
        if status:
            row["raceStatus"] = status
            healed.append(rid)
    if healed:
        print("STATIC_API_DAY_STATUS_CARRYOVER", model.date,
              len(healed), sorted(healed))
    return healed


EVIDENCE_RESIDUAL_VERSION = "arvexq-evidence-residual-v1"
_PAST_RUN_KEYS = ("recentRaces", "allPastRuns", "pastRaces", "history", "runs")

_TERMINAL_RESULT_STATUSES = ("中止", "取止", "取消", "不成立")


def _result_is_final(result: Any) -> bool:
    """True when a result block is an observed final accounting:
    a 確定 with at least one finisher row, or a terminal race
    status (中止・取止・取消・不成立)."""
    if not isinstance(result, dict):
        return False
    status = str(result.get("status") or "")
    if status in _TERMINAL_RESULT_STATUSES:
        return True
    if status != "確定":
        return False
    return any(isinstance(f, dict) for f in (result.get("finishers") or []))


def _result_has_content(result: Any) -> bool:
    """True when a result block carries any observed content at all
    (a status, finishers or payouts).  A facts rebuild carries none."""
    if not isinstance(result, dict):
        return False
    if str(result.get("status") or ""):
        return True
    return bool(result.get("finishers")) or bool(result.get("payouts"))


def carry_over_results(model: DayModel, out_dir: Path) -> list[str]:
    """Preserve a published final result when the incoming detail
    carries no result content at all.

    Lane payloads are built from stored pre-race facts, so a full
    build of a day whose races have already run regenerates those
    races' details in their pre-race state — no result block, and
    the morning collection's roster, phantoms included (2026-11-28:
    the 19:06 full build wiped Kyoto 9R's final result and restored
    the 16-row phantom roster over the cleaned 13-row pack; the
    result lane then re-merged the result but could never heal the
    roster, and its verify failed the race forever).  A published
    final result is an observed fact, not a forecast: when the
    incoming detail has no result content and the race's own
    existing pack carries a final one, the published result (and
    its result token) is carried over.  An incoming detail that
    carries any result content — a flash report, a correction, a
    fresher final — always wins; nothing is downgraded or merged
    here.  Returns the healed race ids.
    """
    if not DATE_RE.match(model.date or ""):
        return []
    existing = model_from_existing_packs(out_dir, model.date)
    healed: list[str] = []
    for rid, detail in model.details.items():
        if not isinstance(detail, dict):
            continue
        if _result_has_content(detail.get("result")):
            continue
        prior = existing.details.get(rid)
        if not isinstance(prior, dict):
            continue
        if not _result_is_final(prior.get("result")):
            continue
        detail["result"] = copy.deepcopy(prior["result"])
        if not detail.get("resultCname") and prior.get("resultCname"):
            detail["resultCname"] = prior["resultCname"]
        healed.append(rid)
    if healed:
        print("STATIC_API_RESULT_CARRYOVER", model.date,
              len(healed), sorted(healed))
    return healed


def _finish_order(result: Any) -> list:
    """Horse numbers in finish order, for result-identity comparison.

    Finishers without a recorded position sort last, in stored order,
    so two blocks describing the same race outcome compare equal only
    when every placed horse agrees."""
    if not isinstance(result, dict):
        return []
    placed = []
    for idx, f in enumerate(result.get("finishers") or []):
        if not isinstance(f, dict) or f.get("horseNumber") is None:
            continue
        fin = f.get("finish")
        placed.append(((0, fin, idx) if isinstance(fin, int)
                       else (1, 0, idx), f["horseNumber"]))
    placed.sort(key=lambda t: t[0])
    return [num for _, num in placed]


def carry_over_payouts(model: DayModel, out_dir: Path) -> list[str]:
    """Graft a published payout table onto an incoming final result
    that carries the finish order but no payouts.

    carry_over_results only heals a detail whose incoming result is
    completely empty, by design: any incoming result content wins.
    But the facts lanes settle a race from their own stored state —
    status 確定 and the finishers, with no payout table and no
    source — while the result lane publishes the same final result
    WITH the payouts.  Whichever lane builds last then decides
    whether the published pack shows payouts at all (2026-12-02:
    the 21:43 result-ingest build carried 大井11R's 13 payout rows;
    the 21:48 lane-direct full build overwrote the race with the
    same finishers and zero payouts, and the pack stayed payout-less
    until the 00:39 result-ingest build restored them).  A payout
    table is an observed fact about a settled race, not something an
    incoming payout-less block can correct, so when both blocks are
    final for the same race and their finish orders agree exactly,
    the published payouts (and the source that vouches for them,
    when the incoming block names none) carry over.  Any disagreement
    — a corrected finish order, a non-final incoming block, payouts
    already present — leaves the incoming block untouched.  Returns
    the healed race ids.
    """
    if not DATE_RE.match(model.date or ""):
        return []
    existing = model_from_existing_packs(out_dir, model.date)
    healed: list[str] = []
    for rid, detail in model.details.items():
        if not isinstance(detail, dict):
            continue
        result = detail.get("result")
        if not _result_is_final(result):
            continue
        if result.get("payouts"):
            continue
        prior = existing.details.get(rid)
        if not isinstance(prior, dict):
            continue
        prior_result = prior.get("result")
        if not _result_is_final(prior_result):
            continue
        if not prior_result.get("payouts"):
            continue
        if _finish_order(result) != _finish_order(prior_result):
            continue
        result["payouts"] = copy.deepcopy(prior_result["payouts"])
        if not result.get("source") and prior_result.get("source"):
            result["source"] = prior_result["source"]
        healed.append(rid)
    if healed:
        print("STATIC_API_PAYOUT_CARRYOVER", model.date,
              len(healed), sorted(healed))
    return healed


def _empty_value(value: Any) -> bool:
    return value in (None, "", [], {})


def carry_over_result_enrichment(model: DayModel, out_dir: Path) -> list[str]:
    """Fill the gaps of an incoming final result from the published one.

    One level below carry_over_payouts: a facts lane that settles a
    race from its own stored state republishes the result in a slim
    shape — finishers reduced to number / placing / time, no
    nonFinishers block, no raceLapTimes / weather / condition /
    sourceUrl — and because that block is final "result content",
    carry_over_results lets it win wholesale over the richer block
    the result lane published minutes earlier (2026-12-03: the 19:57
    result-ingest build carried Sonoda 9R's excluded horse in
    nonFinishers; the 20:02 lane-direct full build overwrote the
    race with the slim block and the horse vanished from the pack
    entirely — six races that day lost a scratched / excluded /
    pulled-up horse the same way, two of them carrying marks).
    The slim block and the published block describe the same
    observed outcome when both are final and their finish orders
    agree exactly, so every field the incoming block leaves empty
    is filled from the published one: result-level blocks
    (nonFinishers, raceLapTimes, weather, condition, sourceUrl)
    wholesale, and finisher fields per horse number.  A value the
    incoming block actually carries is never overwritten, finisher
    rows are never added, removed or reordered, and any
    disagreement — a corrected finish order, a non-final block on
    either side — leaves the incoming block untouched.  The prior
    block's dualSource meta is not copied: it records the merge
    that produced the prior block, not this one.  Returns the
    healed race ids.
    """
    if not DATE_RE.match(model.date or ""):
        return []
    existing = model_from_existing_packs(out_dir, model.date)
    healed: list[str] = []
    for rid, detail in model.details.items():
        if not isinstance(detail, dict):
            continue
        result = detail.get("result")
        if not _result_is_final(result):
            continue
        prior = existing.details.get(rid)
        if not isinstance(prior, dict):
            continue
        prior_result = prior.get("result")
        if not _result_is_final(prior_result):
            continue
        if _finish_order(result) != _finish_order(prior_result):
            continue
        changed = False
        # Result-level gaps: whole observed blocks the slim shape
        # drops (nonFinishers above all).  finishers and payouts are
        # never copied wholesale here — payouts are healed by
        # carry_over_payouts and finisher rows are filled per horse
        # below.
        for key, value in prior_result.items():
            if key in ("finishers", "payouts", "dualSource"):
                continue
            if _empty_value(result.get(key)) and not _empty_value(value):
                result[key] = copy.deepcopy(value)
                changed = True
        # Finisher-level gaps: fill each horse's missing fields
        # (finishLabel, marginText, bodyWeight, winOdds,
        # last3FSeconds, ...) from the published row for the same
        # horse number.
        prior_by_no = {}
        for f in prior_result.get("finishers") or []:
            if isinstance(f, dict) and f.get("horseNumber") is not None:
                prior_by_no[f["horseNumber"]] = f
        for f in result.get("finishers") or []:
            if not isinstance(f, dict):
                continue
            pf = prior_by_no.get(f.get("horseNumber"))
            if not pf:
                continue
            for key, value in pf.items():
                if _empty_value(f.get(key)) and not _empty_value(value):
                    f[key] = copy.deepcopy(value)
                    changed = True
        if changed:
            healed.append(rid)
    if healed:
        print("STATIC_API_RESULT_ENRICHMENT_CARRYOVER", model.date,
              len(healed), sorted(healed))
    return healed


def reconcile_phantom_rosters(model: DayModel, out_dir: Path) -> list[str]:
    """Drop phantom duplicate roster rows from incoming details,
    and clear scratch markings the official result disproves.

    A phantom is the same horse name twice in one roster block
    under two numbers (a garbled racecard reading, stored once and
    then rebuilt forever).  The reconciliation is keyed by horse
    NAME with the official result as the identity authority — the
    detail's own result (after carry_over_results), else the
    published pack's — and mirrors the result-repair lane's
    reconciliation (arvexq.ingest.entry_reconcile), so a rebuild
    from stored facts cannot resurrect a phantom roster that the
    result lane has already accounted for.  A block without
    duplicate names is untouched, so clean days build byte-identical
    packs.  Returns the healed race ids.

    The flag pass applies the same authority to scratch markings:
    a horse the resolved result records with a finish position ran,
    so any ``scratched`` / scratch-status marking on its roster
    rows (stored wrongly by the morning collection and carried
    verbatim ever since) is cleared by name.  A horse the result
    records without a position — its own scratch accounting —
    keeps its marking.

    The numbering pass runs first, under the same authority: a
    roster with no duplicate names can still be wholly permuted
    (a garbled morning reading stored once and rebuilt forever),
    so when the roster's name set is exactly the resolved result's
    name set, the result's number/frame for each name is imposed
    on every roster block — rows keep their own materials, only
    identity fields move — and a genuine scratch's marking, lost
    the same way, is restored.
    """
    if not DATE_RE.match(model.date or ""):
        return []
    try:
        root = Path(__file__).resolve().parent.parent
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from arvexq.ingest.entry_reconcile import (
            finisher_names, reconcile_detail_numbers,
            reconcile_detail_roster, reconcile_finisher_flags,
            result_identity_map)
    except Exception:
        return []
    existing = model_from_existing_packs(out_dir, model.date)
    healed: list[str] = []
    for rid, detail in model.details.items():
        if not isinstance(detail, dict):
            continue
        truth = result_identity_map(detail.get("result"))
        authority_result = detail.get("result")
        if not truth:
            prior = existing.details.get(rid)
            if isinstance(prior, dict):
                truth = result_identity_map(prior.get("result"))
                if truth:
                    authority_result = prior.get("result")
        number_entries = reconcile_detail_numbers(
            detail, authority_result)
        if number_entries:
            healed.append(rid)
            print("STATIC_API_NUMBER_RECONCILE", model.date, rid,
                  json.dumps(number_entries, ensure_ascii=False))
        entries = reconcile_detail_roster(detail, truth or None)
        if entries:
            if rid not in healed:
                healed.append(rid)
            print("STATIC_API_ROSTER_RECONCILE", model.date, rid,
                  json.dumps(entries, ensure_ascii=False))
        flag_result = detail.get("result")
        if not finisher_names(flag_result):
            prior = existing.details.get(rid)
            if isinstance(prior, dict):
                flag_result = prior.get("result")
        flag_entries = reconcile_finisher_flags(detail, flag_result)
        if flag_entries:
            if rid not in healed:
                healed.append(rid)
            print("STATIC_API_FLAG_RECONCILE", model.date, rid,
                  json.dumps(flag_entries, ensure_ascii=False))
    if healed:
        print("STATIC_API_ROSTER_RECONCILED", model.date,
              len(healed), sorted(healed))
    return healed


def _block_available_count(block: Any) -> int:
    """Available-item count of one evidence block; -1 when it is not
    a block at all."""
    if not isinstance(block, dict):
        return -1
    items = (block.get("factors") or {}).get("items") or []
    return sum(1 for it in items
               if isinstance(it, dict) and it.get("available"))


def _evidence_available_count(horse: Any) -> int:
    """Available-item count of a horse's evidence block; -1 when the
    horse carries no block at all."""
    if not isinstance(horse, dict):
        return -1
    return _block_available_count(horse.get("researchEvidence"))


def _horse_has_past_runs(horse: Any) -> bool:
    if not isinstance(horse, dict):
        return False
    return any(isinstance(horse.get(k), list) and len(horse[k]) > 0
               for k in _PAST_RUN_KEYS)


class _PackStore:
    """Result-store substitute for margin completion: the model being
    built plus the packs already in ``out_dir`` — the same substitute
    the 2026-11-26 manual recovery used (the repository's own stored
    packs), resolved lazily per race so a clean day costs nothing."""

    def __init__(self, model: DayModel, out_dir: Path):
        self._model = model
        self._out_dir = out_dir
        self._cache: dict[str, Any] = {}

    def race(self, rid: Any) -> Any:
        rid = str(rid)
        if rid in self._cache:
            return self._cache[rid]
        detail = None
        own = self._model.details.get(rid)
        if isinstance(own, dict):
            detail = own
        else:
            path = self._out_dir / "race" / f"{rid}.json"
            if path.is_file():
                try:
                    body = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(body.get("detail"), dict):
                        detail = body["detail"]
                except Exception:
                    detail = None
        self._cache[rid] = detail
        return detail

    def day_ids(self, date: Any) -> list[str]:
        date = str(date)
        if date == self._model.date:
            return sorted(self._model.details.keys())
        path = self._out_dir / "day" / f"{date}.json"
        if path.is_file():
            try:
                body = json.loads(path.read_text(encoding="utf-8"))
                return [str(r.get("id")) for r in (body.get("races") or [])
                        if isinstance(r, dict) and r.get("id")]
            except Exception:
                pass
        return []


def _decoration_impl():
    """Import the analyze stage's decoration procedure, or None.

    The transitive closure of ``race_intelligence.attach_evidence``
    and ``margin_completion.complete_detail_margins`` is stdlib-only
    (verified 2026-11-26: 20 modules, no third-party imports), so the
    pack lanes — which run this script with setup-python only, no pip
    install — can import it from the checkout by putting the repo root
    on sys.path.  Returns None when the package is not importable in
    this environment; the caller records that in the residual report
    instead of failing the build.
    """
    root = Path(__file__).resolve().parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    try:
        from arvexq.prediction.margin_completion import (
            complete_detail_margins,
        )
        from arvexq.prediction.race_intelligence import attach_evidence
    except Exception:
        return None
    return complete_detail_margins, attach_evidence


def heal_missing_research_evidence(model: DayModel, out_dir: Path) -> dict:
    """Final-stage self-heal for the observed research evidence.

    Runs the analyze stage's own decoration procedure (margin
    completion from the stored packs, then ``attach_evidence``) on
    every detail that still has horses without an evidence block, or
    with a block whose items are all unavailable, whichever lane
    produced the payload.  A block with available items is never
    rewritten (the procedure recomputes every block, so pre-existing
    ones are snapshotted and restored verbatim); an empty block is
    replaced only when the recompute yields at least one available
    item for it, and is otherwise kept verbatim so the horse surfaces
    in the residual report below with its original block intact.
    Forecast / result content is never touched.  Idempotent: a detail
    whose horses all carry blocks with available items is left
    completely alone, and re-running on a detail whose empty blocks
    could not be filled reproduces the identical detail.

    Afterwards, every horse whose evidence still has zero available
    items is written to ``<out_dir>/evidence-residual/<date>.json``
    (committed with the packs by both publish paths), echoed to
    stdout, and — when any residual exists or the heal could not
    run — surfaced as a workflow warning and a job-summary section.
    The report file is written on every build, with an explicit
    ``residualCount: 0`` on clean days.  Never raises: the build
    continues, but the abnormality cannot pass silently.
    """
    report: dict[str, Any] = {
        "version": EVIDENCE_RESIDUAL_VERSION,
        "date": model.date,
        "healStatus": "not-needed",
        "healedRaces": [],
        "healErrors": [],
        "residualCount": 0,
        "residual": [],
    }
    if not DATE_RE.match(model.date or ""):
        return report
    targets = []
    for rid, detail in model.details.items():
        if not isinstance(detail, dict):
            continue
        if any(isinstance(h, dict) and _horse_number(h) > 0
               and _evidence_available_count(h) <= 0
               for h in detail.get("horses") or []):
            targets.append(rid)
    if targets:
        impl = _decoration_impl()
        if impl is None:
            report["healStatus"] = "unavailable-import"
            print("STATIC_API_EVIDENCE_HEAL_UNAVAILABLE", model.date,
                  len(targets), sorted(targets))
        else:
            complete_detail_margins, attach_evidence = impl
            store = _PackStore(model, out_dir)
            report["healStatus"] = "ok"
            for rid in sorted(targets):
                detail = model.details[rid]
                saved: dict[int, tuple[Any, Any]] = {}
                for h in detail.get("horses") or []:
                    no = _horse_number(h)
                    if no > 0 and isinstance(h.get("researchEvidence"), dict):
                        saved[no] = (copy.deepcopy(h["researchEvidence"]),
                                     copy.deepcopy(h.get("careerCoverage")))
                saved_version = detail.get("researchEvidenceVersion")
                saved_provenance = copy.deepcopy(detail.get("biasProvenance"))
                try:
                    try:
                        complete_detail_margins(detail, store.race,
                                                store.day_ids)
                    except Exception as exc:  # margins never block evidence
                        print("STATIC_API_EVIDENCE_HEAL_MARGIN_WARN",
                              rid, repr(exc))
                    attach_evidence(detail)
                except Exception as exc:
                    report["healErrors"].append(
                        {"raceId": rid, "error": repr(exc)})
                    print("STATIC_API_EVIDENCE_HEAL_ERROR", rid, repr(exc))
                    continue
                for h in detail.get("horses") or []:
                    no = _horse_number(h)
                    if no not in saved:
                        continue
                    saved_block, saved_coverage = saved[no]
                    if _block_available_count(saved_block) > 0:
                        # A block with available items is never
                        # rewritten by the recompute.
                        h["researchEvidence"] = saved_block
                        if saved_coverage is not None:
                            h["careerCoverage"] = saved_coverage
                    elif _evidence_available_count(h) <= 0:
                        # The block was empty and the recompute could
                        # not fill it either: keep the original block
                        # (and its careerCoverage) verbatim instead of
                        # the equally empty recomputation, so nothing
                        # about the horse changes and the residual
                        # report below speaks for it.
                        h["researchEvidence"] = saved_block
                        if saved_coverage is not None:
                            h["careerCoverage"] = saved_coverage
                    # Otherwise the recompute filled a previously
                    # empty block: keep the recomputed block and its
                    # careerCoverage as the heal.
                if saved_version is not None:
                    detail["researchEvidenceVersion"] = saved_version
                if saved_provenance is not None:
                    detail["biasProvenance"] = saved_provenance
                count = sum(1 for h in detail.get("horses") or []
                            if _horse_number(h) > 0
                            and isinstance(h.get("researchEvidence"), dict))
                if count:
                    detail["researchEvidenceHorses"] = count
                report["healedRaces"].append(rid)
    errored = {e["raceId"] for e in report["healErrors"]}
    for rid in sorted(model.details.keys()):
        detail = model.details[rid]
        if not isinstance(detail, dict):
            continue
        for h in detail.get("horses") or []:
            no = _horse_number(h)
            if no <= 0:
                continue
            avail = _evidence_available_count(h)
            if avail > 0:
                continue
            if report["healStatus"] == "unavailable-import":
                reason = "heal-unavailable"
            elif rid in errored:
                reason = "heal-error"
            elif avail < 0:
                reason = "missing-block"
            elif _horse_has_past_runs(h):
                reason = "zero-available-despite-past-runs"
            else:
                reason = "no-past-runs-or-trial-record"
            report["residual"].append({
                "raceId": rid, "horseNumber": no,
                "name": h.get("name"), "reason": reason})
    report["residualCount"] = len(report["residual"])
    body = dict(report)
    body["generatedAt"] = datetime.now(JST).isoformat(timespec="seconds")
    try:
        out_path = out_dir / "evidence-residual" / f"{model.date}.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        _write_if_changed(out_path, body)
    except Exception as exc:
        print("STATIC_API_EVIDENCE_RESIDUAL_WRITE_FAILED", repr(exc))
    if report["healedRaces"]:
        print("STATIC_API_EVIDENCE_HEAL", model.date,
              len(report["healedRaces"]), sorted(report["healedRaces"]))
    print("STATIC_API_EVIDENCE_RESIDUAL", model.date,
          "residual", report["residualCount"],
          "heal_status", report["healStatus"])
    if report["residualCount"] or report["healStatus"] not in ("ok", "not-needed"):
        names = ", ".join(
            f"{r['raceId']}#{r['horseNumber']} {r.get('name') or ''} ({r['reason']})"
            for r in report["residual"][:20])
        print(f"::warning::researchEvidence residual "
              f"{report['residualCount']} horse(s) on {model.date} "
              f"(heal={report['healStatus']}): {names}")
        summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_file:
            try:
                with open(summary_file, "a", encoding="utf-8") as fh:
                    fh.write(f"\n### ⚠ researchEvidence residual: "
                             f"{report['residualCount']} horse(s) "
                             f"({model.date})\n\n")
                    fh.write(f"healStatus: {report['healStatus']}; "
                             f"healedRaces: {len(report['healedRaces'])}; "
                             f"detail: `evidence-residual/{model.date}.json` "
                             f"in the pack tree\n\n")
                    for r in report["residual"][:50]:
                        fh.write(f"- {r['raceId']} #{r['horseNumber']} "
                                 f"{r.get('name') or ''} — {r['reason']}\n")
            except Exception:
                pass
    return report


def _canonical(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _strip_stamps(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_stamps(v) for k, v in obj.items() if k != "generatedAt"}
    if isinstance(obj, list):
        return [_strip_stamps(v) for v in obj]
    return obj


def _write_if_changed(path: Path, body: dict) -> bool:
    """Writes body unless the existing file is canonically identical
    (ignoring generatedAt stamps at any depth).  Returns True when written."""
    if path.is_file():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if _canonical(_strip_stamps(old)) == _canonical(_strip_stamps(body)):
                return False
        except Exception:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")) + "\n",
                    encoding="utf-8")
    return True


def build(model: DayModel, out_dir: Path, generated_at: str,
          with_day_full: bool = False, prune_days: int | None = None) -> dict:
    if not DATE_RE.match(model.date or ""):
        raise ValueError(f"invalid or missing date: {model.date!r}")
    races = sorted(model.summaries.values(), key=_sort_key)
    race_ids = [str(r["id"]) for r in races]
    detail_ids = sorted(model.details.keys())
    missing = [rid for rid in race_ids if rid not in model.details]
    analysis_count = sum(1 for rid in detail_ids if model.analysis_ready.get(rid))
    complete = bool(races) and not missing
    changed = 0

    # Day-listing shrink guard (2026-12-03 incident): official entries
    # for a date stand up progressively, so an early full build can see
    # only a fraction of the day (e.g. 2 of 36 races).  Replacing the
    # published day listing with that partial build made downstream
    # consumers (the morning compose) treat the partial day as the
    # whole day.  The listing therefore never shrinks: when an existing
    # day pack lists more races than the incoming build, the existing
    # listing (and its index entry) is kept verbatim and the block is
    # reported loudly.  Detail packs for the races the incoming build
    # does carry are still refreshed below, and the existing races'
    # detail packs stay on disk untouched.
    day_path = out_dir / "day" / f"{model.date}.json"
    existing_race_count = 0
    if day_path.is_file():
        try:
            existing_day = json.loads(day_path.read_text(encoding="utf-8"))
            existing_race_count = len(existing_day.get("races") or [])
        except Exception:
            existing_race_count = 0
    shrink_blocked = existing_race_count > len(races)
    if shrink_blocked:
        print(f"STATIC_API_DAY_SHRINK_BLOCKED date={model.date} "
              f"existing={existing_race_count} incoming={len(races)} "
              f"— keeping the larger existing day listing")

    day_body = {
        "version": VERSION, "source": "static-json", "generatedAt": generated_at,
        "ok": True, "date": model.date, "races": races, "details": [],
        "raceCount": len(races), "detailCount": 0, "analysisCount": 0,
        "venues": sorted({str(r.get("track")) for r in races if r.get("track")}),
        "missing": [], "complete": bool(races), "displayComplete": bool(races),
    }
    if not shrink_blocked and _write_if_changed(day_path, day_body):
        changed += 1

    details_sorted = [model.details[rid] for rid in detail_ids]
    if with_day_full:
        full_body = {
            "version": VERSION, "source": "static-json", "generatedAt": generated_at,
            "ok": True, "date": model.date, "races": races, "details": details_sorted,
            "raceCount": len(races), "detailCount": len(details_sorted),
            "analysisCount": analysis_count, "missing": missing,
            "complete": complete, "displayComplete": complete,
            "analysisComplete": complete and analysis_count >= len(races),
        }
        if _write_if_changed(out_dir / "day-full" / f"{model.date}.json", full_body):
            changed += 1

    for rid in detail_ids:
        payload = copy.deepcopy(model.details[rid])
        # view=display strips this field server-side; mirror that exactly.
        payload.pop("massFeatureSnapshot", None)
        # The API's odds rows never carry the race id; strip it so the
        # static body matches the response shape field-for-field.
        odds_rows = [{k: v for k, v in o.items() if k not in ("race_id", "raceId")}
                     if isinstance(o, dict) else o for o in (model.odds.get(rid) or [])]
        race_body = {
            "version": VERSION, "source": "static-json", "generatedAt": generated_at,
            "ok": True, "race_id": rid,
            "summary": {"id": rid, "date": payload.get("date") or model.date,
                        "track": payload.get("track"),
                        "raceNumber": payload.get("raceNumber")},
            "detail": payload,
            "analysis_ready": bool(model.analysis_ready.get(rid)),
            "detail_updated_at": model.detail_updated_at.get(rid),
            "odds": odds_rows,
        }
        if _write_if_changed(out_dir / "race" / f"{rid}.json", race_body):
            changed += 1

    index_path = out_dir / "index.json"
    index = {"version": VERSION, "dates": {}}
    if index_path.is_file():
        try:
            old_index = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(old_index.get("dates"), dict):
                index = old_index
        except Exception:
            pass
    index["version"] = VERSION
    index["generatedAt"] = generated_at
    # Under a blocked shrink the index entry must keep pointing at the
    # larger existing listing, not at this build's smaller race set.
    if not (shrink_blocked
            and (index["dates"].get(model.date) or {}).get("raceCount", 0) > len(races)):
        index["dates"][model.date] = {
            "raceCount": len(races), "detailCount": len(details_sorted),
            "generatedAt": generated_at, "raceIds": detail_ids,
        }
    pruned = 0
    if prune_days is not None:
        from datetime import date as _date, timedelta
        try:
            built = _date.fromisoformat(model.date)
            cutoff = (built - timedelta(days=prune_days)).isoformat()
            for old_date in sorted(list(index["dates"].keys())):
                if old_date >= cutoff or old_date == model.date:
                    continue
                entry = index["dates"].pop(old_date)
                for sub in ("day", "day-full"):
                    f = out_dir / sub / f"{old_date}.json"
                    if f.is_file():
                        f.unlink()
                        pruned += 1
                for rid in entry.get("raceIds") or []:
                    f = out_dir / "race" / f"{rid}.json"
                    if f.is_file():
                        f.unlink()
                        pruned += 1
        except ValueError:
            pass
    if _write_if_changed(index_path, index):
        changed += 1

    return {"date": model.date, "races": len(races), "details": len(details_sorted),
            "missing": missing, "skippedBanei": model.skipped_banei,
            "shrinkBlocked": shrink_blocked,
            "changedFiles": changed, "prunedFiles": pruned}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True,
                   help="lane payload JSON file (sync payload / official snapshot / full day response)")
    p.add_argument("--out-dir", default="arvexq/ui/static/api-static")
    p.add_argument("--with-day-full", action="store_true",
                   help="also write day-full/<date>.json (local/audit use; too large to deploy)")
    p.add_argument("--prune-days", type=int, default=None,
                   help="drop packs older than N days (from the built date) out of the tree")
    p.add_argument("--merge-existing", action="store_true",
                   help="overlay the input on the packs already in --out-dir "
                        "for the same date (for delta payloads that carry "
                        "only updated races)")
    args = p.parse_args()

    generated_at = datetime.now(JST).isoformat(timespec="seconds")
    try:
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        model = detect_model(payload)
        if args.merge_existing and DATE_RE.match(model.date or ""):
            base = model_from_existing_packs(Path(args.out_dir), model.date)
            if base.summaries or base.details:
                model = merge_models(base, model)
        # A full (or tombstone-carrying delta) build must not strip
        # the sealed forecast blocks of races published by earlier
        # runs: carry them over from the existing packs first.
        carry_over_forecast_blocks(model, Path(args.out_dir))
        # Same rule for the observed final results: a facts rebuild
        # carries no result at all, so without this carry-over a
        # full build of an already-run day rewrites resulted races
        # back to their pre-race state (result wiped, phantom
        # roster restored — 2026-11-28 Kyoto 9R).
        carry_over_results(model, Path(args.out_dir))
        # Same rule one level down: a facts lane can carry the final
        # finish order without the payout table the result lane
        # published, and its block then counts as "result content"
        # above and wins wholesale — payouts included in the loss.
        # Graft the published payouts back when the finish order is
        # identical (2026-12-02 大井 payout wipe).
        carry_over_payouts(model, Path(args.out_dir))
        # Same rule for the rest of the result block: the slim shape
        # also drops nonFinishers and the finisher detail fields, so
        # fill every gap from the published block when the finish
        # order is identical (2026-12-03 nonFinishers wipe).
        carry_over_result_enrichment(model, Path(args.out_dir))
        # And for the roster itself: phantom duplicate rows (the
        # same horse under two numbers) are dropped by name, with
        # the official result as the identity authority, before any
        # name-keyed graft below reads the roster.
        reconcile_phantom_rosters(model, Path(args.out_dir))
        # Same rule for the observed research evidence: lane payloads
        # carry it only when the analyze stage decorated the race in
        # that run, so without this graft the first undecorated build
        # of the day erases the evidence for every race and the app
        # renders all horses as unevaluated.
        carry_over_research_evidence(model, Path(args.out_dir))
        # Same rule for career history: a payload whose collection
        # only refreshed recent form must not shrink the full career
        # the packs already store for a horse.
        carry_over_career_history(model, Path(args.out_dir))
        # Same rule for the day rows' raceStatus: a build whose
        # payload summaries predate the races must not blank the
        # status the result lane already published for them.
        carry_over_day_statuses(model, Path(args.out_dir))
        # Final stage: a race no lane ever decorated has nothing for
        # carry-over to restore, so run the decoration procedure here,
        # at the one point every lane's packs pass through, and report
        # any horse that still ends up evidence-empty instead of
        # letting the day publish silently unevaluated.
        heal_missing_research_evidence(model, Path(args.out_dir))
        # Same point, same reason, for the career summary: the history
        # carry-over above restores full histories (and their audits)
        # into details whose readiness summary was computed from the
        # thin five-run view, so re-derive the summary from the
        # assembled detail before the packs are written (主因C,
        # 2026-12-01 大井8R・金沢6R: 7 horses whose audit was
        # complete while readiness stayed blocked at observed=5).
        refresh_career_readiness(model)
        # Same point for the stable comments: the collection lane
        # stores them as a material file, no lane payload carries
        # them, so graft them onto the assembled JRA details here —
        # the one point every lane's packs pass through — or the
        # app and the per-horse diagnosis never see them.
        attach_stable_comments(model, Path(args.out_dir))
        # Same point for the speed index and the keibabook
        # training material: both live only as material files,
        # so graft them onto the assembled JRA details here too,
        # or the app never sees the numbers and the training
        # reading the original model used.
        attach_speed_index(model, Path(args.out_dir))
        attach_training(model, Path(args.out_dir))
        # Same point for the NAR official material: the
        # keiba.go.jp horselist lives only as a material file,
        # so graft it onto the assembled NAR details here too,
        # or the app never sees the weights and records the
        # official download carries for local racing.
        attach_nar_official(model, Path(args.out_dir))
        # Same point for the race grade: netkeiba's own grade
        # notation lives only in the collection lane's race-details
        # material, so graft it onto the assembled details and day
        # rows here, or the scope builder and the posting lane keep
        # guessing the graded category from abbreviated titles and
        # miss races like 阪神JF / カペラS.
        attach_race_grade(model, Path(args.out_dir))
        # Same point for the original view: the only original
        # the packs carry is the morning's horse-by-horse
        # researched reading, committed as a data file and
        # grafted here.  The computed four-pillar approximation
        # is NOT attached (abolished as a fallback, 2026-12-06):
        # a race the reading has not covered has no original.
        # First, though, restore any original already published
        # in the packs for races the incoming model carries
        # without one, so the attach's strip rule (which guards
        # against computed stand-ins) cannot un-publish it when
        # this run's checkout lacks the reading file.
        carry_over_original_blocks(model, Path(args.out_dir))
        attach_researched_original(model, Path(args.out_dir))
    except Exception as e:  # fail soft: keep the last good packs deployed
        print(f"STATIC_API_INPUT_FAILED {e!r}")
        return 2

    try:
        result = build(model, Path(args.out_dir), generated_at,
                       with_day_full=args.with_day_full, prune_days=args.prune_days)
    except Exception as e:
        print(f"STATIC_API_BUILD_FAILED {e!r}")
        return 2
    print("STATIC_API_SAVED", result["date"], "races", result["races"],
          "details", result["details"], "missing", len(result["missing"]),
          "skipped_banei", result["skippedBanei"],
          "shrink_blocked", result["shrinkBlocked"],
          "changed_files", result["changedFiles"],
          "pruned_files", result["prunedFiles"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
