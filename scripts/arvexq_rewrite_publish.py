#!/usr/bin/env python3
"""Build rewrite-engine forecasts from local facts and emit pack payloads.

The GitHub Actions lane reads the collection lane's local day file and
the committed static packs, computes forecasts, and emits a payload for
the static API pack builder. It does not read from or write to a remote
race API. Forecast changes pass through
``arvexq_protect_sync.protect_detail`` to preserve seals, career
archives, and revision chains.

The listing and fresh facts come from the collection lane's local day
file (persisted-facts.json: {date, races, details}); previously
published state comes from committed static packs
(arvexq/ui/static/api-static/race/<id>.json). Each product is verified
against the lane's own local sealed snapshot before being emitted as
rewrite-publish-payload-<date>.json for the calling workflow to merge
into the packs.

The stored detail the build consumes is reconstructed with
protect_detail(prior pack detail, fresh facts detail), so the
forecast-owned blocks, lane marker, and revision chains survive.
Pack details pass
through the display projection, which renames predictionStatus
to the projection's vocabulary; when a pack detail carries this
lane's own marker and its receipt chain verifies against the
stored unified forecast, the stored status spelling is restored
before the merge (see _deproject_pack_detail), because the
freeze decision keys on it. Surgical revisions restore their pristine
sidecar only from the verified local snapshot; if it is missing, the
revision fails closed.

Facts (entries, careers, results, odds) are never authored here; the
engine configuration is the frozen lane configuration shared with the
pre-off sealing lane (rewrite/analysis/lane_config.py), so what the app
displays is exactly what the sealed forward record later grades.

Forecast freeze (adopted 2026-11-01 after the intraday marks-drift
incident, see goals/arvexq/hidden_files/
marks-drift-investigation-20261101.md): once a race has been published
ready by this lane, later cycles never recompute or overwrite its
forecast — late-arriving input backfill must not move a forecast that
is already on sale. The exceptions are a roster change (a scratch
or an added runner), which re-issues that race alone and stamps the
revision into preparedMeta.rewritePublish.revision; the surgical
place-EV upgrade (2026-11-04): a forecast frozen on the v9b lane
WITHOUT placeExpectedValues, only because the upstream sync did not
yet carry place （複勝） odds, is re-issued once — stamped kind
"place-ev-upgrade" — when the current payload carries an observed
place range for every active runner and the post is still at least
60 minutes away; the re-issue is surgical (stored probabilities,
marks and tickets are kept; only the place side and the combined-gate
注 overlay are added), and a race already carrying
placeExpectedValues is final; the surgical ticket upgrades
(ticket-R24, 2026-11-08, and ticket-pool4 for NAR): a forecast frozen
with a superseded trifecta formation is re-issued once with ONLY the
trifecta recommendation narrowed to the current formation's subset
of the very same stored combinations — the forecast, marks,
probabilities, odds and every other ticket kind are kept
byte-for-byte; and the odds-free upgrade (2026-11-30 — see
_oddsfree_upgrade_info and the retirement note below): a forecast
frozen on a retired lane before its date's materials records landed
is re-issued once on the materials-only lane, and a forecast whose
day record was replaced after issuance is re-issued once on the
replacement record (the stamp's recorded record hash differs from
the current record's). (The full-rebuild
exceptions that moved races between the retired stack's stages —
lane, blend, env-repair, decay, nk-materials, career, guard and
fresh-blend upgrades — and the v8-extras first-publication deferral
were deleted with that stack on 2026-11-30.) Publications stamped
under the previous model version stay frozen across the version
bump. Frozen state is recognised from the stored detail itself (the
lane marker plus the receipt roster recorded in the unified
forecast); if that state cannot be read consistently the cycle fails
closed and does not overwrite.

Debut lane (2026-11-28, user instruction: first-starters races
carry usable material — training grades, press marks, comments —
so they get a forecast too): a debut race has no past-run
evidence, the ability layer scores nobody, and the v1 fallback
can only answer "insufficient-scored-runners", so until now the
segment never published at all. The debut lane's declared prior
is the market itself: when the current payload carries a real
win odd (> 1.0) for every active runner, the race is published
on the market-implied vector (inverse odds, normalised —
forecast.forecast_debut_market), and the publication is
stamped abilityLane "debut-market" with a debutMarket record of
what the base stood on. Until the market is complete the race
DEFERS: it is never first-published on a partial market, and
the probabilities stay labelled "uncalibrated-prior" — the
market is a prior for this segment, not a calibrated model,
and no runner carries an ability score. Since 2026-11-30 the
market vector is final: the nk-materials adjustment and the
override guard that used to be layered onto it were deleted
with the old forecast routes. The v8 extras are never read
for the segment
— their debut entries carry no ability evidence, and their
horse-number keys are known to drift from the race card, so
every join on this lane keys on the card's own numbers.

Retired forecast routes deleted (2026-11-30, user order
"やから古いやつは削除しろよ。残しながらやるからこんなんなるんやん"
— do not keep the old method alongside the new one): the
forecast composition that issued probabilities until
2026-11-29 — the v9b post-processing (temperature + market
blend over the v8/v1 vector) and the clean-forecast
foundation (clean-forecast-v5: netkeiba forecast odds as the
base, the measured corrections, the popularity-band
calibration), plus the override guard that could follow it —
no longer exists in this build, and neither do the freeze
exceptions that moved races between its stages (lane / blend
/ env-repair / decay / nk-materials / career / guard /
fresh-blend upgrades). What issues a probability now is
exactly: the materials-only lanes (oddsfree-nar-v2 /
oddsfree-jra-v2, over the ability scaffolding), the debut
lane for all-first-starter races, and nothing else.

Odds-marks stage (2026-12-05, user order): the 2026-12-04
verification of the 2026-12-02..04 publications measured the
materials-only marks trailing the morning market (◎ win rate
39.3% for the issued marks vs 47.6% for the win-odds order on
the 84 fully covered races), so from the 2026-12-05 issuance a
race whose payload carries a real win odd for every active
runner is issued on the market-implied vector instead: the
ranking was the win-odds order with the materials model
reordering runners inside a narrow odds band (odds-marks-v1);
from the 2026-12-06 user order the stage issues the pure
market vector (odds-marks-v2): the ranking is exactly the
win-odds order and every runner stands on its own
market-implied probability — the materials model no longer
reorders anything. The
publication is stamped preparedMeta.rewritePublish.oddsMarks
(see _market_marks_rebuild). The stamp also preserves the
materials-only vector the stage replaced
(oddsMarks.engineProbabilities: every runner's win and top-3
probability exactly as the lane issued them) and, since the
2026-12-06 chain-audit fix (F4), the consumed win-odds vector
itself (oddsMarks.marketOdds, with oddsMarks.marketOddsSha256)
— the payload's odds rows are refreshed in place by later
cycles, so source and update time alone could not prove
afterwards which odds an issued probability was derived from.
The bet-plan comparison that justified the stage — run on
only 89 races (2026-12-02..04, NAR) before it went live —
keeps accumulating evidence: the nightly odds-marks shadow
(scripts/arvexq_odds_marks_shadow.py) rebuilds the plan the
engine vector would have issued and scores both plans against
the settled payouts, in rewrite/data/odds_marks_shadow/.
Recording only: the preserved vector never feeds back into
marks, tickets or the plan of any publication. A race without a complete real
market keeps the materials-only vector exactly as before —
the market never moves a partial field. The debut lane
already stands on the market and is untouched by the stage. A NAR or
JRA flat race the materials lane does not apply to is not
published (the no-fallback rule above), and a jumps race is
not published either — the exclusion that used to be a
records/posts convention is structural here now. The
day-ahead consequence is intended: the previous evening's
publish runs find no materials records for the date yet, so
they publish nothing for it; the date's races are first
published by a run after the records land, and only then
does the freeze begin to hold them. The one full-rebuild
freeze exception that remains is the odds-free upgrade (see
_oddsfree_upgrade_info): it exists for publications frozen
on a retired lane before their date's records landed — in
practice the 2026-11-30 day-ahead publications — and, since
the record-hash extension of the same day, for publications
whose date's day record has been REPLACED since they were
issued (a corrected materials record, e.g. Tokyo 12R's
newspaper on 2026-11-30): the applied stamp records the
hash of the record it scored, and a differing current hash
qualifies the race for exactly one re-issue on the new
record.

Odds-marks upgrade (2026-12-05, user order): the odds-marks
stage above runs only on the full-build path, so a race first
published by an early cycle whose odds fetch came back
incomplete froze on the materials vector even when the
complete market reached the payload in a later pre-post
cycle. The 2026-12-04 coverage measurement (259 morning
packs, 2026-11-29..12-04) found 25 races with no market at
all in the pack and 8 more partial; the no-market misses
concentrated in Kanazawa / Mizusawa / Kochi / Saga, whose
netkeiba markets populate race by race through the morning
(the same build that stamped 06:46 on their covered races
came back empty for the rest). A frozen publication that
does not yet carry the applied oddsMarks stamp re-issues
exactly once through the full build when the payload now
carries a complete real market (see
_odds_marks_upgrade_info); the re-issue is stamped as a
revision of kind "odds-marks-upgrade", and a rebuild that
does not land the stage keeps the frozen forecast, exactly
as the odds-free upgrade keeps it when its lane does not
apply.

Supply visibility (2026-11-12): the deferral deadline is also the
hole the 2026-11-12 incident fell through — the extras export had
stopped the night before, so at 06:00 every one of the day's 48
races published on the v1 fallback and NOBODY NOTICED until the
evening; the run summary said nothing about the missing material.
publish_date now grades its own supply from
the lanes the run leaves races standing on: the counts carry
v1Fallback (races standing on the v1 fallback), extrasPresent
(whether the date's v8 extras file exists at all) and supplyAlert
("none" / "partial" / "all"). When EVERY served race stands on the
fallback, the run prints a SUPPLY ALERT line plus the alert record
as JSON (both land in publish-run.log, which the audit artifact
uploads) and writes supply-alert-<date>.json beside the run. A
partial fallback prints a SUPPLY WARNING naming the races.
Since 2026-11-15 the grading also covers the total-outage shape
the old scopes called "none" and passed over in silence: target
races exist but the run leaves NOTHING standing (every race
deferred or skipped — the 2026-11-14/15 mornings). That grades
"none-served" and carries the same alert.

Usage:
  python3 scripts/arvexq_rewrite_publish.py --local-input [--date YYYY-MM-DD ...] [--dry-run]

Without --date, builds today's and tomorrow's payloads (JST).
--dry-run builds and self-verifies every product without emitting
the static-pack payload.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rewrite.analysis.forecast import (  # noqa: E402
    forecast_debut_market, forecast_race)
from rewrite.analysis.lane_config import LANE_BETA, LANE_WEIGHTS  # noqa: E402
from rewrite.analysis.pace import (  # noqa: E402
    forecast_pace, load_jockey_stats)
from rewrite.analysis.shadow_v8 import WEIGHTS as V8_WEIGHTS  # noqa: E402
from rewrite.analysis.shadow_v8 import (  # noqa: E402
    NAR_EVIDENCE_DECAY_K, forecast_race_v8)
from rewrite.analysis.nk_materials import (  # noqa: E402
    parse_materials_payload)
from rewrite.analysis.bias_pace import (  # noqa: E402
    BIAS_PACE_VERSION, compute_same_day_bias, overlay_bias_on_pace)
from rewrite.analysis.tickets import generate_tickets  # noqa: E402
from rewrite.analysis.master_v1 import master_candidate  # noqa: E402
from rewrite.analysis.pace_scenario_freq import (  # noqa: E402
    load_scenario_history, scenario_frequency_for)
from rewrite.analysis.master_bets import ticket_styles  # noqa: E402
from rewrite.data.normalize import normalize_race  # noqa: E402
from rewrite.output.api_shape import (  # noqa: E402
    MODEL_VERSION, PROBABILITIES_CALIBRATED, race_payload)

JST = ZoneInfo("Asia/Tokyo")
# Ticket kinds the grouped issuance may emit (2026-12-02,
# user-ordered engine repair): 3連複 and 3連単 are excluded.
# Measured on the issued plans of 2026-11-26..30 (229 races
# with payouts), the grouped plan returned 61.7% overall,
# with the trifecta at 45.2% (3,300 points) and the trio at
# 65.7% (1,792 points) dragging it down; excluding both
# triple kinds lifts the same plan to 74.7%. The only
# trifecta the issued plan may still carry is the small
# conditional one in _recommended_plan below (user order
# 2026-12-02, "たまには3連単"), whose selection the NAR
# market cap in clean_forecast repairs: simulated on the
# 306 marked races with payouts of 2026-11-21..12-02, it
# returned 67.8% on uncapped probabilities but 94.0% on
# capped ones, lifting the plan 82.1% -> 87.7%.
COMBO_KINDS = {"wide": "ワイド", "quinella": "馬連", "exacta": "馬単"}
SCRATCH_STATUSES = {"出走取消", "競走除外", "欠場"}

# v8 cutover (adopted 2026-11-01 after the first forward verdict:
# same-137 logloss v1 2.1492 vs v8 2.0145, 95%CI for the difference
# [-0.1924, -0.0718]). Races dated on/after V8_CUTOVER_DATE use the
# v8 ability layer (margin-weighted Elo + speed index v2) when the
# shadow lane's exported extras exist for the race; races in segments
# without a v8 candidate, races without extras, and any v8 forecast
# that does not come back "ok" fall back to the frozen v1 lane
# configuration above. The pre-off sealing lane is unchanged and
# keeps sealing the frozen v1 series.
#
# Ordering note (2026-11-02 incident, guards since retired):
# next-day races are collected by the evening prefetch and
# first-published around 21:00, but the extras file is exported
# by the shadow-seal job at ~21:40, so a whole day could freeze
# on the v1 lane before its extras landed. The two guards that
# closed that trap (the v8-extras deferral and the lane upgrade)
# were deleted with the old forecast routes on 2026-11-30: the
# extras now only feed the ability scaffolding, and a race is
# published only when its materials-only lane applies, so a
# late extras file can no longer lock a degraded forecast in.
V8_CUTOVER_DATE = "2026-11-01"
V8_EXTRAS_DIR = ROOT / "rewrite" / "data" / "v8_extras"
V8_ABILITY_MODEL_VERSION = "arvexq-v8-elo-speed2-fitted"
V8_ABILITY_STATUS = "rewrite-ability-elo-speed2-v8"

# v9b lane label (retired as a forecast route on 2026-11-30):
# the v9b post-processing (temperature + market blend over the
# v8 vector) and the clean-forecast foundation that succeeded
# it are deleted from this build. The label survives only as a
# marker value: publications frozen before the deletion carry
# abilityLane "v9b-cal-market", the freeze keeps them frozen
# (the previous model version stays recognised below), and the
# surgical place-EV upgrade still gates on the label for those
# stored publications. No new publication takes this lane.
PREVIOUS_MODEL_VERSION = "arvexq-rewrite-v2-elo-speed2"
V9B_LANE = "v9b-cal-market"
# Stored-publication pin (no route uses this): the sealed restore
# mirrors this v9b ability status for the v9b-era publications it restores.
V9B_ABILITY_STATUS = "rewrite-ability-elo-speed2-v9b"

# Debut lane (2026-11-28, user instruction — see the module
# docstring): a first-starters-only race stands on the market
# itself as its declared prior — and, since the clean-forecast
# path was deleted on 2026-11-30, as its final vector: no
# materials stage moves it any more. The lane label
# is deliberately distinct from "v1-prior": the supply grading
# counts only "v1-prior" as fallback, and a debut publication is
# not a degraded flat forecast — it is the segment's own lane,
# with no ability score for any runner and the probabilities
# labelled "uncalibrated-prior" (the forecast layer's own
# PROBABILITY_STATUS, never the v9b calibrated label).
DEBUT_LANE = "debut-market"
DEBUT_ABILITY_MODEL_VERSION = "arvexq-debut-market-prior"
DEBUT_ABILITY_STATUS = "rewrite-ability-market-prior-debut"

# F1 evidence decay, NAR only (2026-11-12, user instruction after
# the development evaluation on research branch
# research/f1-evidence-decay-20261112: 331 NAR races, all six
# headline metrics improved for the runs-k2 candidate, ◎ win rate
# +2.42pt, date-cluster 95% CI +0.53..+4.05; the same evaluation
# showed no improvement — if anything harm — on JRA, so JRA is
# never decayed). On the v8 lane, a NAR race's raw ability scores
# are shrunk toward the scored-field mean by evidence reliability
# n / (n + k), k = NAR_EVIDENCE_DECAY_K, inside forecast_race_v8
# (which also gates on Segment.NAR itself). The lane and the model
# version do NOT move: the decay is an ability-layer change, so it
# is labelled where the ability layer is labelled — the sealed
# product's abilityModelVersion gains a "-nar-decay2" suffix on
# decayed races (stamped before the receipt hash, like the v9b
# label), and the lane marker records the same fact. Races already
# frozen keep their frozen forecast untouched; the decay reaches
# only races first-published (or re-issued) after this change.
NAR_DECAY_V8_ABILITY_MODEL_VERSION = (
    V8_ABILITY_MODEL_VERSION + "-nar-decay2")


# netkeiba materials file (standing input): the forward
# collection's materials, normalised into
# rewrite/data/nk_materials/<date>.json (see
# scripts/arvexq_nk_materials_build.py for the format). In this
# build the file feeds exactly one thing: the same-day bias
# pace overlay (display only — see _bias_pace_overlay). The
# probabilities themselves come from the materials-only lanes
# below, which read their own per-date records files
# (rewrite/data/oddsfree_nar/ and rewrite/data/oddsfree_jra/).
# The integrated-evaluation adjustment and the clean-forecast
# foundation that used to consume this file inside the build
# were deleted on 2026-11-30 with the rest of the old forecast
# routes; the file's own history lives with its builder and
# adapter (rewrite/analysis/nk_materials.py).
NK_MATERIALS_DIR = ROOT / "rewrite" / "data" / "nk_materials"
NK_MATERIALS_CUTOVER_DATE = "2026-11-17"

# Odds-free NAR lane (oddsfree-nar-v2, adopted 2026-11-29 by user
# order, effective from the 2026-11-30 issuance): for NAR races on
# or after the cutover whose saved netkeiba materials pass the
# lane's completeness gate, the probability vector is REPLACED by
# the materials-only model (arvexq/prediction/oddsfree_nar.py) —
# no odds anywhere in its features. There is NO fallback (the
# incumbent-lane fallback was abolished 2026-11-30 by user order):
# a race that fails the gate, a race whose date has no materials
# records file, and a race the lane errors on are NOT published
# at all — the build returns the gate reason and the per-signal
# coverage as the run's SKIP record for the race, and no pack,
# marks or tickets are produced for it. A runner the materials
# record does not cover likewise blocks the race's publication
# outright. A gate-passing publication is stamped in
# preparedMeta.rewritePublish.oddsfreeNar. The lane arms per
# date: it acts only when the date's records file exists under
# rewrite/data/oddsfree_nar/ (built pre-off by
# scripts/arvexq_oddsfree_nar_build.py).
ODDSFREE_NAR_CUTOVER_DATE = "2026-11-30"
# Odds-free JRA lane (oddsfree-jra-v2, adopted 2026-11-29 by user
# order, effective from the 2026-11-30 issuance): the JRA twin of
# the lane above. For JRA flat races on or after the cutover whose
# saved netkeiba materials pass the lane's completeness gate, the
# probability vector is REPLACED by the materials-only model
# (arvexq/prediction/oddsfree_jra.py) — newspaper marks, pace
# percentiles and the recovered course person win rates; no odds
# anywhere in its features. Like the NAR lane there is NO
# fallback (abolished 2026-11-30 by user order): a race that
# fails the gate, a race whose date has no materials records
# file, and a race the lane errors on are NOT published at all —
# the gate reason and the per-signal coverage are the run's SKIP
# record for the race. A runner the materials record does not
# cover likewise blocks the race's publication outright. A
# gate-passing publication is stamped in
# preparedMeta.rewritePublish.oddsfreeJra. The lane arms per
# date: it acts only when the date's records file exists under
# rewrite/data/oddsfree_jra/ (built pre-off by
# scripts/arvexq_oddsfree_jra_build.py). Debut races keep their
# dedicated lane and jumps races stay excluded, as before.
ODDSFREE_JRA_CUTOVER_DATE = "2026-11-30"
# Odds-marks stage (2026-12-05, user order — see the module
# docstring): on the full-build path, a NAR or JRA flat race
# dated on/after the cutover whose payload carries a real win
# odd (never a forecast odd) for every active runner is issued
# on the market-implied vector. odds-marks-v1 kept the market's
# probability mass but let the materials model's own order
# decide inside a band whose far edge was within 1.15 of the
# band's shortest odds; odds-marks-v2 (2026-12-06, user order:
# issue on the market alone) issues the pure market vector:
# the ranking is exactly the win-odds order and every runner's
# strength is its own market-implied probability. A race
# without a complete real market is issued on the
# materials-only vector, unchanged.
# The cutover was set to 2026-12-05 when the stage landed and
# was brought forward to 2026-12-04 by user order on the day
# itself, so the still-unrun races of 2026-12-04 convert
# through the upgrade path below.
ODDS_MARKS_VERSION = "odds-marks-v2"
ODDS_MARKS_CUTOVER_DATE = "2026-12-04"


def _oddsfree_coverage_text(coverage) -> str:
    """One-line per-signal coverage for a not-published record.

    The odds-free lanes' gate outcomes are recorded on the publish
    run's SKIP line (an unpublished race has no pack to stamp), so
    the coverage that decided the gate is rendered into that line:
    "nk_avg5=1.0, pace_c3_pct=0.4, press_all=0.0". A lane outcome
    without coverage (no record, no records file) reads
    "unavailable"."""
    if not isinstance(coverage, dict) or not coverage:
        return "unavailable"
    return ", ".join(f"{k}={coverage[k]}" for k in sorted(coverage))


def _nar_marks_by_morning_odds(forecast, win_odds: dict, old: dict):
    """2026-12-13 (owner: 本番の性能をあげる; goal: ◎ in the top 3 and
    the rest of the top 3 inside the marks).  On 428 NAR races
    (2026-11-29..12-12) the issued ◎ beat the morning favourite
    (◎ top-3 74.1% vs 70.8%) but ○▲△☆ covered the top 3 worse than
    the morning odds order: all-top-3-inside-the-marks 36.2% -> 40.4%
    with ◎ kept and ○▲△☆ = the four shortest prices at publish time.
    NAR only (JRA marks were already better than the odds order).
    Off with ARVEXQ_NAR_MARKS_BY_ODDS=off.  Probabilities and every
    other field are unchanged; only the mark symbols move."""
    import dataclasses
    if os.environ.get("ARVEXQ_NAR_MARKS_BY_ODDS", "on") == "off":
        return forecast
    if str(old.get("circuit") or old.get("id", "")[:3]) != "nar":
        return forecast
    runners = list(forecast.runners)
    honmei = next((r.number for r in runners if r.mark == "◎"), None)
    field = {r.number for r in runners}
    priced = {n: float(o) for n, o in (win_odds or {}).items()
              if n in field and o and float(o) > 1}
    if honmei is None or len(priced) < 5:
        return forecast
    rest = [n for n in sorted(priced, key=lambda n: (priced[n], n)) if n != honmei][:4]
    new = {honmei: "◎", **{n: m for n, m in zip(rest, ("○", "▲", "△", "☆"))}}
    return dataclasses.replace(forecast, runners=tuple(
        dataclasses.replace(r, mark=new.get(r.number, "")) for r in runners))


def _oddsfree_record_hash(circuit: str, record) -> str | None:
    """Hash of one race's day record, as the lane consumes it.

    The stamp written at lane application (oddsfreeNar /
    oddsfreeJra "recordHash") and the odds-free upgrade's
    qualification both use this hash, so a replaced day record
    is detected exactly when the input the lane would score
    has changed. The hashed payload is the record portion the
    lane actually reads: field + signals for both circuits,
    plus feat for NAR (the NAR lane's feature builder reads
    feat; the JRA lane never does, so a feat-only refresh —
    career counters progressing between record builds — must
    not re-issue a JRA forecast that cannot change). The lane
    version is bound in, so a lane definition change also
    reads as a new record. Anything unreadable hashes to None
    and never qualifies an upgrade (fail-closed).
    """
    if not isinstance(record, dict):
        return None
    if circuit == "nar":
        from arvexq.prediction.oddsfree_nar import (
            LANE_VERSION as _version)
        payload = {"race_id": record.get("race_id"),
                   "version": _version,
                   "field": record.get("field"),
                   "signals": record.get("signals"),
                   "feat": record.get("feat")}
    elif circuit == "jra":
        from arvexq.prediction.oddsfree_jra import (
            LANE_VERSION as _version)
        payload = {"race_id": record.get("race_id"),
                   "version": _version,
                   "field": record.get("field"),
                   "signals": record.get("signals")}
    else:
        return None
    try:
        text = json.dumps(payload, ensure_ascii=False,
                          sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return None
    return sha256(text.encode("utf-8")).hexdigest()


def _oddsfree_current_record_hash(circuit: str, race_date: str,
                                  race_id: str) -> str | None:
    """The record hash of the race's CURRENT day record, or None
    when the date's records file / the race's record / the hash
    itself is unavailable."""
    try:
        if circuit == "nar":
            from arvexq.prediction.oddsfree_nar import (
                load_day_records as _load)
        else:
            from arvexq.prediction.oddsfree_jra import (
                load_day_records as _load)
        records = _load(race_date)
    except Exception:
        return None
    if not records or race_id not in records:
        return None
    return _oddsfree_record_hash(circuit, records[race_id])


_ODDSFREE_TRAIN_FP_CACHE: dict = {}


def _oddsfree_train_fingerprint(circuit: str,
                                race_date: str) -> str | None:
    """Fingerprint of the training accumulation a lane model for
    `race_date` would actually fit on, or None when unreadable.

    The lane's DayModel trains on every accumulated record of its
    segment dated BEFORE the target date with a known winner
    (arvexq/prediction/oddsfree_nar.py / oddsfree_jra.py
    day_model). The odds-free upgrade's recordHash watches only
    the race's own day record, so a training-accumulation
    replacement could never re-qualify an already-stamped race:
    on 2026-11-30 the NAR accumulation grew 210 -> 246 races
    (commit 6f09d79, landed 09:59:26 JST) four minutes AFTER the
    upgrade run whose stamp still reads trainRaces 210 had
    checked the old accumulation out, and no later cycle ever
    recomputed the day's forecasts on the 246-race model. This
    fingerprint is the missing half of the qualification: the
    sha256 of the canonical JSON of exactly the records the
    lane's filter selects, read through the lane's own data_dir
    so environment overrides are honoured identically. Anything
    unreadable fingerprints to None and never qualifies an
    upgrade on this ground (fail-closed), mirroring
    _oddsfree_record_hash.
    """
    key = (circuit, race_date)
    if key in _ODDSFREE_TRAIN_FP_CACHE:
        return _ODDSFREE_TRAIN_FP_CACHE[key]
    result = None
    try:
        if circuit == "nar":
            from arvexq.prediction.oddsfree_nar import (
                data_dir as _data_dir)
            segment = "nar"
        elif circuit == "jra":
            from arvexq.prediction.oddsfree_jra import (
                data_dir as _data_dir)
            segment = "jra"
        else:
            return None
        path = os.path.join(_data_dir(), "dataset.json")
        with open(path) as fh:
            records = json.load(fh)
        train = [r for r in records
                 if isinstance(r, dict)
                 and r.get("segment") == segment
                 and str(r.get("date") or "") < race_date
                 and r.get("winner") is not None]
        text = json.dumps(train, ensure_ascii=False,
                          sort_keys=True, separators=(",", ":"))
        result = sha256(text.encode("utf-8")).hexdigest()
    except Exception:
        result = None
    _ODDSFREE_TRAIN_FP_CACHE[key] = result
    return result

# Standing official course geometry (first-corner distance), one
# record per (track, surface, distance), transcribed from official
# pages (see _load_course_geometry). Unlike the extras / materials
# files this is not date-keyed: a course's geometry is a standing
# fact, and the verifier in arvexq.prediction.mineta_public_pace
# re-checks every record against the race (track / surface /
# distance match, allowlisted official host, publishedAt before
# the off) at publish time, so a stale or mismatched record can
# never light up. Courses with no official numeric publication
# have no record and keep firstCornerMetersOfficial null — the
# value is never estimated.
COURSE_GEOMETRY_PATH = ROOT / "rewrite" / "data" / "course_geometry.json"
# Standing realized pace-scenario labels (one finished race per
# line, labelled under pace-label-v2 by
# rewrite.analysis.pace_scenario_freq from finished races only).
# The publisher measures each race's scenario
# frequency from the rows dated before it, so the published
# scenarioProbabilities are empirical frequencies with their
# sample size and scope attached — never an estimate. A missing
# file or a thin profile (< 20 measured races at every scope)
# leaves the race unmeasured, exactly as before this wiring
# existed (2026-11-26, user directive to publish the probability
# and its consequence in the pace text).
SCENARIO_HISTORY_PATH = (ROOT / "rewrite" / "data"
                         / "pace_scenario_history.jsonl")
SCENARIO_MODEL_PATH = (ROOT / "rewrite" / "data"
                       / "pace_scenario_model.json")
# Frozen jockey early-position table for the pace stage
# adjustments (2026-12-06 pace rework; see
# rewrite/analysis/pace.py). Loaded once per run; a missing or
# malformed file leaves the stage orders on the raw profile,
# exactly as before the table existed.
JOCKEY_STATS_PATH = (ROOT / "rewrite" / "data"
                     / "pace_jockey_stats.json")
_jockey_stats_cache: dict = {"loaded": False, "stats": None}


def _pace_jockey_stats():
    if not _jockey_stats_cache["loaded"]:
        _jockey_stats_cache["loaded"] = True
        _jockey_stats_cache["stats"] = load_jockey_stats(
            JOCKEY_STATS_PATH)
    return _jockey_stats_cache["stats"]




# Place-EV upgrade (2026-11-04, user instruction: the combined
# win + top-3 EV display and its 注 attention mark go live on
# TODAY's races, not from tomorrow): forecasts published before
# the upstream sync carried place （複勝） odds have no
# placeExpectedValues in their ticket plan. A frozen v9b forecast
# is therefore re-issued ONCE — stamped kind "place-ev-upgrade" —
# when the current payload carries an observed place range for
# every active runner and the post is still at least 60 minutes
# away. The re-issue is surgical: the stored probabilities, marks
# and tickets are kept byte-for-byte and only the place side is
# priced in (see _apply_place_ev_upgrade), so it can never drift a
# forecast on sale — it applies on top of the freshest stored
# forecast, after the odds-free upgrade in the same pass. A race
# already carrying placeExpectedValues is final.
PLACE_EV_UPGRADE_MIN_LEAD = timedelta(minutes=60)
ODDSFREE_UPGRADE_MIN_LEAD = timedelta(minutes=15)

#: Discounted Harville for 2nd/3rd place from this date on (2026-12-02,
#: user order "いれてー"; see rewrite.safety.probability.PLACE_DISCOUNT).
PLACE_DISCOUNT_FROM = "2026-12-03"


def _place_discount(race_date: str):
    from rewrite.safety.probability import PLACE_DISCOUNT
    return PLACE_DISCOUNT if str(race_date or "") >= PLACE_DISCOUNT_FROM else None

# Ticket-R24 upgrade (2026-11-08, user order: the production
# trifecta recommendation switches from formation B to R24 —
# win leg narrowed from mark ranks 1-3 to mark ranks 1-2, 36 ->
# 24 points — after the screen on the graded 194 production
# races of 2026-11-04..07, B ROI 0.7230 -> R24 0.9055). Races
# already published with the B-form trifecta are re-issued ONCE
# under the surgical pattern of the place-EV upgrade (see
# _ticket_r24_upgrade_info / _apply_ticket_r24_upgrade): only the
# trifecta recommendation blocks are filtered to the R24 subset
# of the stored combinations; the forecast itself never moves.
# The same 60-minute guard as the other upgrades keeps the
# recommendation stable in the final hour before post. The
# forward lane v34 is untouched: its control arm stays B36.
TICKET_R24_UPGRADE_MIN_LEAD = timedelta(minutes=60)

# Ticket formation by segment (2026-11-12, user order): the
# production trifecta formation is R24 for JRA and pool4-axis2
# ("P4A2") for NAR — R24 with the leg pool narrowed from the top
# five marks to the top four, so the fifth mark (☆) is in no leg
# (24 -> 12 points), no probability cut: the cut candidate from
# the same sweep is NOT adopted, its standalone effect was
# unestablished. Evidence: the offline threshold sweep on the
# frozen-gate corpus built from the stored production details
# (research/r24-threshold-sweep-20261112) returned 0.662 against
# R24's 0.486 on the #509 NAR test set (139 races) and 0.800
# against 0.629 on the extended 200-race set, ahead of R24 on
# all five days. New NAR publications build P4A2 directly and
# the lane marker records the fact under "ticketFormation"; a
# NAR race already frozen with the R24 trifecta is re-issued
# ONCE under the surgical pattern of the ticket-R24 upgrade
# (see _ticket_pool4_upgrade_info / _apply_ticket_pool4_upgrade):
# only the trifecta recommendation blocks are filtered to the
# P4A2 subset of the stored combinations; the forecast itself
# never moves. JRA publications stay exactly what they were —
# R24, and no ticketFormation marker entry.
NAR_TRIFECTA_FORMATION = "P4A2"
TICKET_POOL4_UPGRADE_MIN_LEAD = timedelta(minutes=60)

# Original-plan upgrade (2026-12-15, user order: the recommended
# plan is built from the ORIGINAL marks' probability — the
# fourPillar block's stored probability, i.e. the original
# model's probability averaged with the market where the
# original dealt its marks from that blend — not from the issued
# probability the plan was first built with). New publications
# source the plan from the stored original block whenever the
# incoming detail already carries one (see build_publish_detail);
# a race frozen with the issued-probability plan is re-issued
# ONCE under the surgical pattern of the ticket upgrades (see
# _original_plan_upgrade_info / _apply_original_plan_upgrade):
# only recommendedBets and preRaceBet move; the forecast,
# probabilities, marks and the unified product are the stored
# ones. The same 60-minute guard as the other ticket upgrades
# keeps the plan stable in the final hour before post.
ORIGINAL_PLAN_UPGRADE_MIN_LEAD = timedelta(minutes=60)



# Surgical ticket revisions (the one-time formation narrowings)
# keep the stored forecast — and with it the masterAnalysis
# shadow sidecar — byte-identical by construction; they never
# recompute the analysis the sidecar signs.
SURGICAL_TICKET_REVISION_KINDS = ("ticket-r24-upgrade",
                                  "ticket-pool4-upgrade")

# Every surgical re-issue — the ticket narrowings above and the
# place-EV upgrade — is built by applying on top of a deep copy
# of the stored detail, so the masterAnalysis sidecar it carries
# is the API projection's copy, whose signed bytes the projection
# does not preserve (see _restore_pristine_sidecar). The
# full-rebuild re-issues (roster change, lane / blend /
# env-repair / nar-decay upgrades) recompute and re-sign the
# sidecar in-process and never need the restore. The pristine
# restore in the publish loop (and in the slim reissue process)
# therefore covers exactly the surgical kinds. Leaving the
# place-EV upgrade out of this set stranded every
# sidecar-carrying race that qualified for it: protect_detail
# rejected the write with "masterAnalysis signature or capture
# mismatch" on every cycle, the one-time qualification never
# cleared, and the two stuck races failed every publish run's
# exit code (Tokyo 6R/7R, 2026-11-15).
SURGICAL_SIDECAR_RESTORE_KINDS = (
    SURGICAL_TICKET_REVISION_KINDS + ("place-ev-upgrade",
                                       "original-plan-upgrade"))


def _restore_pristine_sidecar(new: dict):
    """Restore a surgical revision's signed sidecar from a local seal.

    Returns (ok, reason): reason names the failing step when ok
    is False, so a rejected lane run says exactly which link of
    the chain broke instead of a bare failure.

    The pack projection does not preserve the sidecar's signed
    bytes. Restore the exact copy from this lane's sealed local
    snapshot, then verify its identity chain and digest before use.

    The stored copy is adopted only when its identity chains to
    this write: same version and capturedAt as the incoming
    sidecar, the stored publication's receipt equals the
    revision's previousReceiptSha256, and the stored sidecar's
    own digest verifies. Anything else fails and the caller
    fails the write closed (retryable) rather than post a
    sidecar whose bytes cannot be verified.

    Seal-absent shortcut (2026-12-15): when NO sealed snapshot
    exists for the race, an incoming sidecar whose own digest
    already verifies needs no restore — a surgical re-issue is
    built on a deep copy of the stored detail, and for the
    local-input lane that input IS the committed pack, whose
    sidecar bytes are intact. Without the shortcut, every
    surgical upgrade of a sidecar-carrying race failed in CI
    with local-snapshot-not-found, because the seal store is
    per-run and the race was sealed by an earlier run's
    workspace (first hit by the original-plan upgrade's six
    NAR races, 2026-12-15). When a seal DOES exist it stays
    the authority: the adopt path below runs unchanged (its
    identity chain and stored-digest checks decide), and a
    mangled incoming sidecar with no seal still fails closed.
    """
    sidecar = new.get("masterAnalysis")
    if not isinstance(sidecar, dict):
        return True, "no-sidecar"  # nothing signed to restore
    race_id = str(new.get("id") or "")
    if not race_id:
        return False, "no-race-id"
    revision = ((new.get("preparedMeta") or {}).get("rewritePublish")
                or {}).get("revision") or {}
    try:
        local_stored = load_local_snapshot_detail(
            str(new.get("date") or ""), race_id)
    except Exception as exc:
        return False, f"local-snapshot-read: {type(exc).__name__}: {exc}"
    if not isinstance(local_stored, dict):
        from arvexq.prediction.unified_product import (
            master_sidecar_verified)
        if master_sidecar_verified(sidecar):
            return True, "sidecar-already-verified"
        return False, "local-snapshot-not-found"
    reason = _adopt_stored_sidecar(new, local_stored)
    if reason is not None:
        return False, reason
    return True, "restored-local-snapshot"


def _adopt_stored_sidecar(new: dict, stored: dict) -> str | None:
    """Adopt ``stored``'s masterAnalysis sidecar into ``new``.

    Returns None on success (``new`` mutated), else the failing
    step's reason. The identity chain requires the same version and capturedAt
    as the incoming sidecar, the stored publication's receipt
    equals the revision's previousReceiptSha256, and the stored
    sidecar's own digest verifies (by VALUE via
    master_sidecar_verified — every accepted spelling binds the
    full content, and any changed value, string, key or list still
    fails).
    """
    sidecar = new.get("masterAnalysis")
    if not isinstance(sidecar, dict):
        return "no-sidecar"
    revision = ((new.get("preparedMeta") or {}).get("rewritePublish")
                or {}).get("revision") or {}
    stored_sidecar = stored.get("masterAnalysis")
    if not isinstance(stored_sidecar, dict):
        return "no-stored-sidecar"
    if stored_sidecar.get("version") != sidecar.get("version"):
        return "version-mismatch"
    if stored_sidecar.get("capturedAt") != sidecar.get("capturedAt"):
        return "captured-at-mismatch"
    stored_marker = ((stored.get("preparedMeta") or {})
                     .get("rewritePublish") or {})
    if (not revision.get("previousReceiptSha256")
            or stored_marker.get("receiptSha256")
            != revision.get("previousReceiptSha256")):
        return "receipt-chain-mismatch"
    from arvexq.prediction.unified_product import master_sidecar_verified
    if not master_sidecar_verified(stored_sidecar):
        return "stored-digest-mismatch"
    import copy as _copy
    new["masterAnalysis"] = _copy.deepcopy(stored_sidecar)
    return None


# --- Local sealed snapshots --------------------------------------------
# Before a detail is emitted, the exact protected detail is sealed into
# a LOCAL snapshot file in the saved-snapshots
# envelope format ({version, sha256, bytes, gzipBase64}; sha256 is the
# SHA-256 of the raw snapshot string — the production definition in
# scripts/arvexq_publish_saved_snapshots.py, whose envelope() is reused
# verbatim).  Verification then re-reads THAT FILE from disk, restores
# the gzip payload, re-hashes the restored bytes against the envelope
# sha256 (existence check on the actual bytes, not on a claimed string),
# and only then applies the same checks the API read-back used to gate
# on: receipt string equality (64-hex), verified_unified() content
# re-hash, and predictionMarks / unified-marks agreement.  Nothing is
# weakened: every check that failed a publication before still fails
# it, and a snapshot whose bytes do not hash to its envelope fails
# before any of them.  Envelope files are content-addressed and
# immutable; the per-date manifest is the lane-local index pointing at
# the latest sealed snapshot per race (it is rewritten on re-issue,
# unlike the first-write-wins saved-originals manifest, because the
# verification target is always the latest publication).
LOCAL_SNAPSHOT_DIR = Path(os.environ.get(
    "ARVEXQ_LOCAL_SNAPSHOT_DIR", "rewrite-publish-snapshots"))
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _local_snapshot_root(root: Path | None = None) -> Path:
    return Path(root) if root is not None else LOCAL_SNAPSHOT_DIR


def seal_local_snapshot(detail: dict, date: str,
                        root: Path | None = None) -> Path:
    """Seal ``detail`` into the local snapshot store for ``date``.

    Returns the envelope file path.  The written file is re-read and
    its restored bytes re-hashed before returning (the same
    publish-then-verify discipline as
    arvexq_publish_saved_snapshots.publish); any mismatch raises.
    """
    from scripts.arvexq_publish_saved_snapshots import envelope

    race_id = str(detail.get("id") or "")
    if not race_id:
        raise ValueError("local snapshot: detail has no race id")
    raw = json.dumps(detail, ensure_ascii=False, separators=(",", ":"))
    env = envelope(raw)
    day_dir = _local_snapshot_root(root) / date
    day_dir.mkdir(parents=True, exist_ok=True)
    target = day_dir / (env["sha256"] + ".json")
    serialized = json.dumps(env, ensure_ascii=False, separators=(",", ":"))
    if target.exists() and target.read_text(encoding="utf-8") != serialized:
        raise ValueError("local snapshot: immutable snapshot collision")
    if not target.exists():
        target.write_text(serialized, encoding="utf-8")
    saved = json.loads(target.read_text(encoding="utf-8"))
    restored = gzip.decompress(base64.b64decode(saved["gzipBase64"]))
    if restored.decode("utf-8") != raw or \
            hashlib.sha256(restored).hexdigest() != saved["sha256"]:
        raise ValueError("local snapshot: published restore mismatch")
    manifest_path = day_dir / "manifest.json"
    manifest = {"version": "arvexq-local-publish-snapshots-v1",
                "date": date, "races": {}}
    if manifest_path.exists():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and \
                    loaded.get("version") == manifest["version"] and \
                    loaded.get("date") == date and \
                    isinstance(loaded.get("races"), dict):
                manifest = loaded
        except ValueError:
            pass
    receipt = (detail.get("unifiedForecast") or {}).get("receiptSha256")
    manifest["races"][race_id] = {
        "file": target.name, "sha256": env["sha256"],
        "bytes": env["bytes"], "receiptSha256": receipt}
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")
    return target


def load_local_snapshot_detail(date: str, race_id: str,
                               root: Path | None = None) -> dict | None:
    """The detail sealed in the local snapshot for (date, race_id).

    Returns None when no snapshot exists or the envelope does not
    verify (bad version, non-hex or mismatched sha256, unrestorable
    gzip, identity mismatch) — fail-closed, never a partial read.
    """
    day_dir = _local_snapshot_root(root) / date
    try:
        manifest = json.loads(
            (day_dir / "manifest.json").read_text(encoding="utf-8"))
        entry = (manifest.get("races") or {}).get(str(race_id))
        if not isinstance(entry, dict):
            return None
        env = json.loads(
            (day_dir / entry["file"]).read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if env.get("version") != "arvexq-saved-snapshot-v1":
        return None
    claimed = env.get("sha256")
    if not isinstance(claimed, str) or not _HEX64.match(claimed):
        return None
    if entry.get("sha256") != claimed:
        return None
    try:
        restored = gzip.decompress(base64.b64decode(env["gzipBase64"]))
    except Exception:
        return None
    if hashlib.sha256(restored).hexdigest() != claimed:
        return None
    if env.get("bytes") != len(restored):
        return None
    try:
        detail = json.loads(restored.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(detail, dict) or str(detail.get("id")) != str(race_id):
        return None
    if str(detail.get("date") or "") != date:
        return None
    return detail


def _marks_of(entries, *keys):
    out = {}
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        label = next((e.get(k) for k in keys if e.get(k)), None)
        if label:
            out[str(label)] = e.get("horseNumber")
    return out


def verify_local_snapshot(date: str, race_id: str, receipt: str,
                          built_detail: dict,
                          root: Path | None = None):
    """Verify a publication against its LOCAL sealed snapshot.

    Returns (ok, reason, detail).  Strength is identical to the former
    API read-back gate, plus the envelope sha256 existence check on
    the restored bytes: receipt must be 64-hex and equal the sealed
    product's receipt, the sealed content must re-verify under
    verified_unified(), and the marks blocks must agree with the
    built publication exactly as the read-back check required.
    """
    from arvexq.prediction.unified_product import verified as _verified

    if not isinstance(receipt, str) or not _HEX64.match(receipt):
        return False, "receipt-not-64hex", None
    detail = load_local_snapshot_detail(date, race_id, root)
    if detail is None:
        return False, "local-snapshot-missing-or-unverifiable", None
    stored = detail.get("unifiedForecast") or {}
    if stored.get("receiptSha256") != receipt:
        return False, "local-snapshot-receipt-mismatch", detail
    # The string check cannot detect content drift: the receipt string
    # is copied verbatim even when a later transform changed the
    # sealed values (the 256-ticket failure mode).  Re-verify the
    # sealed product's content against its own receipt.
    if _verified(detail) is None:
        return False, "local-snapshot-content-mismatch", detail
    built_pm = _marks_of(built_detail.get("predictionMarks"), "mark")
    stored_pm = _marks_of(detail.get("predictionMarks"), "mark")
    stored_uf = _marks_of(stored.get("marks"), "markSymbol", "mark")
    if (len(built_pm) == 5 and stored_pm != built_pm) or (
            len(stored_uf) == 5 and stored_pm != stored_uf):
        return False, (f"local-snapshot-marks-mismatch "
                       f"(stored predictionMarks {stored_pm} vs built "
                       f"{built_pm} / stored unified {stored_uf})"), detail
    return True, "local-snapshot-verified", detail


# --- Local publication inputs ------------------------------------------
# The publisher combines two local sources already in the workflow
# workspace:
#
# * the collection lane's day file (persisted-facts.json) carries
#   this run's listing summaries and fresh facts detail per race;
# * the committed static packs (arvexq/ui/static/api-static) carry
#   the previously published state at race/<race_id>.json.
#
# protect_detail(prior, facts) forms the build input: fresh facts are
# the base while forecast-owned blocks, markers, sidecars, snapshots,
# and archives are retained by the shared protection logic. A race
# omitted from fresh facts keeps its prior pack detail; a race absent
# from both sources fails closed.


def _load_local_day(day_file: Path) -> dict:
    """Load and minimally validate a local day file for
    --local-input.  Raises ValueError on a malformed file: a lane
    that cannot read its own collection output must not publish."""
    payload = json.loads(Path(day_file).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"local day file is not a JSON object: {day_file}")
    if not (isinstance(payload.get("races"), list)
            or isinstance(payload.get("summaries"), list)):
        raise ValueError(
            f"local day file carries no race listing: {day_file}")
    return payload


def _local_input_for_date(day_payload: dict, date: str,
                          packs_dir: Path) -> dict | None:
    """Assemble the local-input context for one date from a loaded
    day file.  Returns None when the file belongs to another date:
    publishing a date the collection lane did not prepare would
    read the wrong facts, so the caller refuses the run."""
    file_date = str(day_payload.get("date") or "")
    if file_date and file_date != date:
        return None
    facts_by_id: dict[str, dict] = {}
    for detail in day_payload.get("details") or []:
        if isinstance(detail, dict) and detail.get("id"):
            facts_by_id[str(detail["id"])] = detail
    return {
        "summaries": (day_payload.get("races")
                      or day_payload.get("summaries") or []),
        "facts_by_id": facts_by_id,
        "packs_dir": Path(packs_dir),
    }


def _local_pack_detail(packs_dir: Path, race_id: str) -> dict | None:
    """The race's detail from the committed static packs, or None
    when the pack tree carries no readable detail for it.  A
    malformed pack is treated as absent (the facts merge below can
    still fail the race closed on its own), never as a partial
    read."""
    path = Path(packs_dir) / "race" / f"{race_id}.json"
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    detail = body.get("detail") if isinstance(body, dict) else None
    return detail if isinstance(detail, dict) else None


def _deproject_pack_detail(detail: dict) -> dict:
    """Restore the stored predictionStatus spelling on a pack
    detail that carries this lane's verified publication state.

    Pack details pass through the delivery projection
    (arvexq.forecast.publication.public_race), which renames a
    published race's predictionStatus from "ready" to the
    projection's "unified-reference-ready".  The freeze decision
    keys on the stored spelling, so a projected read would make a
    frozen race look never-published and invite a recompute the
    freeze exists to prevent.  The rename is undone only when the
    detail proves it is this lane's publication: the lane marker
    is present, its model version is current or previous, its
    receipt equals the stored unified forecast's receipt, and
    the stored model-version field agrees.  Anything else —
    including a projection tombstone, whose model version field
    the projection replaced — is returned untouched and keeps
    failing or classifying exactly as the API read would."""
    marker = (detail.get("preparedMeta") or {}).get("rewritePublish")
    unified = detail.get("unifiedForecast")
    if (isinstance(marker, dict)
            and marker.get("modelVersion") in (MODEL_VERSION,
                                               PREVIOUS_MODEL_VERSION)
            and isinstance(unified, dict)
            and marker.get("receiptSha256")
            and marker.get("receiptSha256") == unified.get("receiptSha256")
            and detail.get("predictionModelVersion") in (
                MODEL_VERSION, PREVIOUS_MODEL_VERSION)
            and detail.get("predictionStatus") != "ready"):
        restored = dict(detail)
        restored["predictionStatus"] = "ready"
        return restored
    return detail


def _overlay_pack_scratches(merged: dict, prior: dict | None) -> dict:
    """Carry the prior pack's official scratches into the merged
    detail (2026-11-27).

    The realtime sync lane learns official withdrawals from the
    NAR change table within minutes and writes them into the
    committed pack's horses (scratched / status / withdrawn).
    protect_detail, however, takes the horses wholesale from the
    fresh facts detail, and the facts are rebuilt only at the
    collection lane's fixed slots — so a scratch announced after
    the last facts build never reached this lane at all: on
    2026-11-27 Sonoda 8R's scratched runner stood as active in
    the publisher's view, the roster never changed, and no
    re-issue could fire. The overlay restores the sync lane's
    standing rule — an officially withdrawn runner is never
    revived by a slower source — at the one point where the two
    lanes' states meet. Only explicit scratch states carry over
    (scratched true with a scratch status); every other horse
    field stays exactly as the merge produced it.
    """
    if not isinstance(prior, dict) or not isinstance(merged, dict):
        return merged
    scratched: dict[int, dict] = {}
    for horse in prior.get("horses") or []:
        if not isinstance(horse, dict):
            continue
        status = str(horse.get("status") or "")
        if horse.get("scratched") is not True:
            continue
        if status not in SCRATCH_STATUSES and not any(
                token in status for token in ("取消", "除外", "欠場")):
            continue
        try:
            scratched[int(horse["horseNumber"])] = horse
        except (KeyError, TypeError, ValueError):
            continue
    if not scratched:
        return merged
    out = dict(merged)
    horses = []
    changed = False
    for horse in merged.get("horses") or []:
        if isinstance(horse, dict):
            try:
                number = int(horse["horseNumber"])
            except (KeyError, TypeError, ValueError):
                number = None
            source = scratched.get(number) if number is not None else None
            if source is not None and horse.get("scratched") is not True:
                horse = dict(horse)
                horse["status"] = source.get("status") or "出走取消"
                horse["scratched"] = True
                horse["withdrawn"] = True
                horse["winOdds"] = None
                horse["popularity"] = None
                horse["oddsForecast"] = False
                horse["scratchSource"] = (
                    source.get("scratchSource") or "NAR公式変更情報")
                changed = True
        horses.append(horse)
    if changed:
        out["horses"] = horses
    return out


def load_local_input_detail(local_input: dict, race_id: str,
                            protect_detail) -> dict:
    """The local-mode equivalent of the stored detail for one
    race: the fresh facts detail merged over the prior pack state
    by protect_detail — the same merge the retired D1 facts sync
    applied before posting (see the section header above). The
    prior pack's official scratches are then overlaid onto the
    merged horses (see _overlay_pack_scratches): the sync lane's
    withdrawals must reach this lane even when the facts predate
    the announcement."""
    prior = _local_pack_detail(local_input["packs_dir"], race_id)
    facts = local_input["facts_by_id"].get(str(race_id))
    if facts is None:
        if prior is None:
            raise FileNotFoundError(
                f"local input: neither the day file nor the packs "
                f"carry a detail for {race_id}")
        return prior
    merged = protect_detail(
        _deproject_pack_detail(prior) if isinstance(prior, dict) else None,
        facts)
    return _overlay_pack_scratches(merged, prior)


def _load_protect():
    spec = importlib.util.spec_from_file_location(
        "arvexq_protect_sync", ROOT / "scripts" / "arvexq_protect_sync.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.protect_detail


def _load_v8_extras(date: str) -> dict:
    """Per-race v8 extras exported by the shadow lane for one date.

    File format (written by the rewrite tree's
    scripts/arvexq_v8_extras_export.py): {"date": ..., "modelKey":
    ..., "races": {race_id: {"segment": ..., "extras":
    {str(number): {...}}}}}. A missing or unreadable file simply
    means no v8 extras for that date; the caller falls back to v1.
    """
    try:
        payload = json.loads(
            (V8_EXTRAS_DIR / f"{date}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    races = payload.get("races") if isinstance(payload, dict) else None
    return races if isinstance(races, dict) else {}


def _load_nk_materials(date: str) -> dict:
    """Per-race netkeiba materials normalised for one date.

    File format (written by scripts/arvexq_nk_materials_build.py
    from the forward collection's saved outputs):
    {"version": "nk-materials-v12", "date": ..., "races":
    {race_id: {"netkeibaRaceId": ..., "horses": {str(number):
    {nk_best/nk_avg5/nk_dist/nk_course/nk_recent}},
    "courseAnalysis": {...}}}}. The version field is
    informational (the parser does not gate on it; v1/v2 files —
    identical fields — load the same). A missing or unreadable file
    simply means no materials for that date; the caller publishes
    without the adjustment. Like the extras, the file is re-read
    for every race (no per-run cache), so a file landing mid-run
    is picked up by the races that follow it.
    """
    try:
        payload = json.loads(
            (NK_MATERIALS_DIR / f"{date}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return parse_materials_payload(payload)


def _load_course_geometry() -> dict:
    """Standing official course-geometry records, indexed by
    (track, surface, distance).

    File format (rewrite/data/course_geometry.json): {"version":
    ..., "records": [{sourceKind: "official_course_geometry",
    sourceUrl, sourcePublishedBeforeOff, publishedAt, track,
    surface, distance, firstCornerDistanceMeters, ...}]}. The
    records are official-page transcriptions kept verbatim,
    provenance fields included; nothing is derived or estimated
    here. A missing or unreadable file simply means no geometry
    records; the caller publishes with firstCornerMetersOfficial
    null, exactly as before this wiring existed. Like the
    materials, the file is re-read for every race (no per-run
    cache), so a file landing mid-run is picked up by the races
    that follow it.
    """
    try:
        payload = json.loads(
            COURSE_GEOMETRY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    records = payload.get("records") if isinstance(payload, dict) else payload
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
            index.setdefault(key, record)
    return index


def _attach_course_geometry(old: dict) -> bool:
    """Attach the standing official course-geometry record for
    this race's (track, surface, distance) to the input detail,
    so verified_first_corner_meters(old) below can surface it in
    the published pace block.

    An attachment already present on the detail (e.g. supplied
    by the acquisition stage) is never overridden. Returns True
    when the detail carries a record afterwards. Attaching is
    not trusting: the verifier re-checks the record against
    this race (identity, allowlisted host, pre-off chronology)
    before any value is published.
    """
    if isinstance(old.get("courseGeometry"), dict):
        return True
    try:
        key = (str(old.get("track") or ""),
               str(old.get("surface") or ""),
               int(old.get("distance")))
    except (TypeError, ValueError):
        return False
    record = _load_course_geometry().get(key)
    if record is None:
        return False
    old["courseGeometry"] = dict(record)
    return True


def _scenario_frequency_for_race(old: dict,
                                 race=None) -> dict | None:
    """Measured pace-scenario frequency for this race's profile.

    Reads the standing history file fresh (like the course
    geometry above, so a file landing mid-run is picked up by the
    races that follow) and keeps only rows dated strictly before
    this race, so the frequency is walk-forward by construction.
    Returns None when the profile has too little measured history
    at every scope; the caller then publishes the race unmeasured.

    When the normalized race is available, the measured frequency
    is then adjusted for today's field composition by the frozen
    pace-scenario model (rewrite/analysis/pace_scenario_model.py,
    parameters in rewrite/data/pace_scenario_model.json) — the
    study behind it beat the raw frequency out-of-sample on Brier
    and log loss (2026-12-05). The adjustment is best-effort in the
    shadow sense: any failure, a label-version mismatch, or a field
    too thin to profile leaves the measured frequency untouched.
    """
    try:
        distance = int(old.get("distance"))
    except (TypeError, ValueError):
        return None
    history = load_scenario_history(SCENARIO_HISTORY_PATH)
    if not history:
        return None
    before_date = str(old.get("date") or "")
    if not before_date:
        # Without the race's own date the walk-forward cut cannot
        # be established; publish unmeasured rather than risk
        # leaking a same-day-or-later label into the frequency.
        return None
    frequency = scenario_frequency_for(
        history,
        track=str(old.get("track") or ""),
        surface=str(old.get("surface") or ""),
        distance=distance,
        before_date=before_date)
    if frequency is None or race is None:
        return frequency
    try:
        from rewrite.analysis.pace_scenario_model import (
            adjust_scenario_frequency, load_model_params)
        params = load_model_params(SCENARIO_MODEL_PATH)
        return adjust_scenario_frequency(frequency, race, params)
    except Exception:
        return frequency


# Result statuses that read as final for the same-day bias
# source pool: a provisional （速報） result carries partial
# finishers (the top finishers only), which would corrupt the
# bias pools' field sizes, so it never qualifies as a source.
_BIAS_FINAL_STATUSES = ("finished", "確定", "結果確定")


def _day_race_snapshot(summary: dict, detail_raw: dict) -> dict | None:
    """One race's same-day-bias snapshot from its stored detail,
    in the plain shape rewrite/analysis/bias_pace.py consumes:
    {date, track, raceNo, startTime, finishers}.

    Only a race whose result is FINAL (see _BIAS_FINAL_STATUSES)
    with recorded finishers produces a snapshot; anything else
    returns None and simply never feeds another race's bias
    read. The finishers are carried verbatim (their
    cornerPositions are the bias module's input)."""
    from arvexq.ingest.full_snapshot_codec import unpack_detail

    if not isinstance(detail_raw, dict):
        return None
    try:
        detail = unpack_detail(detail_raw)
    except Exception:
        return None
    if not isinstance(detail, dict):
        return None
    result = detail.get("result")
    if not isinstance(result, dict):
        return None
    if result.get("status") not in _BIAS_FINAL_STATUSES:
        return None
    finishers = result.get("finishers")
    if not isinstance(finishers, list) or not finishers:
        return None
    return {
        "date": str(summary.get("race_date") or summary.get("date")
                    or detail.get("date") or ""),
        "track": summary.get("track") or detail.get("track"),
        "raceNo": summary.get("race_no") or detail.get("raceNumber"),
        "startTime": (summary.get("start_time")
                      or detail.get("startTime")),
        "finishers": finishers,
    }


def _bias_pace_overlay(summary: dict, old: dict, race_date: str,
                       entry: dict, day_races: list | None,
                       field_size: int):
    """The same-day bias overlay for one race being published
    (nk-materials-v12, bias-pace trial — see
    rewrite/analysis/bias_pace.py and nk_materials.py).

    The bias is computed from day_races — the snapshots of the
    date's races this run has already fetched, in post order —
    and the bias module itself filters to the same date / same
    track / provably earlier races with qualifying corner
    coverage, so a later race can never leak into an earlier
    race's read. The overlay runs over the materials entry's
    per-horse pace-forecast positions (the materials form the
    bias module consumes). Returns None when the run supplied
    no snapshots or the entry carries no pace positions — the
    adapter then behaves exactly as v11."""
    if not day_races or not isinstance(entry, dict):
        return None
    positions = {}
    for number, horse in (entry.get("horses") or {}).items():
        if not isinstance(horse, dict):
            continue
        pace = horse.get("pace")
        if isinstance(pace, dict) and pace:
            positions[number] = pace
    if not positions:
        return None
    target = {
        "date": race_date,
        "track": summary.get("track") or old.get("track"),
        "raceNo": summary.get("race_no") or old.get("raceNumber"),
        "startTime": (summary.get("start_time")
                      or old.get("startTime")
                      or old.get("scheduledStartTime")),
    }
    bias = compute_same_day_bias(target, day_races)
    return overlay_bias_on_pace(bias, positions, field_size)


def _parse_stamp(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=JST)
    return parsed


def _oddsfree_upgrade_info(old: dict, now: datetime) -> dict | None:
    """Facts for the odds-free (materials-only) lane re-issue.

    A stored forecast qualifies only when ALL of these hold:

    - the race belongs to a lane circuit on/after that lane's
      cutover: a NAR race dated >= ODDSFREE_NAR_CUTOVER_DATE, or
      a JRA flat race dated >= ODDSFREE_JRA_CUTOVER_DATE (jumps
      races stay excluded and debut races keep their dedicated
      lane, exactly as in the lane blocks inside
      build_publish_detail);
    - its pack does NOT already stand on the CURRENT day
      record: either it carries no applied lane stamp yet
      (preparedMeta.rewritePublish.oddsfreeNar / oddsfreeJra
      with applied true), or the stamp's recorded record hash
      ("recordHash", written at application) differs from the
      hash of the race's record in the date's CURRENT records
      file. A stamp without a recorded hash (every publication
      issued before record hashing existed) counts as
      differing, so such a pack qualifies exactly once and the
      re-issue stamps the current hash — the exactly-once
      property stays structural, as with the nk-materials
      upgrade. The stamp's recorded training-accumulation
      fingerprint ("trainFingerprint", see
      _oddsfree_train_fingerprint) differing from the current
      accumulation's fingerprint qualifies the same way: a
      replaced accumulation means the stamped model is no
      longer the model the lane would fit today;
    - the date's materials records file exists and carries a
      record for this race (the lane arms per date on the file:
      rewrite/data/oddsfree_<circuit>/<date>.json).

    The 2026-11-30 incidents this exists for: the whole day was
    first-published by the day-ahead prefetch BEFORE the date's
    records file landed, so every race froze on the incumbent
    lane and no later cycle could ever reach the lane block —
    the freeze exceptions had no odds-free kind. Later the same
    day, Tokyo 12R's newspaper materials were corrected (the
    saved newspaper had carried 4 of its 12 columns) and the
    date's JRA records file was regenerated — but the race
    already carried the applied stamp, so no re-issue path
    could reach it; the record-hash qualification is what lets
    a corrected record re-issue a race exactly once. The
    rebuild runs the lane itself: a gate-passing race is
    re-issued on the materials-only lane; a gate-failing one
    is not published by the rebuild at all (the no-fallback
    rule), exactly as a first publication on/after the cutover
    behaves. Anything unreadable does not qualify; the caller
    keeps the frozen forecast (fail-closed).
    """
    from arvexq.prediction.unified_product import race_family

    race_date = str(old.get("date") or "")
    race_id = str(old.get("id") or "")
    if not race_id or not race_date:
        return None
    marker = (old.get("preparedMeta") or {}).get("rewritePublish")
    if not isinstance(marker, dict):
        return None
    if race_id.startswith("nar-"):
        if race_date < ODDSFREE_NAR_CUTOVER_DATE:
            return None
        circuit = "nar"
        stamp = marker.get("oddsfreeNar")
        from arvexq.prediction.oddsfree_nar import (
            load_day_records as _of_load)
    elif race_id.startswith("jra-"):
        if race_date < ODDSFREE_JRA_CUTOVER_DATE:
            return None
        if race_family(old) in ("jumps", "debut"):
            return None
        circuit = "jra"
        stamp = marker.get("oddsfreeJra")
        from arvexq.prediction.oddsfree_jra import (
            load_day_records as _of_load)
    else:
        return None
    # Never re-issue a race that is about to start, running or run
    # (2026-12-02): its published marks are the record of what was
    # said before the off.
    post = _post_at(old)
    if post is not None and post - now < ODDSFREE_UPGRADE_MIN_LEAD:
        return None
    if (old.get("result") or {}).get("finishers"):
        return None
    try:
        records = _of_load(race_date)
    except Exception:
        return None
    if not records or race_id not in records:
        return None
    current_hash = _oddsfree_record_hash(circuit, records[race_id])
    if current_hash is None:
        return None
    current_train_fp = _oddsfree_train_fingerprint(circuit,
                                                   race_date)
    stamped_hash = None
    stamped_train_fp = None
    train_changed = False
    if isinstance(stamp, dict) and stamp.get("applied"):
        stamped_hash = stamp.get("recordHash")
        stamped_train_fp = stamp.get("trainFingerprint")
        # The training accumulation the stamped model fitted on
        # is part of what the publication stands on: when it has
        # been replaced since (a backfill grew it, an accumulated
        # record was corrected), the frozen forecast stands on a
        # model that is no longer the current one and the race
        # re-qualifies — exactly once, because the re-issue
        # stamps the current fingerprint. A stamp without a
        # fingerprint (every publication issued before this check
        # existed) counts as differing, exactly like a stamp
        # without a record hash. An unreadable CURRENT
        # accumulation (fingerprint None) never qualifies on this
        # ground: fail-closed.
        train_changed = (current_train_fp is not None
                         and stamped_train_fp != current_train_fp)
        # Research backfill joining the NAR training set (2026-12-02,
        # user order "残りのレースからや"): a race published on the
        # dataset-only model re-qualifies exactly once; the re-issue
        # stamps trainSource, and later backfill growth does not
        # move the fingerprint (dataset.json only), so it stays put.
        if circuit == "nar":
            from arvexq.prediction.oddsfree_nar import BACKFILL_FROM
            if race_date >= BACKFILL_FROM \
                    and stamp.get("trainSource") != "dataset+backfill":
                train_changed = True
        if stamped_hash is not None \
                and stamped_hash == current_hash \
                and not train_changed:
            # Already standing on the current day record AND the
            # current training accumulation: the one permitted
            # re-issue for this record has either happened or was
            # never needed.
            return None
    return {"publishedAt": marker.get("publishedAt"),
            "firstPublishedAt": marker.get("firstPublishedAt"),
            "previousAbilityLane": marker.get("abilityLane"),
            "reason": "oddsfree-upgrade",
            "recordHash": current_hash,
            "previousRecordHash": stamped_hash,
            "recordChanged": bool(
                isinstance(stamp, dict) and stamp.get("applied")),
            "trainFingerprint": current_train_fp,
            "previousTrainFingerprint": stamped_train_fp,
            "trainChanged": train_changed}


def _odds_marks_upgrade_info(old: dict, now: datetime) -> dict | None:
    """Facts for the one-time odds-marks re-issue of a frozen race.

    A stored forecast qualifies only when ALL of these hold:

    - the race date is on/after ODDS_MARKS_CUTOVER_DATE and the
      race is a NAR race or a JRA race whose family is flat
      (banei / jumps / debut races keep their standing
      treatment, exactly as in _oddsfree_upgrade_info);
    - its publication does NOT already carry an applied
      oddsMarks stamp (preparedMeta.rewritePublish.oddsMarks
      with applied true): a publication already standing on a
      market is never re-based on a later market — the stamped
      market is what was said before the off, and this upgrade
      exists only to give a materials-only publication the
      complete market it missed at first publication;
    - the payload's card rows NOW carry a real win odd
      (> 1.0, never a row flagged oddsForecast) for every
      active runner — the same completeness test the stage
      itself applies to the rebuilt forecast, so a qualifying
      race is one the rebuild will actually re-base (the
      caller still keeps the frozen forecast when the stage
      does not land; see the guard in build_publish_detail);
    - the race is not about to start (the shared
      ODDSFREE_UPGRADE_MIN_LEAD guard: a published forecast is
      the record of what was said before the off) and carries
      no result yet.

    Why this exists (2026-12-04 measurement, see the module
    docstring): the odds-marks stage runs only on the
    full-build path, so a race first published by an early
    cycle whose odds fetch came back incomplete froze on the
    materials vector even though the complete market reached
    the payload in a later pre-post cycle — on 2026-11-29,
    11 of the 44 NAR races at Kanazawa / Mizusawa / Kochi /
    Saga had no market in the 07:04 pack while their sibling
    races in the same build carried one stamped 06:46. This
    re-issue is that later cycle's one chance to stand the
    race on the market before the off. The exactly-once
    property is structural: the re-issued publication carries
    the applied oddsMarks stamp, so the race never qualifies
    again. Anything unreadable does not qualify; the caller
    keeps the frozen forecast (fail-closed).
    """
    from arvexq.prediction.unified_product import race_family

    race_date = str(old.get("date") or "")
    race_id = str(old.get("id") or "")
    if not race_id or not race_date:
        return None
    if race_date < ODDS_MARKS_CUTOVER_DATE:
        return None
    if not (race_id.startswith("nar-")
            or race_id.startswith("jra-")):
        return None
    if race_family(old) in ("banei", "jumps", "debut"):
        return None
    marker = (old.get("preparedMeta") or {}).get("rewritePublish")
    if not isinstance(marker, dict):
        return None
    stamp = marker.get("oddsMarks")
    if isinstance(stamp, dict) and stamp.get("applied"):
        return None
    # Never re-issue a race that is about to start, running or
    # run: its published marks are the record of what was said
    # before the off (the odds-free upgrade's standing guard).
    post = _post_at(old)
    if post is not None and post - now < ODDSFREE_UPGRADE_MIN_LEAD:
        return None
    if (old.get("result") or {}).get("finishers"):
        return None
    odds: dict[int, float] = {}
    active: list[int] = []
    for h in old.get("horses") or []:
        if not isinstance(h, dict) or _is_inactive(h):
            continue
        num = h.get("horseNumber")
        if not isinstance(num, int) or isinstance(num, bool):
            continue
        active.append(num)
        if h.get("oddsForecast"):
            continue
        val = h.get("winOdds")
        if isinstance(val, (int, float)) and not isinstance(val, bool) \
                and float(val) > 1.0:
            odds[num] = float(val)
    if len(active) < 3 or any(n not in odds for n in active):
        return None
    return {"publishedAt": marker.get("publishedAt"),
            "firstPublishedAt": marker.get("firstPublishedAt"),
            "previousAbilityLane": marker.get("abilityLane"),
            "reason": "odds-marks-upgrade",
            "oddsSource": old.get("oddsSource"),
            "oddsUpdatedAt": old.get("oddsUpdatedAt")}


def _place_ev_upgrade_info(old: dict, now: datetime) -> dict | None:
    """Facts for the one-time place-EV upgrade of a frozen v9b race.

    A stored forecast qualifies only when ALL of these hold:

    - it was published on the v9b lane (abilityLane v9b-cal-market)
      — the calibrated series the combined gate is defined on;
    - its ticket plan does not already carry placeExpectedValues
      (a race that has them is final) and it does not already carry
      a place-ev-upgrade revision (the upgrade is exactly-once);
    - the post is still at least PLACE_EV_UPGRADE_MIN_LEAD away;
    - the CURRENT payload carries an observed place range
      (placeOddsLow >= 1.0, placeOddsHigh >= placeOddsLow) for
      every horse on the active roster;
    - the active field is at least 8 strong: at seven or fewer the
      place payout covers the top two only, and the stored product
      carries no top-2 probability to price that with (the build
      path prices small fields from the full marginals at first
      publication instead).

    Anything unreadable simply does not qualify; the caller keeps
    the frozen forecast (fail-closed).
    """
    marker = (old.get("preparedMeta") or {}).get("rewritePublish")
    if not isinstance(marker, dict):
        return None
    if marker.get("abilityLane") != V9B_LANE:
        return None
    revision = marker.get("revision")
    if isinstance(revision, dict) and (
            revision.get("kind") == "place-ev-upgrade"
            or revision.get("reason") == "place-ev-upgrade"):
        return None
    unified = old.get("unifiedForecast")
    if not isinstance(unified, dict):
        return None
    plan = unified.get("ticketPlan")
    if not isinstance(plan, dict) or "placeExpectedValues" in plan:
        return None
    post = _post_at(old)
    if post is None or post - now < PLACE_EV_UPGRADE_MIN_LEAD:
        return None
    roster = _active_roster(old)
    if len(roster) < 8:
        return None
    by_number: dict[int, dict] = {}
    for horse in old.get("horses") or []:
        if not isinstance(horse, dict):
            continue
        try:
            by_number[int(horse["horseNumber"])] = horse
        except (KeyError, TypeError, ValueError):
            continue

    def _num(value) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    place_odds: dict[int, tuple[float, float]] = {}
    for number, _name in roster:
        horse = by_number.get(number)
        low = _num(horse.get("placeOddsLow")) if isinstance(horse, dict) else None
        high = _num(horse.get("placeOddsHigh")) if isinstance(horse, dict) else None
        if low is None or high is None or low < 1.0 or high < low:
            return None
        place_odds[number] = (low, high)
    return {"publishedAt": marker.get("publishedAt"),
            "firstPublishedAt": marker.get("firstPublishedAt"),
            "previousAbilityLane": V9B_LANE,
            "reason": "place-ev-upgrade",
            "placeOdds": place_odds}


def _apply_place_ev_upgrade(old: dict, info: dict, captured: str):
    """Build the place-EV upgrade re-issue of a frozen forecast.

    Surgical by construction: the stored probabilities, marks and
    tickets are kept exactly as published; the place side is priced
    from the STORED top-3 probabilities (the unified diagnosis
    carries every runner's) and the current payload's observed
    place ranges. Adds ticketPlan.placeExpectedValues +
    combinedPicks, flags the combined-gate qualifiers with the 注
    attention overlay, and re-seals the receipt. The combined gate
    is the frozen candidate rule of 2026-11-04 (win EV >= 1.25 AND
    win probability >= 0.05 AND place EV lower bound >= 1.0),
    evaluated on the stored win EV entries. Returns (new_detail,
    receipt), or None when the stored product cannot support the
    computation (fail-closed: the caller keeps the frozen
    forecast).
    """
    import copy

    unified = copy.deepcopy(old.get("unifiedForecast") or {})
    plan = unified.get("ticketPlan")
    if not isinstance(plan, dict):
        return None
    win = {
        e.get("horseNumber"): e
        for e in plan.get("winExpectedValues") or []
        if isinstance(e, dict) and isinstance(e.get("horseNumber"), int)
    }
    top3: dict[int, float] = {}
    for d in unified.get("diagnosis") or []:
        if not isinstance(d, dict):
            continue
        value = d.get("top3Probability")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            top3[d.get("horseNumber")] = float(value)
    entries = []
    for number, (low, high) in info["placeOdds"].items():
        probability = top3.get(number)
        if probability is None:
            return None
        entries.append({
            "horseNumber": number,
            "top3Probability": round(probability, 4),
            "placeOddsLow": low,
            "placeOddsHigh": high,
            "expectedValueLow": round(probability * low, 4),
            "expectedValueHigh": round(probability * high, 4),
        })
    entries.sort(key=lambda e: (-e["expectedValueLow"], e["horseNumber"]))
    picks = []
    for e in entries:
        w = win.get(e["horseNumber"]) or {}
        win_ev = w.get("expectedValue")
        win_p = w.get("winProbability")
        if (isinstance(win_ev, (int, float)) and win_ev >= 1.25
                and isinstance(win_p, (int, float)) and win_p >= 0.05
                and e["expectedValueLow"] >= 1.0):
            picks.append(e["horseNumber"])
    plan["placeExpectedValues"] = entries
    plan["combinedPicks"] = picks
    suppressed = plan.get("suppressed")
    if isinstance(suppressed, dict):
        suppressed.pop("ev_place", None)
    pick_set = set(picks)
    for m in unified.get("marks") or []:
        if isinstance(m, dict) and m.get("horseNumber") in pick_set:
            m["attention"] = True
    unified["receiptSha256"] = _canonical_receipt(unified)

    new = copy.deepcopy(old)
    new["unifiedForecast"] = unified
    marks = copy.deepcopy(old.get("predictionMarks") or [])
    by_no = {
        m.get("horseNumber"): m
        for m in marks
        if isinstance(m, dict) and isinstance(m.get("horseNumber"), int)
    }
    for number in picks:
        entry = by_no.get(number)
        if entry is not None:
            entry["attention"] = True
        else:
            w = win.get(number) or {}
            marks.append({
                "horseNumber": number,
                "mark": "",
                "winProbability": w.get("winProbability"),
                "attention": True,
            })
    new["predictionMarks"] = marks
    if isinstance(new.get("prediction"), dict):
        new["prediction"]["predictionMarks"] = marks
    previous = (old.get("preparedMeta") or {}).get("rewritePublish") or {}
    prev_revision = previous.get("revision")
    prev_count = (prev_revision.get("revisionCount")
                  if isinstance(prev_revision, dict) else None)
    meta = dict(old.get("preparedMeta") or {})
    marker = dict(previous)
    marker["publishedAt"] = captured
    marker["receiptSha256"] = unified["receiptSha256"]
    marker["firstPublishedAt"] = (
        info.get("firstPublishedAt") or info.get("publishedAt") or captured)
    marker["revision"] = {
        "kind": "place-ev-upgrade",
        "reason": "place-ev-upgrade",
        "revisedAt": captured,
        "revisionCount": (prev_count if isinstance(prev_count, int)
                          else 0) + 1,
        "previousReceiptSha256": info.get("receipt")
        or previous.get("receiptSha256"),
        "previousAbilityLane": V9B_LANE,
        "abilityLane": V9B_LANE,
        "note": ("one-time place-EV upgrade (user instruction "
                 "2026-11-04): the upstream sync did not carry "
                 "place odds at first publication, so the ticket "
                 "plan had no placeExpectedValues; probabilities, "
                 "marks and tickets are the stored ones, only the "
                 "place side and the combined-gate attention "
                 "overlay were added"),
    }
    meta["rewritePublish"] = marker
    new["preparedMeta"] = meta
    return new, unified["receiptSha256"]


def _stored_mark_order(old: dict) -> list[int] | None:
    """Mark-ordered runner numbers (◎○▲△☆) from the stored detail.

    Read from BOTH stored mark blocks (top-level predictionMarks
    and the unified forecast's marks); the two must agree exactly,
    and every marked runner must carry one of the five symbols.
    Anything unreadable returns None (fail-closed).
    """
    symbols = ("◎", "○", "▲", "△", "☆")

    def _order(entries, number_key, symbol_key):
        if not isinstance(entries, list):
            return None
        by_symbol: dict[str, int] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            symbol = entry.get(symbol_key)
            if symbol not in symbols:
                continue
            try:
                number = int(entry[number_key])
            except (KeyError, TypeError, ValueError):
                return None
            if symbol in by_symbol:
                return None
            by_symbol[symbol] = number
        if not by_symbol:
            return None
        return [by_symbol[s] for s in symbols if s in by_symbol]

    top = _order(old.get("predictionMarks"), "horseNumber", "mark")
    unified = old.get("unifiedForecast")
    inner = _order(unified.get("marks") if isinstance(unified, dict)
                   else None, "horseNumber", "markSymbol")
    if top is None or inner is None or top != inner:
        return None
    return top


# Recommended ticket plan (2026-12-01, user order: show おすすめ買い目
# in the app, not only the place bet). Compact sets on the ◎○▲ order
# (= win-probability order), chosen by walk-forward over the saved
# payouts (rewrite/data/bet_shadow, 2026-11-22..11-30):
#   NAR: 複勝◎ + ワイド◎-○ / ◎-▲ — 233R, return 75.7% (95% CI 68-84%),
#        a hit in 65% of races (the 49-point plan returned 59%);
#   JRA: 単勝◎ + 複勝◎ + ワイド◎-○ / ◎-▲ + 馬連◎-○ / ◎-▲ — 80R,
#        98.4% (95% CI 63-171%; too few races to call).
# Neither is a proven profit; the reason text says so.
PLAN_REASON = {
    "nar": "◎を軸に複勝とワイド2点（過去233Rの検証で回収率約76%・的中率65%。100%超えは未確認）",
    "jra": "◎の単複と、◎から○▲へのワイド・馬連（過去80Rの検証で回収率約98%。件数が少なく参考値）",
}


#: Bet types (2026-12-02, user order "複勝、ワイド、たまには3連単"): both
#: circuits get 複勝◎ + ワイド◎-○/◎-▲; a race whose ◎ stands clearly
#: above the rest (win ≥ 35% and ≥ 15 points over ○) also gets a small
#: 3連単 (◎1着固定 → ○▲△ の6点).
#: Repair note (2026-12-02): this conditional trifecta's gate
#: reads the issued win probabilities, so it inherits their
#: calibration. On the uncapped vectors of 2026-11-21..12-02
#: it simulated at 67.8% (142 firings); on the NAR
#: market-capped vectors (clean_forecast NAR_MARKET_CAP_RATIO)
#: it simulated at 94.0% and raised the whole plan's return.
#: The wide grouped trifecta/trio issuance is a different,
#: measured-negative construction and is closed in
#: COMBO_KINDS above; this small conditional one stays.
TRIFECTA_MIN_WIN = 0.35
TRIFECTA_MIN_GAP = 0.15
TRIFECTA_REASON = "◎が抜けているレースだけ、たまに3連単（◎1着固定→○▲△の6点。配当の夢枠で、回収率は複勝・ワイドより低めです）"


def _recommended_plan(race_id: str, win: dict) -> list:
    order = sorted(win, key=lambda n: (-win[n], n))
    if len(order) < 3:
        return []
    a, b, c = (int(n) for n in order[:3])
    seg = "nar" if race_id.startswith("nar-") else "jra"
    reason = PLAN_REASON["nar"]
    def item(kind, combos, why=None):
        return {"kind": kind, "combos": combos, "points": len(combos),
                "reason": why or reason}
    plan = [item("複勝", [[a]]), item("ワイド", [[a, b], [a, c]])]
    if len(order) >= 6:
        pa, pb = float(win[order[0]]), float(win[order[1]])
        if pa >= TRIFECTA_MIN_WIN and pa - pb >= TRIFECTA_MIN_GAP:
            d = int(order[3])
            rest = (b, c, d)
            plan.append(item("3連単", [[a, x, y] for x in rest for y in rest if x != y],
                             TRIFECTA_REASON))
    _ = seg
    return plan


def _original_plan_probabilities(old: dict) -> dict | None:
    """The ORIGINAL marks' win-probability vector stored on this
    detail's fourPillar block, keyed by horse number, or None when
    the block cannot supply one for the whole active roster.

    The stored probability is the one the original dealt its
    marks from: the model's own probability, averaged with the
    market's where the market covered the field (the block's
    marketBlend stamp records which). Runners no longer active
    (scratched / withdrawn) are excluded and the rest
    renormalised, exactly as a fresh dealing over the current
    roster would read it. Anything unreadable — no block, a
    withheld block, a missing or non-positive probability —
    returns None (fail-closed: the caller keeps the
    issued-probability plan).
    """
    block = old.get("fourPillar")
    if not isinstance(block, dict):
        return None
    stored: dict[int, float] = {}
    for entry in block.get("horses") or []:
        if not isinstance(entry, dict):
            continue
        try:
            number = int(entry["horseNumber"])
            value = float(entry["probability"])
        except (KeyError, TypeError, ValueError):
            continue
        if value > 0:
            stored[number] = value
    roster = _active_roster(old)
    if len(roster) < 3:
        return None
    win: dict[int, float] = {}
    for number, _name in roster:
        value = stored.get(number)
        if value is None:
            return None
        win[number] = value
    total = sum(win.values())
    if total <= 0:
        return None
    return {n: v / total for n, v in win.items()}


def _plan_signature(bets) -> list | None:
    """The (kind, combos) skeleton of a recommended-bets list —
    the part the plan construction decides. Points and reason
    texts are presentation and are not compared. None when the
    list is not readable as a plan at all."""
    if not isinstance(bets, list):
        return None
    signature = []
    for entry in bets:
        if not isinstance(entry, dict):
            return None
        combos = []
        for combo in entry.get("combos") or []:
            try:
                combos.append([int(n) for n in combo])
            except (TypeError, ValueError):
                return None
        signature.append((str(entry.get("kind") or ""), combos))
    return signature


def _stored_issued_win(old: dict) -> dict | None:
    """The issued win-probability vector a frozen publication's
    plan was built from, read back from its stored prediction
    stages. Keys arrive as strings after a JSON round trip and
    are normalised to ints. None when unreadable."""
    prediction = old.get("prediction")
    if not isinstance(prediction, dict):
        return None
    stages = prediction.get("stages")
    if not isinstance(stages, dict):
        return None
    prob = stages.get("probability")
    if not isinstance(prob, dict):
        return None
    value = prob.get("value")
    if not isinstance(value, dict):
        return None
    raw = value.get("win")
    if not isinstance(raw, dict):
        return None
    win: dict[int, float] = {}
    for key, val in raw.items():
        try:
            win[int(key)] = float(val)
        except (TypeError, ValueError):
            return None
    return win or None


def _original_plan_upgrade_info(old: dict, now: datetime) -> dict | None:
    """Facts for the one-time original-plan upgrade of a frozen race.

    A stored forecast qualifies only when ALL of these hold:

    - it carries this lane's publish marker and does not already
      carry an original-plan-upgrade revision (the upgrade is
      exactly-once);
    - the post is still at least ORIGINAL_PLAN_UPGRADE_MIN_LEAD
      away;
    - the detail carries a fourPillar block whose stored
      probability covers the whole active roster (see
      _original_plan_probabilities);
    - the stored recommendation is still exactly the plain
      issued-probability construction (_recommended_plan over
      the stored issued win vector): a plan any other process
      has reshaped (a formation narrowing, a hand edit) is
      final and is never re-based here;
    - the plan the original probability builds differs from
      the stored recommendation (a race already standing on
      the original basis never qualifies).

    Anything unreadable simply does not qualify; the caller keeps
    the frozen forecast (fail-closed).
    """
    marker = (old.get("preparedMeta") or {}).get("rewritePublish")
    if not isinstance(marker, dict):
        return None
    revision = marker.get("revision")
    if isinstance(revision, dict) and (
            revision.get("kind") == "original-plan-upgrade"
            or revision.get("reason") == "original-plan-upgrade"):
        return None
    post = _post_at(old)
    if post is None or post - now < ORIGINAL_PLAN_UPGRADE_MIN_LEAD:
        return None
    race_id = str(old.get("id") or "")
    if not race_id:
        return None
    fp_win = _original_plan_probabilities(old)
    if fp_win is None:
        return None
    stored = _plan_signature(old.get("recommendedBets"))
    if stored is None:
        return None
    issued_win = _stored_issued_win(old)
    if issued_win is None:
        return None
    if stored != _plan_signature(_recommended_plan(race_id, issued_win)):
        return None
    plan = _recommended_plan(race_id, fp_win)
    if _plan_signature(plan) == stored:
        return None
    return {"publishedAt": marker.get("publishedAt"),
            "firstPublishedAt": marker.get("firstPublishedAt"),
            "previousAbilityLane": marker.get("abilityLane"),
            "reason": "original-plan-upgrade",
            "plan": plan,
            "minutes": int((post - now).total_seconds() // 60)}


def _apply_original_plan_upgrade(old: dict, info: dict, captured: str):
    """Build the original-plan upgrade re-issue of a frozen forecast.

    Surgical by construction: the stored forecast — probabilities,
    marks, diagnosis and the unified product (and with it the
    receipt) — is kept exactly as published. Only the recommended
    plan moves: recommendedBets (top level and the prediction
    mirror) and preRaceBet are rebuilt from the ORIGINAL marks'
    stored probability via the standing construction
    (_recommended_plan), and preRaceBet is re-fixed at the upgrade
    time, exactly as a fresh build at that moment would write it.
    Returns (new_detail, receipt), or None when the stored product
    cannot support the rebuild (fail-closed: the caller keeps the
    frozen forecast).
    """
    import copy

    unified = old.get("unifiedForecast")
    if not isinstance(unified, dict) or not unified.get("receiptSha256"):
        return None
    plan = info["plan"]
    new = copy.deepcopy(old)
    new["recommendedBets"] = copy.deepcopy(plan)
    prediction = new.get("prediction")
    if isinstance(prediction, dict):
        prediction["recommendedBets"] = copy.deepcopy(plan)
    bet = copy.deepcopy(old.get("preRaceBet") or {})
    bet.update({
        "raceId": str(old.get("id") or ""),
        "fixedAt": captured,
        "fixedBeforePost": True,
        "fixedMinutesBeforePost": info["minutes"],
        "decision": "推奨" if plan else "見送り",
        "items": copy.deepcopy(plan),
        "modelVersion": bet.get("modelVersion") or MODEL_VERSION,
        "lockPolicy": bet.get("lockPolicy")
        or "arvexq-rewrite-preoff-original-v1",
        "captureStatus": bet.get("captureStatus") or "captured",
    })
    new["preRaceBet"] = bet
    previous = (old.get("preparedMeta") or {}).get("rewritePublish") or {}
    prev_revision = previous.get("revision")
    prev_count = (prev_revision.get("revisionCount")
                  if isinstance(prev_revision, dict) else None)
    meta = dict(old.get("preparedMeta") or {})
    marker = dict(previous)
    marker["publishedAt"] = captured
    marker["receiptSha256"] = unified["receiptSha256"]
    marker["firstPublishedAt"] = (
        info.get("firstPublishedAt") or info.get("publishedAt") or captured)
    marker["revision"] = {
        "kind": "original-plan-upgrade",
        "reason": "original-plan-upgrade",
        "revisedAt": captured,
        "revisionCount": (prev_count if isinstance(prev_count, int)
                          else 0) + 1,
        "previousReceiptSha256": info.get("receipt")
        or previous.get("receiptSha256"),
        "previousAbilityLane": info.get("previousAbilityLane"),
        "abilityLane": info.get("previousAbilityLane"),
        "note": ("one-time original-plan upgrade (user order "
                 "2026-12-15): the recommended plan is built "
                 "from the ORIGINAL marks' probability (the "
                 "fourPillar block's stored probability — the "
                 "original model's, averaged with the market "
                 "where the original dealt from the blend), not "
                 "from the issued probability; probabilities, "
                 "marks and the unified product are the stored "
                 "ones, only recommendedBets and preRaceBet "
                 "were rebuilt"),
    }
    meta["rewritePublish"] = marker
    new["preparedMeta"] = meta
    return new, unified["receiptSha256"]


def _ticket_r24_upgrade_info(old: dict, now: datetime) -> dict | None:
    """Facts for the one-time ticket-R24 upgrade of a frozen race.

    A stored forecast qualifies only when ALL of these hold:

    - it carries this lane's publish marker (the caller reaches
      here only for a race the freeze decision classified as this
      lane's frozen publication, so marker/receipt consistency is
      already established) and it does not already carry a
      ticket-r24-upgrade revision (the upgrade is exactly-once);
    - the post is still at least TICKET_R24_UPGRADE_MIN_LEAD away;
    - the stored mark order is readable and identical in both
      stored mark blocks, with at least the ◎○▲ marks present;
    - the stored recommended trifecta is still exactly the
      formation-B construction on those marks (a race already
      carrying the R24 subset, or anything else, is final — the
      upgrade narrows B to R24 and invents nothing).

    Anything unreadable simply does not qualify; the caller keeps
    the frozen forecast (fail-closed).
    """
    marker = (old.get("preparedMeta") or {}).get("rewritePublish")
    if not isinstance(marker, dict):
        return None
    revision = marker.get("revision")
    if isinstance(revision, dict) and (
            revision.get("kind") == "ticket-r24-upgrade"
            or revision.get("reason") == "ticket-r24-upgrade"):
        return None
    post = _post_at(old)
    if post is None or post - now < TICKET_R24_UPGRADE_MIN_LEAD:
        return None
    unified = old.get("unifiedForecast")
    if not isinstance(unified, dict):
        return None
    if not isinstance(unified.get("ticketPlan"), dict):
        return None
    mark_order = _stored_mark_order(old)
    if mark_order is None or len(mark_order) < 3:
        return None
    from rewrite.analysis.tickets import (
        formation_b_selections, formation_r24_selections)
    trifecta = None
    for entry in old.get("recommendedBets") or []:
        if isinstance(entry, dict) and entry.get("kind") == "3連単":
            trifecta = entry
            break
    if trifecta is None:
        return None
    try:
        stored = {tuple(int(n) for n in combo)
                  for combo in trifecta.get("combos") or []}
    except (TypeError, ValueError):
        return None
    if stored == set(formation_r24_selections(mark_order)):
        return None  # already R24: final
    if stored != set(formation_b_selections(mark_order)):
        return None  # not the B construction: do not guess
    return {"publishedAt": marker.get("publishedAt"),
            "firstPublishedAt": marker.get("firstPublishedAt"),
            "previousAbilityLane": marker.get("abilityLane"),
            "reason": "ticket-r24-upgrade",
            "markOrder": mark_order}


def _apply_ticket_r24_upgrade(old: dict, info: dict, captured: str):
    """Build the ticket-R24 upgrade re-issue of a frozen forecast.

    Surgical by construction: the stored forecast — probabilities,
    marks, diagnosis, odds, EV blocks and every non-trifecta ticket
    kind — is kept exactly as published. Only the trifecta
    recommendation is narrowed: in the grouped recommendedBets
    (top level, and the prediction block's mirror, which the
    publisher always writes identical to it) every stored
    combination whose first leg is not a mark-rank 1-2 runner is
    dropped, and in the unified ticket plan the 3連単 items are
    filtered the same way. The result must equal the canonical
    R24 construction on the stored marks exactly, or the upgrade
    aborts (returns None; the caller keeps the frozen forecast).
    The receipt is re-sealed over the modified unified forecast
    and the revision is stamped kind "ticket-r24-upgrade" with the
    first publication time preserved.
    """
    import copy

    from rewrite.analysis.tickets import formation_r24_selections

    mark_order = info["markOrder"]
    top_two = set(mark_order[:2])
    expected = set(formation_r24_selections(mark_order))

    def _narrow(bets):
        if not isinstance(bets, list):
            return None
        out = []
        for entry in bets:
            if not isinstance(entry, dict):
                return None
            entry = copy.deepcopy(entry)
            if entry.get("kind") == "3連単":
                try:
                    kept = [list(combo) for combo in entry.get("combos") or []
                            if int(combo[0]) in top_two]
                    kept_set = {tuple(int(n) for n in combo)
                                for combo in kept}
                except (TypeError, ValueError, IndexError):
                    return None
                if kept_set != expected:
                    return None
                entry["combos"] = kept
                entry["points"] = len(kept)
            out.append(entry)
        return out

    new = copy.deepcopy(old)
    narrowed = _narrow(new.get("recommendedBets"))
    if narrowed is None:
        return None
    new["recommendedBets"] = narrowed
    prediction = new.get("prediction")
    if isinstance(prediction, dict):
        # The publisher writes prediction.recommendedBets identical
        # to the top-level list; the API projection strips it from
        # the read, so restore the mirror from the narrowed list
        # rather than dropping the stored block.
        prediction["recommendedBets"] = copy.deepcopy(narrowed)
    unified = new.get("unifiedForecast")
    if not isinstance(unified, dict):
        return None
    plan = unified.get("ticketPlan")
    if not isinstance(plan, dict) or not isinstance(plan.get("items"), list):
        return None
    items = []
    for item in plan["items"]:
        if isinstance(item, dict) and item.get("kind") == "3連単":
            combo = item.get("combo") or []
            try:
                first = int(combo[0])
            except (TypeError, ValueError, IndexError):
                return None
            if first not in top_two:
                continue
        items.append(item)
    plan["items"] = items
    unified["receiptSha256"] = _canonical_receipt(unified)

    previous = (old.get("preparedMeta") or {}).get("rewritePublish") or {}
    prev_revision = previous.get("revision")
    prev_count = (prev_revision.get("revisionCount")
                  if isinstance(prev_revision, dict) else None)
    meta = dict(old.get("preparedMeta") or {})
    marker = dict(previous)
    marker["publishedAt"] = captured
    marker["receiptSha256"] = unified["receiptSha256"]
    marker["firstPublishedAt"] = (
        info.get("firstPublishedAt") or info.get("publishedAt") or captured)
    marker["revision"] = {
        "kind": "ticket-r24-upgrade",
        "reason": "ticket-r24-upgrade",
        "revisedAt": captured,
        "revisionCount": (prev_count if isinstance(prev_count, int)
                          else 0) + 1,
        "previousReceiptSha256": info.get("receipt")
        or previous.get("receiptSha256"),
        "previousAbilityLane": info.get("previousAbilityLane"),
        "abilityLane": info.get("previousAbilityLane"),
        "note": ("one-time ticket-R24 upgrade (user order "
                 "2026-11-08): the production trifecta "
                 "recommendation switched from formation B (win "
                 "leg = mark ranks 1-3, 36 points) to R24 (win "
                 "leg = mark ranks 1-2, 24 points); probabilities, "
                 "marks and every other ticket kind are the stored "
                 "ones, only the trifecta recommendation was "
                 "narrowed to the R24 subset of the stored "
                 "combinations"),
    }
    meta["rewritePublish"] = marker
    new["preparedMeta"] = meta
    return new, unified["receiptSha256"]


def _ticket_pool4_upgrade_info(old: dict, now: datetime) -> dict | None:
    """Facts for the one-time ticket-pool4 upgrade of a frozen NAR race.

    The NAR sibling of _ticket_r24_upgrade_info, under the same
    rules. A stored forecast qualifies only when ALL of these hold:

    - the race is NAR (race id prefix "nar-", the same identity
      test the env-repair upgrade uses — JRA races keep R24 and
      never qualify);
    - it carries this lane's publish marker, it has not already
      been re-issued by this upgrade (exactly-once), and its
      marker does not already record the P4A2 ticket formation
      (a race first-published with P4A2 is final);
    - the post is still at least TICKET_POOL4_UPGRADE_MIN_LEAD away;
    - the stored mark order is readable and identical in both
      stored mark blocks, with all five marks present (with fewer
      marks the R24 and P4A2 constructions coincide, so there is
      nothing to narrow);
    - the stored recommended trifecta is still exactly the R24
      construction on those marks (a race already carrying the
      P4A2 subset, a formation-B trifecta — that is the R24
      upgrade's input, handled by its own step first — or anything
      else, is left alone: the upgrade narrows R24 to P4A2 and
      invents nothing).

    Anything unreadable simply does not qualify; the caller keeps
    the frozen forecast (fail-closed).
    """
    race_id = str(old.get("id") or "")
    if not race_id.startswith("nar-"):
        return None
    marker = (old.get("preparedMeta") or {}).get("rewritePublish")
    if not isinstance(marker, dict):
        return None
    revision = marker.get("revision")
    if isinstance(revision, dict) and (
            revision.get("kind") == "ticket-pool4-upgrade"
            or revision.get("reason") == "ticket-pool4-upgrade"):
        return None
    formation = marker.get("ticketFormation")
    if isinstance(formation, dict) and (
            formation.get("formation") == NAR_TRIFECTA_FORMATION):
        return None
    post = _post_at(old)
    if post is None or post - now < TICKET_POOL4_UPGRADE_MIN_LEAD:
        return None
    unified = old.get("unifiedForecast")
    if not isinstance(unified, dict):
        return None
    if not isinstance(unified.get("ticketPlan"), dict):
        return None
    mark_order = _stored_mark_order(old)
    if mark_order is None or len(mark_order) < 5:
        return None
    from rewrite.analysis.tickets import (
        formation_pool4_axis2_selections, formation_r24_selections)
    trifecta = None
    for entry in old.get("recommendedBets") or []:
        if isinstance(entry, dict) and entry.get("kind") == "3連単":
            trifecta = entry
            break
    if trifecta is None:
        return None
    try:
        stored = {tuple(int(n) for n in combo)
                  for combo in trifecta.get("combos") or []}
    except (TypeError, ValueError):
        return None
    if stored == set(formation_pool4_axis2_selections(mark_order)):
        return None  # already P4A2: final
    if stored != set(formation_r24_selections(mark_order)):
        return None  # not the R24 construction: do not guess
    return {"publishedAt": marker.get("publishedAt"),
            "firstPublishedAt": marker.get("firstPublishedAt"),
            "previousAbilityLane": marker.get("abilityLane"),
            "reason": "ticket-pool4-upgrade",
            "markOrder": mark_order}


def _apply_ticket_pool4_upgrade(old: dict, info: dict, captured: str):
    """Build the ticket-pool4 upgrade re-issue of a frozen NAR forecast.

    Surgical by construction, exactly like _apply_ticket_r24_upgrade:
    the stored forecast — probabilities, marks, diagnosis, odds, EV
    blocks and every non-trifecta ticket kind — is kept exactly as
    published. Only the trifecta recommendation is narrowed: in the
    grouped recommendedBets (top level, and the prediction block's
    mirror, which the publisher always writes identical to it) every
    stored combination carrying a leg outside the top four marks is
    dropped (the fifth mark, ☆, was the only such leg in an R24
    combination), and in the unified ticket plan the 3連単 items are
    filtered the same way. The result must equal the canonical P4A2
    construction on the stored marks exactly, or the upgrade aborts
    (returns None; the caller keeps the frozen forecast). The
    receipt is re-sealed over the modified unified forecast and the
    revision is stamped kind "ticket-pool4-upgrade" with the first
    publication time preserved; the marker also gains the
    ticketFormation entry fresh NAR publications carry.
    """
    import copy

    from rewrite.analysis.tickets import formation_pool4_axis2_selections

    mark_order = info["markOrder"]
    leg_pool = set(mark_order[:4])
    expected = set(formation_pool4_axis2_selections(mark_order))

    def _narrow(bets):
        if not isinstance(bets, list):
            return None
        out = []
        for entry in bets:
            if not isinstance(entry, dict):
                return None
            entry = copy.deepcopy(entry)
            if entry.get("kind") == "3連単":
                try:
                    kept = [list(combo) for combo in entry.get("combos") or []
                            if all(int(n) in leg_pool for n in combo)]
                    kept_set = {tuple(int(n) for n in combo)
                                for combo in kept}
                except (TypeError, ValueError, IndexError):
                    return None
                if kept_set != expected:
                    return None
                entry["combos"] = kept
                entry["points"] = len(kept)
            out.append(entry)
        return out

    new = copy.deepcopy(old)
    narrowed = _narrow(new.get("recommendedBets"))
    if narrowed is None:
        return None
    new["recommendedBets"] = narrowed
    prediction = new.get("prediction")
    if isinstance(prediction, dict):
        # The publisher writes prediction.recommendedBets identical
        # to the top-level list; the API projection strips it from
        # the read, so restore the mirror from the narrowed list
        # rather than dropping the stored block.
        prediction["recommendedBets"] = copy.deepcopy(narrowed)
    unified = new.get("unifiedForecast")
    if not isinstance(unified, dict):
        return None
    plan = unified.get("ticketPlan")
    if not isinstance(plan, dict) or not isinstance(plan.get("items"), list):
        return None
    items = []
    for item in plan["items"]:
        if isinstance(item, dict) and item.get("kind") == "3連単":
            combo = item.get("combo") or []
            try:
                legs = [int(n) for n in combo]
            except (TypeError, ValueError, IndexError):
                return None
            if not all(n in leg_pool for n in legs):
                continue
        items.append(item)
    plan["items"] = items
    unified["receiptSha256"] = _canonical_receipt(unified)

    previous = (old.get("preparedMeta") or {}).get("rewritePublish") or {}
    prev_revision = previous.get("revision")
    prev_count = (prev_revision.get("revisionCount")
                  if isinstance(prev_revision, dict) else None)
    meta = dict(old.get("preparedMeta") or {})
    marker = dict(previous)
    marker["publishedAt"] = captured
    marker["receiptSha256"] = unified["receiptSha256"]
    marker["firstPublishedAt"] = (
        info.get("firstPublishedAt") or info.get("publishedAt") or captured)
    marker["ticketFormation"] = {
        "formation": NAR_TRIFECTA_FORMATION, "scope": "nar-only"}
    marker["revision"] = {
        "kind": "ticket-pool4-upgrade",
        "reason": "ticket-pool4-upgrade",
        "revisedAt": captured,
        "revisionCount": (prev_count if isinstance(prev_count, int)
                          else 0) + 1,
        "previousReceiptSha256": info.get("receipt")
        or previous.get("receiptSha256"),
        "previousAbilityLane": info.get("previousAbilityLane"),
        "abilityLane": info.get("previousAbilityLane"),
        "note": ("one-time ticket-pool4 upgrade (user order "
                 "2026-11-12): the NAR trifecta recommendation "
                 "switched from R24 (leg pool = mark ranks 1-5, "
                 "24 points) to pool4-axis2 (leg pool = mark "
                 "ranks 1-4, win leg = mark ranks 1-2, 12 "
                 "points); probabilities, marks and every other "
                 "ticket kind are the stored ones, only the "
                 "trifecta recommendation was narrowed to the "
                 "pool4-axis2 subset of the stored combinations"),
    }
    meta["rewritePublish"] = marker
    new["preparedMeta"] = meta
    return new, unified["receiptSha256"]


def _is_inactive(horse: dict) -> bool:
    if horse.get("scratched") or horse.get("withdrawn"):
        return True
    status = str(horse.get("status") or "")
    return any(s in status for s in SCRATCH_STATUSES)


def _post_at(detail: dict) -> datetime | None:
    raw = detail.get("scheduledStartTime") or detail.get("startTime")
    date = detail.get("date")
    if not raw or not date:
        return None
    try:
        return datetime.fromisoformat(f"{date}T{str(raw)[:5]}:00+09:00")
    except ValueError:
        return None


def _active_roster(detail: dict) -> list[tuple[int, str]]:
    """The detail's current active roster, built exactly as the
    receipt roster is built at publish time."""
    return sorted(
        (int(h["horseNumber"]), str(h.get("name") or ""))
        for h in detail.get("horses") or []
        if isinstance(h, dict) and h.get("horseNumber")
        and not _is_inactive(h))


def _projection_tombstone(old: dict) -> bool:
    """Whether this read carries the API worker's projection tombstone.

    The kraiz-api GET projection (publicRace / authorizedStage64)
    honours only a stored detail whose top-level predictionStatus is
    exactly "ready". Anything else — including a complete, valid
    publication of this lane whose stored status reads
    "unified-reference-ready" (the Python delivery projection's
    vocabulary, carried into stored details by prepared-detail
    writes) — is served as predictionStatus "disabled" /
    predictionModelVersion "arvexq-prediction-removed" with the
    prediction and predictionMarks blocks stripped. The lane marker
    (preparedMeta.rewritePublish) and the unified forecast pass
    through that projection untouched, so a tombstoned read can
    still be verified against them; the two top-level status fields
    cannot — they are the projection's values, not the stored
    detail's.
    """
    return (old.get("predictionStatus") == "disabled"
            and old.get("predictionModelVersion")
            == "arvexq-prediction-removed")


def _freeze_decision(old: dict):
    """Classify a stored detail against this lane's frozen publication.

    Returns None when the race was never published ready by this lane
    (normal first publication), ("frozen", receipt) when the stored
    ready forecast must be left byte-stable, or ("reissue", info)
    when the active roster changed since the frozen publication.
    A detail that carries this lane's ready markers but whose frozen
    state cannot be read consistently raises ValueError; the caller
    fails closed (skip, no overwrite) rather than guess.

    A read carrying the API projection's tombstone (see
    _projection_tombstone) is classified on the lane marker and the
    unified forecast alone: the projection rewrites the top-level
    status fields and strips blocks, but the marker receipt must
    still equal the unified forecast's receipt and the receipt
    roster must still match the active roster before the race may
    be treated as this lane's frozen publication.
    """
    marker = (old.get("preparedMeta") or {}).get("rewritePublish")
    if not isinstance(marker, dict):
        return None
    # Publications stamped by this lane under the current OR the
    # previous model version are this lane's frozen state: a model
    # version bump must not silently unfreeze (and recompute) a
    # forecast that is already on sale. Movement between lanes
    # happens only through the explicit lane-upgrade re-issue.
    if marker.get("modelVersion") not in (MODEL_VERSION,
                                          PREVIOUS_MODEL_VERSION):
        return None
    if not _projection_tombstone(old):
        if old.get("predictionStatus") != "ready":
            return None
        if old.get("predictionModelVersion") not in (MODEL_VERSION,
                                                     PREVIOUS_MODEL_VERSION):
            return None
    unified = old.get("unifiedForecast")
    if not isinstance(unified, dict):
        raise ValueError("lane-marked ready detail has no unifiedForecast")
    receipt = unified.get("receiptSha256")
    if not receipt or marker.get("receiptSha256") != receipt:
        raise ValueError(
            "lane marker receipt does not match the stored unified forecast")
    roster = unified.get("roster")
    if not isinstance(roster, list):
        raise ValueError("stored unified forecast has no receipt roster")
    frozen_roster = sorted(
        (int(r["horseNumber"]), str(r.get("name") or ""))
        for r in roster
        if isinstance(r, dict) and r.get("horseNumber"))
    if len(frozen_roster) != len(roster):
        raise ValueError("stored receipt roster has unreadable entries")
    current_roster = _active_roster(old)
    if current_roster == frozen_roster:
        return "frozen", receipt
    frozen_by_no = dict(frozen_roster)
    current_by_no = dict(current_roster)
    info = {
        "receipt": receipt,
        "publishedAt": marker.get("publishedAt"),
        "added": sorted(set(current_by_no) - set(frozen_by_no)),
        "removed": sorted(set(frozen_by_no) - set(current_by_no)),
        "renamed": sorted(
            no for no in set(frozen_by_no) & set(current_by_no)
            if frozen_by_no[no] != current_by_no[no]),
    }
    return "reissue", info


def _has_result(detail: dict) -> bool:
    result = detail.get("result")
    if not isinstance(result, dict):
        return False
    return bool(result.get("finishers")) or result.get("status") in (
        "finished", "確定", "結果確定")


def _canonical_receipt(product: dict) -> str:
    # Value-canonical receipt (shared with the verifier): integral floats
    # hash as ints, so the receipt survives the JS re-serialization the
    # payload undergoes on its way to and from D1. See
    # arvexq/prediction/unified_product.py canonical_receipt.
    from arvexq.prediction.unified_product import canonical_receipt
    return canonical_receipt(product)


def _build_mass_feature_archive(old: dict):
    """Freeze the pre-off mass-feature archive for a publication.

    Returns (archive, status): archive is the lossless transport
    envelope produced by mass_feature_transport.archive_snapshot
    (the exact producer pack_mass_detail uses) or None; status is a
    small dict describing the outcome for the caller to stamp/count.

    Why this exists (2026-11-11): the legacy persistence path froze
    a mass-feature snapshot whenever a detail carrying a
    preRacePrediction lock was stored, and protect_sync later packed
    it into massFeatureArchive. This lane — the sole forecast
    producer since the cutover — never carried that lock, so no
    published detail has carried the archive since 2026-10-17 while
    v9b publications only exist from 2026-11-04: the sealed-forecast
    x feature-archive intersection is empty, and no same-race model
    comparison can ever be graded from stored data. Freezing the
    matrix here, from the same pre-off input detail the forecast is
    computed from, restarts that accumulation.

    The feature factory reads only pre-race facts (past runs strictly
    before the race date, entries, and the market as observed in the
    input detail), and the snapshot's featureHash is the origin hash
    the transport re-verifies, so the archive's originHashVerified
    is earned, not asserted. pack_mass_detail itself is not reused:
    it requires a preRacePrediction lock in the detail, and this
    lane's provenance anchor is the sealed publication (receipt +
    lane marker) — fabricating a lock would change other lanes'
    semantics. The archive is research evidence only: it feeds no
    mark, probability, ticket or receipt.

    A failure never blocks publication (the masterAnalysis shadow
    rule); the caller stamps and counts it instead.
    """
    try:
        from arvexq.ingest.banei import is_banei
        if is_banei(old.get("track"), old.get("id")):
            return None, {"status": "excluded-banei"}
        from arvexq.prediction.mass_feature_factory import (
            FEATURE_SCHEMA_VERSION)
        from arvexq.prediction.mass_feature_snapshot import (
            SNAPSHOT_VERSION, build_mass_feature_snapshot)
        from arvexq.prediction.mass_feature_transport import (
            archive_snapshot)
        snapshot = build_mass_feature_snapshot(old)
        archive = archive_snapshot(
            snapshot,
            race_id=str(old.get("id") or ""),
            race_date=str(old.get("date") or ""))
        return archive, {
            "status": "attached",
            "featureHash": archive["featureHash"],
            "rawBytes": archive["rawBytes"],
            "payloadBytes": len(archive["payload"]),
            "horseCount": archive["horseCount"],
            "schemaVersion": FEATURE_SCHEMA_VERSION,
            "snapshotVersion": SNAPSHOT_VERSION,
        }
    except Exception as exc:
        return None, {"status": "error",
                      "error": f"{type(exc).__name__}: {exc}"}


def _market_marks_rebuild(forecast, old: dict, race_date: str):
    """Odds-marks stage: rebuild the forecast on the market vector.

    Returns (new_forecast, info) when the payload's own card rows
    carry a real win odd (> 1.0, never a row flagged oddsForecast)
    for every runner of the materials-lane forecast; otherwise
    None and the caller keeps the materials-only forecast. The
    issued vector is the pure market vector (odds-marks-v2,
    2026-12-06 user order): the ranking is exactly the win-odds
    order and every runner's strength is its own market-implied
    probability — the inverse odds, normalised. The materials
    model no longer reorders anything (odds-marks-v1 let its
    order decide inside a narrow odds band); its vector survives
    only in the stamp's engineProbabilities, the nightly
    shadow's counterfactual input. Marks, tickets and the bet
    plan below all derive from this one vector, exactly as they
    derive from the materials vector when the stage does not
    apply.
    """
    from rewrite.analysis.forecast import (
        RaceForecast as _MmRaceForecast,
        RunnerForecast as _MmRunnerForecast,
        _assign_marks as _mm_assign_marks)
    from rewrite.safety.probability import (
        distribution as _mm_distribution,
        marginals as _mm_marginals)
    odds: dict[int, float] = {}
    for h in old.get("horses") or []:
        if not isinstance(h, dict) or _is_inactive(h):
            continue
        num = h.get("horseNumber")
        val = h.get("winOdds")
        if not isinstance(num, int) or isinstance(num, bool):
            continue
        if h.get("oddsForecast"):
            continue
        if isinstance(val, (int, float)) and not isinstance(val, bool) \
                and float(val) > 1.0:
            odds[num] = float(val)
    runners = list(forecast.runners)
    if len(runners) < 3 or len(odds) < 3:
        return None
    if any(r.number not in odds for r in runners):
        return None
    inv = {n: 1.0 / odds[n] for n in (r.number for r in runners)}
    total = sum(inv.values())
    if total <= 0:
        return None
    market = {n: v / total for n, v in inv.items()}
    order = sorted(market, key=lambda n: (odds[n], n))
    strength = dict(market)
    pl = _mm_marginals(_mm_distribution(
        dict(strength), discount=_place_discount(race_date)))
    marks = _mm_assign_marks(order, pl)
    new_forecast = _MmRaceForecast(
        forecast.race_id, forecast.beta, forecast.probability_status,
        tuple(
            _MmRunnerForecast(
                number=r.number, name=r.name,
                ability_score=r.ability_score,
                strength=round(strength[r.number], 6),
                pace_adjustment=r.pace_adjustment,
                pace_reasons=r.pace_reasons,
                p_win=round(pl[r.number][0], 4),
                p_top2=round(pl[r.number][1], 4),
                p_top3=round(pl[r.number][2], 4),
                mark=marks.get(r.number, ""),
                status=r.status)
            for r in runners),
        "ok")
    # The exact market vector this stage consumes (F4, 2026-12-06
    # chain audit): the payload's odds rows keep moving after the
    # publication (later cycles refresh them in place), so a stamp
    # that records only the source and the update time cannot
    # prove afterwards which odds the issued probabilities were
    # derived from — the 2026-12-06 Saga 1R publication could not
    # be re-derived for exactly this reason. The stamp therefore
    # preserves the consumed win odds verbatim, per runner, plus
    # a sha256 of the canonical form for a cheap equality check.
    # Recording only, exactly like engineProbabilities below:
    # nothing downstream reads this back into a publication.
    consumed_odds = [{"horseNumber": n, "winOdds": odds[n]}
                     for n in sorted(r.number for r in runners)]
    consumed_sha = sha256(json.dumps(
        consumed_odds, separators=(",", ":"), sort_keys=True
    ).encode()).hexdigest()
    info = {"applied": True, "version": ODDS_MARKS_VERSION,
            "mode": "pure-market",
            "oddsSource": old.get("oddsSource"),
            "oddsUpdatedAt": old.get("oddsUpdatedAt"),
            "runners": len(order),
            "marketOdds": consumed_odds,
            "marketOddsSha256": consumed_sha,
            # The materials-only vector this stage replaces,
            # preserved verbatim (same rounding as the issued
            # win/top3 dicts in build_publish_detail) so the
            # nightly odds-marks shadow can rebuild the plan the
            # engine would have issued and score it against the
            # issued plan. Recording only — nothing downstream
            # reads this back into a publication.
            "engineProbabilities": [
                {"horseNumber": r.number,
                 "winProbability": round(r.p_win or 0.0, 6),
                 "top3Probability": round(r.p_top3 or 0.0, 6)}
                for r in sorted(runners, key=lambda r: r.number)]}
    return new_forecast, info


def build_publish_detail(old_detail: dict, summary: dict, now: datetime,
                         day_races: list | None = None):
    """Return (new_detail, receipt) or (None, reason) when not publishable.

    day_races: the date's same-day-bias snapshots (see
    _day_race_snapshot) the caller has accumulated so far this
    run, in post order — the bias-pace term's source pool.
    None (the default) leaves the term exactly as v11."""
    from arvexq.ingest.full_snapshot_codec import unpack_detail
    from arvexq.prediction.unified_product import race_family

    old = unpack_detail(old_detail)
    # Race binding: the summary supplies the race identity (normalize
    # prefers it) while the runners come from the detail. The caller
    # fetched both by the same race id, but assert the merge point
    # itself: a summary/detail pair that names different races must
    # never be published as one race's forecast.
    summary_id = str(summary.get("race_id") or summary.get("id") or "")
    detail_id = str(old.get("id") or "")
    if summary_id and detail_id and summary_id != detail_id:
        return None, (f"identity mismatch: summary {summary_id} vs "
                      f"detail {detail_id}; not publishing")
    if _has_result(old):
        return None, "already has a result"
    post = _post_at(old)
    if post is None or now >= post:
        return None, "post time reached or unknown"
    # Forecast freeze: a race this lane already published ready is
    # never recomputed. A roster change re-issues it (stamped as a
    # revision below); so does the one-time odds-free upgrade of a
    # forecast frozen on a retired lane before the date's materials
    # records landed (see _oddsfree_upgrade_info), and the one-time
    # odds-marks upgrade of a publication that missed the complete
    # real market at first publication (see
    # _odds_marks_upgrade_info). Unreadable
    # frozen state fails closed.
    try:
        freeze = _freeze_decision(old)
    except Exception as exc:  # state unreadable: do not overwrite
        return None, (f"frozen-state unreadable ({type(exc).__name__}: "
                      f"{exc}); not overwriting")
    reissue = None
    oddsfree_upgrade = None
    odds_marks_upgrade = None
    if freeze is not None:
        if freeze[0] == "frozen":
            # The full-rebuild freeze exceptions: a forecast
            # frozen on a retired lane before the date's
            # materials records landed is re-issued once on the
            # materials-only lane (see _oddsfree_upgrade_info);
            # a materials-only publication that missed the
            # complete real market at first publication is
            # re-issued once on that market when a later cycle's
            # payload carries it (see _odds_marks_upgrade_info).
            # Every older full-rebuild exception (lane / blend /
            # env-repair / decay / nk-materials / career / guard /
            # fresh-blend) moved a forecast between stages of the
            # retired forecast stack and was deleted with that
            # stack on 2026-11-30 (user order: the old method is
            # not kept alongside the new one). What remains below
            # the odds-free upgrade is surgical: the place-EV and
            # ticket upgrades apply on top of the stored forecast
            # and never recompute a probability. Anything else
            # stays frozen.
            oddsfree_upgrade = _oddsfree_upgrade_info(old, now)
            if oddsfree_upgrade is not None:
                oddsfree_upgrade["receipt"] = freeze[1]
            elif (odds_marks_upgrade := _odds_marks_upgrade_info(
                    old, now)) is not None:
                # A full rebuild follows, and the odds-marks
                # stage inside it re-bases the race on the
                # market the payload carries now; the surgical
                # upgrades below are subsumed (the rebuild
                # regenerates every ticket block at the current
                # formations). The guard behind the stage keeps
                # the frozen forecast when the stage does not
                # land.
                odds_marks_upgrade["receipt"] = freeze[1]
            else:
                place_ev_upgrade = _place_ev_upgrade_info(old, now)
                if place_ev_upgrade is None:
                    # The last freeze exceptions, both surgical
                    # ticket upgrades that apply on top of the
                    # freshest stored forecast and never undo a
                    # place-EV upgrade: a forecast
                    # frozen with the formation-B trifecta is
                    # re-issued once with the recommendation
                    # narrowed to R24 (see
                    # _ticket_r24_upgrade_info); a NAR forecast
                    # frozen with the R24 trifecta is likewise
                    # re-issued once narrowed to pool4-axis2
                    # (see _ticket_pool4_upgrade_info). A race
                    # carrying the B form takes the R24 step
                    # first and the pool4 step on a later pass.
                    # Anything else stays frozen.
                    # Before the formation narrowings, the
                    # original-plan re-basing (2026-12-15): a
                    # forecast frozen with the issued-probability
                    # plan is re-issued once on the ORIGINAL
                    # marks' probability when the pack carries
                    # the original block (see
                    # _original_plan_upgrade_info).
                    original_plan_upgrade = \
                        _original_plan_upgrade_info(old, now)
                    if original_plan_upgrade is not None:
                        if _projection_tombstone(old):
                            return None, (
                                f"frozen: already published ready "
                                f"(receipt {str(freeze[1])[:12]}…); "
                                f"original-plan upgrade deferred: "
                                f"the API projection does not carry "
                                f"the stored prediction blocks for "
                                f"this race")
                        original_plan_upgrade["receipt"] = freeze[1]
                        upgraded = _apply_original_plan_upgrade(
                            old, original_plan_upgrade,
                            now.isoformat(timespec="seconds"))
                        if upgraded is None:
                            return None, (
                                f"frozen: already published ready "
                                f"(receipt {str(freeze[1])[:12]}…); "
                                f"original-plan upgrade could not "
                                f"be computed from the stored "
                                f"product; keeping the frozen "
                                f"forecast")
                        return upgraded
                    ticket_upgrade = _ticket_r24_upgrade_info(old, now)
                    upgrade_apply = _apply_ticket_r24_upgrade
                    upgrade_label = "ticket-R24"
                    if ticket_upgrade is None:
                        ticket_upgrade = _ticket_pool4_upgrade_info(
                            old, now)
                        upgrade_apply = _apply_ticket_pool4_upgrade
                        upgrade_label = "ticket-pool4"
                    if ticket_upgrade is None:
                        return None, (
                            f"frozen: already published ready "
                            f"(receipt {str(freeze[1])[:12]}…); "
                            f"roster unchanged")
                    if _projection_tombstone(old):
                        # The surgical ticket upgrade rebuilds
                        # the recommendation blocks from the
                        # stored detail; through the API
                        # projection the prediction blocks are
                        # stripped, so applying it from this
                        # read could damage the publication.
                        # Keep the frozen forecast and leave
                        # the upgrade pending for a read that
                        # carries the stored blocks.
                        return None, (
                            f"frozen: already published ready "
                            f"(receipt {str(freeze[1])[:12]}…); "
                            f"{upgrade_label} upgrade deferred: the "
                            f"API projection does not carry the "
                            f"stored prediction blocks for this "
                            f"race")
                    ticket_upgrade["receipt"] = freeze[1]
                    upgraded = upgrade_apply(
                        old, ticket_upgrade,
                        now.isoformat(timespec="seconds"))
                    if upgraded is None:
                        return None, (
                            f"frozen: already published ready "
                            f"(receipt {str(freeze[1])[:12]}…); "
                            f"{upgrade_label} upgrade could not be "
                            f"computed from the stored product; "
                            f"keeping the frozen forecast")
                    return upgraded
                if _projection_tombstone(old):
                    # The surgical place-EV upgrade rebuilds the
                    # marks and prediction blocks from the stored
                    # detail; through the API projection those
                    # blocks are stripped, so applying it from
                    # this read would damage the publication.
                    # Keep the frozen forecast and leave the
                    # upgrade pending for a read that carries
                    # the stored blocks.
                    return None, (
                        f"frozen: already published ready "
                        f"(receipt {str(freeze[1])[:12]}…); "
                        f"place-EV upgrade deferred: the API "
                        f"projection does not carry the stored "
                        f"prediction blocks for this race")
                place_ev_upgrade["receipt"] = freeze[1]
                upgraded = _apply_place_ev_upgrade(
                    old, place_ev_upgrade,
                    now.isoformat(timespec="seconds"))
                if upgraded is None:
                    return None, (
                        f"frozen: already published ready "
                        f"(receipt {str(freeze[1])[:12]}…); "
                        f"place-EV upgrade could not be computed "
                        f"from the stored product; keeping the "
                        f"frozen forecast")
                return upgraded
        else:
            reissue = freeze[1]
    race = normalize_race(summary, old, source="production-api-readback")
    race_date = str(old.get("date") or race.date or "")
    segment = race.segment.value
    # The payload's own win odds at compute time, read once
    # here: the debut lane's base vector is built from them
    # below (never final odds, never imputed).
    win_odds = {
        r.number: r.win_odds.value
        for r in race.runners
        if r.win_odds.present
        and isinstance(r.win_odds.value, (int, float))
    }
    forecast = None
    used_v8 = False
    used_debut = False
    nar_evidence_decay = False
    v8_fallback_status = None
    if segment == "debut":
        # Debut lane (2026-11-28 — see the module docstring): no
        # ability vector exists for the segment (every runner is
        # a first starter; the v1 scaffolding below can only
        # answer "insufficient-scored-runners"), so the race
        # stands on the market base. Until the payload's win odds
        # cover every active runner the race DEFERS — the same
        # wait-for-the-input pattern the retired v8-extras
        # deferral used — instead of first-publishing on a
        # partial market; a later cycle publishes it once the
        # market is complete, and the freeze then holds it like
        # any other publication.
        forecast = forecast_debut_market(race, win_odds)
        if forecast.status != "ok":
            return None, (f"deferred: debut market not complete "
                          f"for {race.race_id}; first publication "
                          f"waits for win odds covering every "
                          f"active runner")
        used_debut = True
    elif segment == "jumps":
        # Jumps races are not published: no lane covers the
        # segment (the odds-free JRA lane's records exclude them
        # and the debut lane is for first starters). Until
        # 2026-11-30 the retired clean-forecast path issued them
        # on a v1 vector; with that path deleted the standing
        # exclusion is structural — the race is not published,
        # and this reason is its record in the run.
        return None, ("excluded: jumps races are not published "
                      "(no forecast lane covers the jumps "
                      "segment)")
    else:
        # Ability scaffolding for the materials-only lanes: the
        # v8 layer when the date's extras carry the race, else
        # the v1 prior. The scaffolding supplies the runner
        # ability scores and pace fields the published product
        # displays; its probabilities NEVER reach the product —
        # the odds-free lane blocks below replace the vector
        # wholesale, and a race the lane does not apply to is
        # not published at all (the fail-closed guard behind the
        # lane blocks). Until 2026-11-30 this build continued
        # into the v9b post-processing and the clean-forecast
        # foundation and could publish on those vectors; both
        # stages are deleted.
        if race_date >= V8_CUTOVER_DATE and segment in V8_WEIGHTS:
            entry = _load_v8_extras(race_date).get(race.race_id)
            raw_extras = entry.get("extras") if isinstance(
                entry, dict) else None
            if isinstance(raw_extras, dict) and raw_extras:
                try:
                    extras = {int(n): v for n, v in raw_extras.items()
                              if isinstance(v, dict)}
                except (TypeError, ValueError):
                    extras = {}
                if extras:
                    v8_forecast = forecast_race_v8(
                        race, extras,
                        evidence_decay_k=(NAR_EVIDENCE_DECAY_K
                                          if segment == "nar"
                                          else None))
                    if v8_forecast.status == "ok":
                        forecast = v8_forecast
                        used_v8 = True
                        nar_evidence_decay = segment == "nar"
                    else:
                        v8_fallback_status = v8_forecast.status
        if forecast is None:
            forecast = forecast_race(
                race, beta=LANE_BETA,
                weights=LANE_WEIGHTS.get(segment, {}))
        if forecast.status != "ok":
            return None, f"forecast not ok: {forecast.status}"
    pace = forecast_pace(race)
    # Same-day bias pace (display only — it never moves a
    # probability): computed from the date's nk materials entry
    # when one exists and carried on the detail's bias block
    # below. Until 2026-11-30 this was computed inside the
    # clean-forecast foundation block; the foundation is
    # deleted, the display stays.
    nk_entry = None
    bias_overlay = None
    if (used_v8 or used_debut) \
            and race_date >= NK_MATERIALS_CUTOVER_DATE:
        nk_entry = _load_nk_materials(race_date).get(race.race_id)
        if nk_entry is not None:
            bias_overlay = _bias_pace_overlay(
                summary, old, race_date, nk_entry, day_races,
                len(race.runners))
    # Odds-free NAR lane (see ODDSFREE_NAR_CUTOVER_DATE above):
    # replaces the scaffolding vector wholesale for
    # gate-passing NAR races, so marks, tickets and the master
    # shadow below all derive from the materials-only
    # probabilities. Runs on the full-build path only (surgical
    # upgrades returned earlier); it is the only stage that
    # sets this race's probabilities.
    oddsfree_info: dict = {"applied": False}
    if segment == "nar" and race_date >= ODDSFREE_NAR_CUTOVER_DATE:
        from arvexq.prediction.oddsfree_nar import (
            predict_race as _oddsfree_predict)
        try:
            _of = _oddsfree_predict(
                race_date, race.race_id,
                {r.number: r.name for r in forecast.runners})
        except Exception as exc:  # a lane failure must not take
            # the whole publish run down — but with the fallback
            # abolished (2026-11-30, user order) it must not
            # quietly publish on the incumbent lane either: the
            # race is not published, and the error is its SKIP
            # record.
            return None, (f"oddsfree-nar: not publishing — the "
                          f"materials lane errored "
                          f"({type(exc).__name__}: {exc}); a race "
                          f"whose materials gate cannot be passed "
                          f"is not issued on any lane")
        if _of["status"] == "blocked":
            _names = "、".join(
                f"{u['number']}番{u['name'] or ''}"
                for u in _of["unevaluated"])
            return None, (f"oddsfree-nar: the materials record "
                          f"does not cover {_names}; not "
                          f"publishing a partial-field forecast")
        if _of["status"] == "fallback":
            # No-fallback (2026-11-30, user order): the gate was
            # not passed, so the race is not issued — not on the
            # materials lane and not on the incumbent lane. The
            # gate reason and the per-signal coverage are the
            # race's record (the run's SKIP line); no pack, marks
            # or tickets are produced for it.
            return None, (f"oddsfree-nar: not publishing — the "
                          f"materials gate was not passed "
                          f"({_of.get('reason')}); coverage "
                          f"{_oddsfree_coverage_text(_of.get('coverage'))}; "
                          f"a gate-failing race is not issued on "
                          f"any lane")
        if _of["status"] == "unavailable":
            # The date's materials records file does not exist, so
            # no race of the date can pass the gate. With the
            # fallback abolished the race is not issued on the
            # incumbent lane either.
            return None, (f"oddsfree-nar: not publishing — no "
                          f"materials records file for "
                          f"{race_date}, so the materials gate "
                          f"cannot be passed; a race without the "
                          f"materials is not issued on any lane")
        if _of["status"] != "applied":
            return None, (f"oddsfree-nar: not publishing — "
                          f"unexpected lane status "
                          f"{_of['status']!r}; failing closed")
        if _of["status"] == "applied":
            from rewrite.analysis.forecast import (
                RaceForecast as _OfRaceForecast,
                RunnerForecast as _OfRunnerForecast,
                _assign_marks as _of_assign_marks)
            from rewrite.safety.probability import (
                distribution as _of_distribution,
                marginals as _of_marginals)
            _pl = _of_marginals(_of_distribution(
                dict(_of["probs"]),
                discount=_place_discount(race_date)))
            _ranked = sorted(_pl, key=lambda n: (-_pl[n][0],
                                                 -_pl[n][2], n))
            _marks = _of_assign_marks(_ranked, _pl)
            forecast = _OfRaceForecast(
                forecast.race_id, forecast.beta,
                forecast.probability_status,
                tuple(
                    _OfRunnerForecast(
                        number=r.number, name=r.name,
                        ability_score=r.ability_score,
                        strength=round(_of["probs"][r.number], 6),
                        pace_adjustment=r.pace_adjustment,
                        pace_reasons=r.pace_reasons,
                        p_win=round(_pl[r.number][0], 4),
                        p_top2=round(_pl[r.number][1], 4),
                        p_top3=round(_pl[r.number][2], 4),
                        mark=_marks.get(r.number, ""),
                        status=r.status)
                    if r.number in _pl else r
                    for r in forecast.runners),
                "ok")
            oddsfree_info = {"applied": True, "armed": True, **_of}
            _of_hash = _oddsfree_current_record_hash(
                "nar", race_date, race.race_id)
            if _of_hash is not None:
                oddsfree_info["record_hash"] = _of_hash
            _of_train_fp = _oddsfree_train_fingerprint(
                "nar", race_date)
            if _of_train_fp is not None:
                oddsfree_info["train_fingerprint"] = _of_train_fp
    # Odds-free JRA lane (see ODDSFREE_JRA_CUTOVER_DATE above): the
    # JRA twin of the NAR lane directly above — same replacement
    # shape, so marks, tickets and the master shadow below all
    # derive from the materials-only probabilities. Runs on the
    # full-build path only; it is the only stage that sets this
    # race's probabilities.
    oddsfree_jra_info: dict = {"applied": False}
    if segment == "jra_flat" \
            and race_date >= ODDSFREE_JRA_CUTOVER_DATE:
        from arvexq.prediction.oddsfree_jra import (
            predict_race as _oddsfree_jra_predict)
        try:
            _ofj = _oddsfree_jra_predict(
                race_date, race.race_id,
                {r.number: r.name for r in forecast.runners})
        except Exception as exc:  # a lane failure must not take
            # the whole publish run down — but with the fallback
            # abolished (2026-11-30, user order) it must not
            # quietly publish on the incumbent lane either: the
            # race is not published, and the error is its SKIP
            # record.
            return None, (f"oddsfree-jra: not publishing — the "
                          f"materials lane errored "
                          f"({type(exc).__name__}: {exc}); a race "
                          f"whose materials gate cannot be passed "
                          f"is not issued on any lane")
        if _ofj["status"] == "blocked":
            _names = "、".join(
                f"{u['number']}番{u['name'] or ''}"
                for u in _ofj["unevaluated"])
            return None, (f"oddsfree-jra: the materials record "
                          f"does not cover {_names}; not "
                          f"publishing a partial-field forecast")
        if _ofj["status"] == "fallback":
            # No-fallback (2026-11-30, user order): the gate was
            # not passed, so the race is not issued — not on the
            # materials lane and not on the incumbent lane. The
            # gate reason and the per-signal coverage are the
            # race's record (the run's SKIP line); no pack, marks
            # or tickets are produced for it.
            return None, (f"oddsfree-jra: not publishing — the "
                          f"materials gate was not passed "
                          f"({_ofj.get('reason')}); coverage "
                          f"{_oddsfree_coverage_text(_ofj.get('coverage'))}; "
                          f"a gate-failing race is not issued on "
                          f"any lane")
        if _ofj["status"] == "unavailable":
            # The date's materials records file does not exist, so
            # no race of the date can pass the gate. With the
            # fallback abolished the race is not issued on the
            # incumbent lane either.
            return None, (f"oddsfree-jra: not publishing — no "
                          f"materials records file for "
                          f"{race_date}, so the materials gate "
                          f"cannot be passed; a race without the "
                          f"materials is not issued on any lane")
        if _ofj["status"] != "applied":
            return None, (f"oddsfree-jra: not publishing — "
                          f"unexpected lane status "
                          f"{_ofj['status']!r}; failing closed")
        if _ofj["status"] == "applied":
            from rewrite.analysis.forecast import (
                RaceForecast as _OfjRaceForecast,
                RunnerForecast as _OfjRunnerForecast,
                _assign_marks as _ofj_assign_marks)
            from rewrite.safety.probability import (
                distribution as _ofj_distribution,
                marginals as _ofj_marginals)
            _plj = _ofj_marginals(_ofj_distribution(
                dict(_ofj["probs"]),
                discount=_place_discount(race_date)))
            _rankedj = sorted(_plj, key=lambda n: (-_plj[n][0],
                                                   -_plj[n][2], n))
            _marksj = _ofj_assign_marks(_rankedj, _plj)
            forecast = _OfjRaceForecast(
                forecast.race_id, forecast.beta,
                forecast.probability_status,
                tuple(
                    _OfjRunnerForecast(
                        number=r.number, name=r.name,
                        ability_score=r.ability_score,
                        strength=round(_ofj["probs"][r.number], 6),
                        pace_adjustment=r.pace_adjustment,
                        pace_reasons=r.pace_reasons,
                        p_win=round(_plj[r.number][0], 4),
                        p_top2=round(_plj[r.number][1], 4),
                        p_top3=round(_plj[r.number][2], 4),
                        mark=_marksj.get(r.number, ""),
                        status=r.status)
                    if r.number in _plj else r
                    for r in forecast.runners),
                "ok")
            oddsfree_jra_info = {"applied": True, "armed": True,
                                 **_ofj}
            _ofj_hash = _oddsfree_current_record_hash(
                "jra", race_date, race.race_id)
            if _ofj_hash is not None:
                oddsfree_jra_info["record_hash"] = _ofj_hash
            _ofj_train_fp = _oddsfree_train_fingerprint(
                "jra", race_date)
            if _ofj_train_fp is not None:
                oddsfree_jra_info["train_fingerprint"] = \
                    _ofj_train_fp
    if segment == "nar" and not oddsfree_info.get("applied"):
        # Fail closed: on/after the cutover the lane block above
        # returns the race's not-published record for every
        # non-applied status, so this line is reached only
        # before the cutover — where no materials lane exists
        # for the segment and the retired routes are deleted.
        # Either way the race is not published: the materials
        # lane is the only forecast route left for the segment.
        return None, ("oddsfree-nar: not publishing — the "
                      "materials-only lane did not apply and no "
                      "other forecast route remains for this "
                      "segment")
    if segment == "jra_flat" \
            and not oddsfree_jra_info.get("applied"):
        # The JRA twin of the guard directly above.
        return None, ("oddsfree-jra: not publishing — the "
                      "materials-only lane did not apply and no "
                      "other forecast route remains for this "
                      "segment")
    if oddsfree_upgrade is not None and not (
            oddsfree_info.get("applied")
            or oddsfree_jra_info.get("applied")):
        # The upgrade was attempted but the rebuild did not land
        # on the materials-only lane (the lane block did not run
        # for this race's segment): re-issuing now would rewrite
        # a forecast on sale WITHOUT the one change that justifies
        # it. Keep the frozen forecast byte-stable; a later cycle
        # can retry while the qualification holds. (A gate
        # failure inside the lane never reaches this point: the
        # lane block itself returns the race's not-published
        # record, per the no-fallback rule.)
        return None, (f"frozen: already published ready "
                      f"(receipt "
                      f"{str(oddsfree_upgrade['receipt'])[:12]}…); "
                      f"odds-free rebuild did not land the "
                      f"materials-only lane; keeping the frozen "
                      f"forecast")
    # Odds-marks stage (2026-12-05, user order — see the module
    # docstring and _market_marks_rebuild): on the full-build
    # path only (surgical upgrades returned earlier keep the
    # stored vector, as they always have), a race with a
    # complete real market is re-based on the market-implied
    # vector before tickets, the master shadow and the payload
    # are built, so every part of the publication derives from
    # the same ranking. A race without a complete real market
    # keeps the materials-only vector.
    odds_marks_info: dict = {"applied": False}
    if segment in ("nar", "jra_flat") \
            and race_date >= ODDS_MARKS_CUTOVER_DATE:
        _mm = _market_marks_rebuild(forecast, old, race_date)
        if _mm is not None:
            forecast, odds_marks_info = _mm
    if odds_marks_upgrade is not None \
            and not odds_marks_info.get("applied"):
        # The upgrade was attempted but the rebuild did not land
        # the odds-marks stage (the market the payload carried
        # at qualification did not cover the rebuilt forecast's
        # runners): re-issuing now would rewrite a forecast on
        # sale WITHOUT the one change that justifies it. Keep
        # the frozen forecast byte-stable; a later cycle can
        # retry while the qualification holds.
        return None, (f"frozen: already published ready "
                      f"(receipt "
                      f"{str(odds_marks_upgrade['receipt'])[:12]}…); "
                      f"odds-marks rebuild did not land the "
                      f"market vector; keeping the frozen "
                      f"forecast")
    # Trifecta R24 (adopted 2026-11-08 by user order after the
    # screen on the graded 194 production races: B ROI 0.7230 ->
    # R24 0.9055): formation B's mark-order skeleton with the win
    # leg narrowed to mark ranks 1-2 (24 points). Formation B was
    # the production formation from 2026-10-31 to this switch;
    # races already frozen with the B-form trifecta are narrowed
    # by the one-time ticket-r24-upgrade above. Probabilities,
    # marks and every other ticket kind are unchanged; the
    # sealing lane keeps the legacy formation and lane v34 keeps
    # B36 as its control arm.
    # Since 2026-11-12 (user order, see NAR_TRIFECTA_FORMATION
    # above) the formation is segment-dependent: NAR builds
    # pool4-axis2 (P4A2, 12 points) and JRA keeps R24. Races
    # already frozen with the R24 trifecta on the NAR side are
    # narrowed by the one-time ticket-pool4-upgrade above.
    # Place （複勝） odds ranges from the same payload rows as the
    # win odds: carried into the ticket plan as display-only place
    # EV ranges. Runners without an observed range simply have no
    # place estimate; nothing is derived from their win odds.
    forecast = _nar_marks_by_morning_odds(forecast, win_odds, old)
    place_odds = {}
    for r in race.runners:
        if r.place_odds_low.present and r.place_odds_high.present:
            low = r.place_odds_low.value
            high = r.place_odds_high.value
            if (isinstance(low, (int, float)) and not isinstance(low, bool)
                    and isinstance(high, (int, float))
                    and not isinstance(high, bool)):
                place_odds[r.number] = (float(low), float(high))
    tickets = generate_tickets(
        forecast, win_odds,
        calibration_validated=False,
        trifecta_formation=(NAR_TRIFECTA_FORMATION
                            if segment == "nar" else "R24"),
        place_odds=place_odds)
    # Measured pace-scenario frequency for this race's course
    # profile (empirical, from realized labels dated before this
    # race). Shared by the master sidecar and the published pace
    # block so both always carry the same measured distribution.
    scenario_frequency = _scenario_frequency_for_race(old, race)
    # Evaluate the user's 18-factor master specification on the EXACT same
    # pre-off race and incumbent forecast. Shadow output is advisory only:
    # production v9b marks, R24 tickets, receipts, and frozen history remain
    # authoritative until paired forward accuracy / ROI is validated.
    master_analysis = {"version": "master-18-factor-shadow-v1",
                       "status": "unavailable"}
    try:
        master_forecast, master_audit = master_candidate(
            race, forecast, scenario_frequency)
        master_plans = ticket_styles(master_forecast, master_audit)
        master_analysis = {
            "version": master_audit["version"],
            "status": master_audit["status"],
            "probabilityStatus": master_audit["probabilityStatus"],
            "validated": False,
            "evidenceConfidence": master_audit.get("evidenceConfidence"),
            "marketStatus": master_audit.get("marketStatus"),
            "pace": master_audit["pace"],
            "runners": [
                {
                    "horseNumber": item["horseNumber"],
                    "score100": item["score100"],
                    "coveragePoints": item["coveragePoints"],
                    "evidenceRuns": item["evidenceRuns"],
                    "categories": {
                        k: v["earned"] for k, v in item["categories"].items()
                    },
                    "missingCategories": item["missingCategories"],
                    "mark": item.get("mark"),
                    "pWin": item.get("pWin"),
                    "pTop3": item.get("pTop3"),
                    "marketRank": item.get("marketRank"),
                    "popularRisk": item.get("popularRisk"),
                    "valueHypothesis": item.get("valueHypothesis", False),
                }
                for item in master_audit["runners"]
            ],
            "ticketStyles": master_plans,
        }
    except Exception as exc:
        # A shadow experiment is never allowed to block pre-off publication.
        master_analysis["status"] = "shadow-evaluation-error"
        master_analysis["errorType"] = type(exc).__name__
    captured = now.isoformat(timespec="seconds")
    master_analysis["capturedAt"] = captured
    # Seal by VALUE, not by Python's spelling of the values: the
    # detail crosses the sync worker's JSON.stringify on its way
    # into D1, which collapses integral floats to ints (68.0 -> 68),
    # and a spelling-bound seal never re-hashed on the stored copy —
    # the pristine restore then rejected every surgical re-issue of
    # the race (see master_sidecar_verified in unified_product).
    from arvexq.prediction.unified_product import master_sidecar_digest
    master_analysis["contentSha256"] = master_sidecar_digest(
        master_analysis)
    # Freeze the pre-off feature matrix beside the forecast (see
    # _build_mass_feature_archive): built from the same input detail
    # the forecast was computed from, attached to the same published
    # detail, so the sealed v9b product and its feature evidence can
    # later be graded on the SAME race. Research evidence only.
    mass_archive, mass_archive_status = _build_mass_feature_archive(old)
    # Official course geometry: attach the standing record for
    # this race's course (if one exists) so the verified
    # first-corner value can reach the pace block. Done here, at
    # the one consumer, rather than at storage time: the stored
    # details pass through projections that have dropped unknown
    # fields before, while this lane reads the record straight
    # from the repository file and the verifier re-checks it
    # against the race. No record -> the value stays null.
    _attach_course_geometry(old)
    # Honest labelling has ONE source of truth: api_shape's
    # PROBABILITIES_CALIBRATED. Passing used_v9b here made every v9b
    # race's mark/ticket text claim （校正済み） while the same payload's
    # probabilitiesCalibrated flag said false (measured on the
    # 2026-11-25 Nagoya 12R pack). Temperature scaling of the v9b lane
    # is not validated probability calibration, so the texts follow the
    # flag until a calibration validation actually passes.
    # Pace goal stage (2026-12-04, user report: 展開と印が合ってない):
    # the pace forecast computed above predates the vector stages
    # (the odds-free lane and the odds-marks rebuild replace the
    # forecast AFTER it), so a goal stage graded on that first pass
    # would carry no strength material while the marks beside it
    # follow the final issued vector. Recompute the pace here, at
    # its one consumer, with the final forecast's win probabilities:
    # the goal order is then the final issued vector re-weighted
    # by each scenario's formation projection (the anchored goal;
    # see forecast_pace in rewrite/analysis/pace.py).
    pace = forecast_pace(race, win_probabilities={
        r.number: r.p_win for r in forecast.runners},
        jockey_stats=_pace_jockey_stats())
    payload = race_payload(
        race, forecast, pace, tickets,
        provenance={"captured_at": captured, "snapshot_sha256": None},
        calibrated_probabilities=PROBABILITIES_CALIBRATED,
        scenario_frequency=scenario_frequency)
    built = payload["detail"]
    # Jockey early-position residuals for the app's pace mirror
    # (2026-12-06 pace rework): the paceStages above were
    # computed with the frozen stats table, and the app
    # recomputes the same stage orders from the horses' own
    # rows, so each horse carries its rider's (residual sum,
    # rides) for the mirror to apply the identical shift. A
    # rider missing from the table carries null, and the mirror
    # then applies no rider term -- the same rule the generator
    # follows. Written here, beside the first-corner injection
    # below, because api_shape has no slot for it.
    _jockey_stats = _pace_jockey_stats() or {}
    _runners_by_number = {r.number: r for r in race.runners}
    for _horse in built["horses"]:
        _runner = _runners_by_number.get(_horse.get("horseNumber"))
        _jockey_name = (
            _runner.jockey.value
            if _runner is not None and _runner.jockey.present
            else None)
        _entry = _jockey_stats.get(_jockey_name) if _jockey_name \
            else None
        _horse["paceJockeyResid"] = list(_entry) if _entry else None
    # api_shape's pace block has no injection point for the
    # first-corner value (race_payload takes no such argument and
    # _pace_block hardcodes null), so the verified value is
    # written into the built pace block here — the same kind of
    # post-build adjustment this function already applies to the
    # unified block below (modelFamily, roster). The verifier is
    # the pace evidence module's own check, the one
    # public_pace_factors applies: it re-validates the attached
    # record against this race (identity, allowlisted official
    # host, pre-off chronology), so an attached-but-invalid
    # record still publishes null.
    from arvexq.prediction.mineta_public_pace import (
        _verified_first_corner)
    _first_corner = _verified_first_corner(old)
    if _first_corner is not None:
        built["unifiedForecast"]["pace"][
            "firstCornerMetersOfficial"] = _first_corner
    unified = built["unifiedForecast"]
    # Production receipt semantics: roster is the detail's ACTIVE roster
    # (production verification rebuilds it from the stored horses), the
    # family comes from the production classifier, and the receipt hash
    # is the canonical product hash (not an input snapshot hash).
    unified["modelFamily"] = race_family(old)
    unified["roster"] = [
        {"horseNumber": int(h["horseNumber"]), "name": str(h.get("name") or "")}
        for h in old.get("horses") or []
        if isinstance(h, dict) and h.get("horseNumber")
        and not _is_inactive(h)]
    unified.pop("receiptKind", None)
    if used_v8:
        # Per-race honest labeling: this forecast's ability layer is
        # the adopted v8 candidate, not the v1 prior. Stamped before
        # the receipt hash so the label is part of the verified
        # product.
        unified["abilityModelVersion"] = (
            NAR_DECAY_V8_ABILITY_MODEL_VERSION if nar_evidence_decay
            else V8_ABILITY_MODEL_VERSION)
    elif used_debut:
        # Per-race honest labeling: no ability layer ran for this
        # race — the base vector is the market prior, adjusted by
        # whatever materials terms landed. Stamped before the
        # receipt hash so the label is part of the verified
        # product. The probabilityStatus is deliberately NOT
        # restamped: it stays the forecast layer's own
        # "uncalibrated-prior", never the v9b calibrated label.
        unified["abilityModelVersion"] = DEBUT_ABILITY_MODEL_VERSION
    unified["receiptSha256"] = _canonical_receipt(unified)

    win = {r.number: round(r.p_win, 6) for r in forecast.runners}
    top3 = {r.number: round(r.p_top3, 6) for r in forecast.runners}
    marks = built["predictionMarks"]
    grouped: dict[str, list] = {}
    for t in tickets.probability_tickets:
        if t.kind in COMBO_KINDS:
            grouped.setdefault(COMBO_KINDS[t.kind], []).append(list(t.selection))
    recommended = [
        {"kind": kind, "combos": combos, "points": len(combos),
         "reason": "同一モデルの結合確率上位。期待値は券種別実オッズ不足と確率校正未検証のため表示しない"}
        for kind, combos in grouped.items()]
    if win:
        # Plan basis (2026-12-15, user order): the recommended
        # plan follows the ORIGINAL marks' probability — the
        # fourPillar block's stored probability — whenever the
        # incoming detail already carries that block. The issued
        # probability above stays the market-basis vector it has
        # always been and still drives the marks and the stages;
        # only the plan's basis changes. A race built before its
        # original block lands keeps the issued-probability plan
        # until the one-time original-plan upgrade re-issues it
        # (see _original_plan_upgrade_info).
        plan_win = _original_plan_probabilities(old) or win
        recommended = _recommended_plan(str(old.get("id") or ""), plan_win)
    minutes = int((post - now).total_seconds() // 60)
    prediction = {
        "raceId": old["id"], "date": old["date"],
        "circuit": old.get("circuit"),
        "capturedAt": captured,
        "methodologyStatus":
            "rewrite-engine-probability-uncalibrated",
        "actualForecasterPublishedPicks": True,
        "calibrationMethod": "none-probabilities-uncalibrated",
        "modelVersion": MODEL_VERSION,
        "predictionStatus": "ready", "productionEligible": True,
        "stages": {
            "ability": {"status": V8_ABILITY_STATUS if used_v8
                        else DEBUT_ABILITY_STATUS if used_debut
                        else "rewrite-ability-prior-v1"},
            "pace": {"status": "past-corner-evidence-uncalibrated",
                     "text": built["forecastText"]},
            "probability": {"value": {"win": win, "top3": top3}},
            "marks": {"value": {"orderedWinCandidates":
                                [m["horseNumber"] for m in marks]}},
            "tickets": {"status": "probability-only-ev-suppressed"},
        },
        "predictionMarks": marks,
        "recommendedBets": recommended,
        "methodWeights": {}, "methodEvidence": {}, "calibrationRaces": 0,
        "forecastText": built["forecastText"],
        "humanOverrideAllowed": False,
    }
    pre_race_bet = {
        "raceId": old["id"], "fixedAt": captured, "fixedBeforePost": True,
        "fixedMinutesBeforePost": minutes,
        "decision": "推奨" if recommended else "見送り",
        "items": recommended, "modelVersion": MODEL_VERSION,
        "lockPolicy": "arvexq-rewrite-preoff-original-v1",
        "captureStatus": "captured",
    }
    new = dict(old)
    for key in ("fusionInputs", "fusionMethodPreoffReceipt",
                "predictionAudit", "frozenPredictionAudit"):
        new.pop(key, None)
    new["unifiedForecast"] = unified
    new["prediction"] = prediction
    new["predictionMarks"] = marks
    new["recommendedBets"] = recommended
    new["forecastText"] = built["forecastText"]
    new["predictionStatus"] = "ready"
    new["predictionModelVersion"] = MODEL_VERSION
    new["preRaceBet"] = pre_race_bet
    # Namespaced research-only sidecar. No prediction marks / tickets change.
    new["masterAnalysis"] = master_analysis
    if mass_archive is not None:
        # Frozen pre-off feature evidence, packed by the transport
        # into its lossless archive envelope. The raw snapshot is
        # not stored alongside: the archive restores it byte-exactly
        # (mass_feature_transport.restore_snapshot), which is the
        # form the MotherDuck export and the ranking challenger read.
        new["massFeatureArchive"] = mass_archive
        new["massFeatureHash"] = mass_archive["featureHash"]
        new["massFeatureSchemaVersion"] = mass_archive_status[
            "schemaVersion"]
        new["massFeatureSnapshotVersion"] = mass_archive_status[
            "snapshotVersion"]
    if isinstance(bias_overlay, dict):
        # Same-day bias display data (nk-materials-v12): the
        # overlay's race summary (tendency tags, the most
        # advantaged / disadvantaged runners) and the per-horse
        # adjustments ride as a sibling block on the detail —
        # the unified forecast and its receipt are untouched,
        # and no Web-app change is needed for the data to be
        # carried. When the bias was actually measurable, the
        # read also lands in aiTrackBias (the bias-provenance
        # input) and the detail's biasProvenance.estimated is
        # rebuilt from it, so the display surface shows real
        # values instead of the standing nulls; an
        # unmeasurable read leaves the provenance exactly as
        # it was (null = unmeasured, never an estimate).
        new["biasPace"] = {
            "version": BIAS_PACE_VERSION,
            "available": bool(bias_overlay.get("available")),
            "bias": bias_overlay.get("bias"),
            "summary": bias_overlay.get("summary"),
            "adjustments": {
                str(number): (cell or {}).get("adjustment")
                for number, cell in
                (bias_overlay.get("horses") or {}).items()},
        }
        if bias_overlay.get("available"):
            from arvexq.prediction.bias_provenance import provenance

            bias_block = bias_overlay.get("bias") or {}
            new["aiTrackBias"] = {
                "frontBack": bias_block.get("frontBack"),
                "insideOutside": bias_block.get("insideOutside"),
                "sampleRaces": bias_block.get("sampleRaces"),
                "strength": bias_block.get("strength"),
                "source": BIAS_PACE_VERSION,
            }
            new["biasProvenance"] = provenance(new)
    by_no = {m["horseNumber"]: m["mark"] for m in marks}
    horses = []
    for h in old.get("horses") or []:
        h = dict(h)
        h.pop("mark", None)
        h.pop("integratedEvaluation", None)
        if h.get("horseNumber") in by_no:
            h["predMark"] = by_no[h["horseNumber"]]
        else:
            h.pop("predMark", None)
        horses.append(h)
    new["horses"] = horses
    meta = dict(old.get("preparedMeta") or {})
    meta["rewritePublish"] = {
        "modelVersion": MODEL_VERSION, "publishedAt": captured,
        "receiptSha256": unified["receiptSha256"],
        "abilityLane": "v8-elo-speed2" if used_v8
        else DEBUT_LANE if used_debut else "v1-prior"}
    if used_debut:
        # Debut lane record (2026-11-28): what this publication's
        # base vector stood on — the payload's win odds at compute
        # time, covering every active runner (the lane publishes
        # only on a complete market, so the two counts are equal
        # by construction; both are recorded so a reader never has
        # to take that on faith). The market vector is the final
        # vector: since the clean-forecast path was deleted
        # (2026-11-30) no materials stage moves it, and every
        # runner's ability score stays null — the record must
        # never read as if an ability layer ran.
        meta["rewritePublish"]["debutMarket"] = {
            "base": "win-odds-market",
            "activeRunners": len(race.active_runners),
            "oddsCoveredRunners": sum(
                1 for r in race.active_runners
                if r.number in win_odds and win_odds[r.number] > 1.0),
        }
    if nar_evidence_decay:
        # F1 evidence decay (NAR only): the ability scores of this
        # publication were shrunk toward the scored-field mean by
        # evidence reliability n / (n + k) inside the v8 layer. The
        # sealed product's abilityModelVersion carries the matching
        # "-nar-decay2" suffix; this marker entry is the lane-side
        # record of the same fact.
        meta["rewritePublish"]["evidenceDecay"] = {
            "type": "evidence-runs-shrinkage",
            "k": NAR_EVIDENCE_DECAY_K,
            "scope": "nar-only"}
    if oddsfree_info.get("armed"):
        # Odds-free NAR lane (oddsfree-nar-v2): the stamp records
        # that this publication's probabilities ARE the
        # materials-only model's, with the gate coverage that
        # admitted it. Since the fallback was abolished
        # (2026-11-30, user order) the stamp only ever records an
        # applied publication: an armed race that does not pass
        # the gate is not published at all and never reaches this
        # stamp — its record is the publish run's SKIP line, which
        # carries the gate reason and the per-signal coverage.
        _of_stamp = {
            "version": oddsfree_info.get("version"),
            "applied": bool(oddsfree_info.get("applied")),
            "coverage": oddsfree_info.get("coverage")}
        if oddsfree_info.get("applied"):
            _of_stamp["temperature"] = oddsfree_info.get(
                "temperature")
            _of_stamp["trainRaces"] = oddsfree_info.get(
                "train_races")
            _of_stamp["trainDates"] = oddsfree_info.get(
                "train_dates")
            if oddsfree_info.get("train_source"):
                _of_stamp["trainSource"] = oddsfree_info["train_source"]
            if oddsfree_info.get("record_hash"):
                # The hash of the day record this application
                # scored (see _oddsfree_record_hash): a later
                # record replacement re-qualifies the race for
                # exactly one odds-free upgrade.
                _of_stamp["recordHash"] = oddsfree_info[
                    "record_hash"]
            if oddsfree_info.get("train_fingerprint"):
                # The fingerprint of the training accumulation
                # this application fitted on (see
                # _oddsfree_train_fingerprint): a later
                # accumulation replacement re-qualifies the race
                # for exactly one odds-free upgrade.
                _of_stamp["trainFingerprint"] = oddsfree_info[
                    "train_fingerprint"]
        meta["rewritePublish"]["oddsfreeNar"] = _of_stamp
    if oddsfree_jra_info.get("armed"):
        # Odds-free JRA lane (oddsfree-jra-v2): the JRA twin of
        # the oddsfreeNar stamp above — it records only an applied
        # publication, with the gate coverage that admitted it.
        # A gate-failing JRA flat race is not published at all
        # (no fallback since 2026-11-30) and never reaches this
        # stamp; its record is the publish run's SKIP line.
        _ofj_stamp = {
            "version": oddsfree_jra_info.get("version"),
            "applied": bool(oddsfree_jra_info.get("applied")),
            "coverage": oddsfree_jra_info.get("coverage")}
        if oddsfree_jra_info.get("applied"):
            _ofj_stamp["temperature"] = oddsfree_jra_info.get(
                "temperature")
            _ofj_stamp["trainRaces"] = oddsfree_jra_info.get(
                "train_races")
            _ofj_stamp["trainDates"] = oddsfree_jra_info.get(
                "train_dates")
            if oddsfree_jra_info.get("record_hash"):
                # The JRA twin of the oddsfreeNar recordHash
                # above.
                _ofj_stamp["recordHash"] = oddsfree_jra_info[
                    "record_hash"]
            if oddsfree_jra_info.get("train_fingerprint"):
                # The JRA twin of the oddsfreeNar
                # trainFingerprint above.
                _ofj_stamp["trainFingerprint"] = \
                    oddsfree_jra_info["train_fingerprint"]
        meta["rewritePublish"]["oddsfreeJra"] = _ofj_stamp
    if odds_marks_info.get("applied"):
        # Odds-marks stage (2026-12-05; pure market from
        # odds-marks-v2, 2026-12-06): this publication's
        # probabilities ARE the market-implied vector — the
        # win-odds order exactly, every runner standing on its
        # own market probability. The stamp records the
        # market the vector stood on — source and update time
        # exactly as the payload carried them — so a reader can
        # tell a market-based publication from a materials-only
        # one without re-deriving anything. It also preserves
        # the materials-only vector the stage replaced
        # (engineProbabilities), the nightly odds-marks
        # shadow's counterfactual input; recording only.
        # Since the 2026-12-06 chain-audit fix (F4) the stamp
        # also preserves the consumed win-odds vector itself
        # (marketOdds, with its sha256): the payload's odds rows
        # are refreshed in place by later cycles, so source +
        # update time alone could not prove afterwards which
        # odds the issued probabilities were derived from.
        meta["rewritePublish"]["oddsMarks"] = {
            "version": odds_marks_info.get("version"),
            "applied": True,
            "base": "win-odds-market",
            "mode": odds_marks_info.get("mode"),
            "oddsSource": odds_marks_info.get("oddsSource"),
            "oddsUpdatedAt": odds_marks_info.get("oddsUpdatedAt"),
            "runners": odds_marks_info.get("runners"),
            "marketOdds": odds_marks_info.get("marketOdds"),
            "marketOddsSha256": odds_marks_info.get(
                "marketOddsSha256"),
            "engineProbabilities": odds_marks_info.get(
                "engineProbabilities")}
    if segment == "nar":
        # Ticket pool4-axis2 (NAR only, 2026-11-12): this
        # publication's trifecta was built with the P4A2 formation
        # (leg pool = mark ranks 1-4, win leg = mark ranks 1-2)
        # instead of R24; JRA publications keep R24 and carry no
        # such entry, exactly as before. The one-time
        # ticket-pool4-upgrade stamps the same entry when it
        # narrows a frozen NAR publication.
        meta["rewritePublish"]["ticketFormation"] = {
            "formation": NAR_TRIFECTA_FORMATION, "scope": "nar-only"}
    if v8_fallback_status is not None:
        meta["rewritePublish"]["v8Fallback"] = (
            f"v8 forecast not ok: {v8_fallback_status}; v1 lane used")
    if mass_archive_status.get("status") == "error":
        # The feature archive is research evidence; publication
        # proceeds without it, but the failure stays on the lane
        # marker and in the run counts instead of vanishing silently.
        meta["rewritePublish"]["massFeatureArchiveError"] = (
            mass_archive_status["error"])
    if reissue is not None:
        # Roster-change re-issue of a frozen forecast: keep the chain
        # auditable inside the lane marker (first publication time,
        # previous receipt, exactly how the roster moved).
        previous = (old.get("preparedMeta") or {}).get("rewritePublish") or {}
        prev_revision = previous.get("revision")
        prev_count = (prev_revision.get("revisionCount")
                      if isinstance(prev_revision, dict) else None)
        meta["rewritePublish"]["firstPublishedAt"] = (
            reissue.get("publishedAt") or captured)
        meta["rewritePublish"]["revision"] = {
            "reason": "roster-change",
            "revisedAt": captured,
            "revisionCount": (prev_count if isinstance(prev_count, int)
                              else 0) + 1,
            "previousReceiptSha256": reissue["receipt"],
            "rosterAdded": reissue["added"],
            "rosterRemoved": reissue["removed"],
            "rosterRenamed": reissue["renamed"],
        }
    if oddsfree_upgrade is not None:
        # Odds-free re-issue of a frozen forecast: this race was
        # first published before the date's materials records
        # file landed (the day-ahead prefetch beat the records),
        # so it froze on the incumbent lane; the rebuild above
        # ran the materials-only lane and its probabilities now
        # stand on the saved netkeiba materials alone. Same audit
        # chain as the other re-issues: the first publication
        # time is preserved and the previous receipt is recorded.
        # The exactly-once property is structural: the rebuilt
        # product carries the oddsfreeNar / oddsfreeJra applied
        # stamp WITH the hash of the day record it scored, so
        # _oddsfree_upgrade_info can qualify this race again
        # only if that record is itself replaced — and then
        # exactly once for the new record. When the re-issue was
        # triggered by such a replacement, the revision records
        # both hashes (recordChanged).
        previous = (old.get("preparedMeta") or {}).get("rewritePublish") or {}
        prev_revision = previous.get("revision")
        prev_count = (prev_revision.get("revisionCount")
                      if isinstance(prev_revision, dict) else None)
        meta["rewritePublish"]["firstPublishedAt"] = (
            oddsfree_upgrade.get("firstPublishedAt")
            or oddsfree_upgrade.get("publishedAt") or captured)
        meta["rewritePublish"]["revision"] = {
            "kind": "oddsfree-upgrade",
            "reason": "oddsfree-upgrade",
            "revisedAt": captured,
            "revisionCount": (prev_count if isinstance(prev_count, int)
                              else 0) + 1,
            "previousReceiptSha256": oddsfree_upgrade["receipt"],
            "previousAbilityLane": (
                oddsfree_upgrade.get("previousAbilityLane") or V9B_LANE),
            "recordChanged": bool(
                oddsfree_upgrade.get("recordChanged")),
            "recordHash": oddsfree_upgrade.get("recordHash"),
            "previousRecordHash": oddsfree_upgrade.get(
                "previousRecordHash"),
            "trainChanged": bool(
                oddsfree_upgrade.get("trainChanged")),
            "trainFingerprint": oddsfree_upgrade.get(
                "trainFingerprint"),
            "previousTrainFingerprint": oddsfree_upgrade.get(
                "previousTrainFingerprint"),
            "abilityLane": (
                meta["rewritePublish"].get("abilityLane") or V9B_LANE),
            "note": ("one-time odds-free lane adoption "
                     "(user instruction 2026-11-29, effective "
                     "2026-11-30): this race was first published "
                     "before the date's materials records file "
                     "reached the repository, so it stood on the "
                     "incumbent lane; the forecast is recomputed "
                     "by the materials-only model "
                     "(oddsfree-nar-v2 / oddsfree-jra-v2 — no odds "
                     "in its features) while the race is still "
                     "pre-post"),
        }
    if odds_marks_upgrade is not None:
        # Odds-marks re-issue of a frozen forecast: this race was
        # first published before the complete real market reached
        # the payload, so it stood on the materials-only vector;
        # the rebuild above ran the odds-marks stage and its
        # probabilities now stand on the market recorded in the
        # oddsMarks stamp next to this block. Same audit chain as
        # the other re-issues: the first publication time is
        # preserved and the previous receipt is recorded. The
        # exactly-once property is structural: the rebuilt
        # product carries the applied oddsMarks stamp, so
        # _odds_marks_upgrade_info never qualifies it again.
        previous = (old.get("preparedMeta") or {}).get(
            "rewritePublish") or {}
        prev_revision = previous.get("revision")
        prev_count = (prev_revision.get("revisionCount")
                      if isinstance(prev_revision, dict) else None)
        meta["rewritePublish"]["firstPublishedAt"] = (
            odds_marks_upgrade.get("firstPublishedAt")
            or odds_marks_upgrade.get("publishedAt") or captured)
        meta["rewritePublish"]["revision"] = {
            "kind": "odds-marks-upgrade",
            "reason": "odds-marks-upgrade",
            "revisedAt": captured,
            "revisionCount": (prev_count if isinstance(prev_count, int)
                              else 0) + 1,
            "previousReceiptSha256": odds_marks_upgrade["receipt"],
            "previousAbilityLane": (
                odds_marks_upgrade.get("previousAbilityLane")
                or V9B_LANE),
            "oddsSource": odds_marks_upgrade.get("oddsSource"),
            "oddsUpdatedAt": odds_marks_upgrade.get("oddsUpdatedAt"),
            "abilityLane": (
                meta["rewritePublish"].get("abilityLane") or V9B_LANE),
            "note": ("one-time odds-marks adoption "
                     "(user instruction 2026-12-04, effective "
                     "2026-12-04): this race was first published "
                     "before the complete real market reached "
                     "the payload, so it stood on the "
                     "materials-only vector; the forecast is "
                     "recomputed and re-based on the win-odds "
                     "market (odds-marks-v1) while the race is "
                     "still pre-post"),
        }
    new["preparedMeta"] = meta
    return new, unified["receiptSha256"]


def _marker_lane(detail) -> str | None:
    """The ability lane a detail stands on, from its publish marker.

    Reads preparedMeta.rewritePublish.abilityLane off an UNPACKED
    detail (a stored publication or a fresh build; surgical upgrade
    builds keep the lane they apply on top of). Anything unreadable
    simply has no lane to report.
    """
    if not isinstance(detail, dict):
        return None
    marker = (detail.get("preparedMeta") or {}).get("rewritePublish")
    if not isinstance(marker, dict):
        return None
    lane = marker.get("abilityLane")
    return lane if isinstance(lane, str) and lane else None


def _standing_lane(detail) -> str | None:
    """The lane a detail's publication stands on, for the supply
    report: the materials-only lane when the detail carries its
    applied stamp, else the ability scaffolding lane.

    Since 2026-11-30 the issued probabilities are the odds-free
    lane's whenever it applied, and the ability lane is only the
    scaffolding the lane consumed (ability scores and pace
    fields). Grading the standing by the scaffolding lane alone
    would report every materials-lane publication that happened
    to stand on v1 scaffolding (a date whose v8 extras had not
    landed) as a v1 fallback — the degraded shape the supply
    report exists to catch — when the publication is in fact
    the full current method. A publication frozen on a retired
    lane (no odds-free stamp) still reports its own lane, so a
    day standing on the old method is still named as such.
    """
    if isinstance(detail, dict):
        marker = (detail.get("preparedMeta") or {}).get(
            "rewritePublish")
        if isinstance(marker, dict):
            nar = marker.get("oddsfreeNar")
            if isinstance(nar, dict) and nar.get("applied"):
                return "oddsfree-nar"
            jra = marker.get("oddsfreeJra")
            if isinstance(jra, dict) and jra.get("applied"):
                return "oddsfree-jra"
    return _marker_lane(detail)


def _supply_report(date: str, standing: dict, extras: dict,
                   now: datetime, target_races: int = 0) -> dict:
    """Grade one publish run's material supply, visibly.

    ``standing`` maps race id -> ability lane for every race this
    run leaves with a live forecast (newly published on that lane,
    or already frozen on it); ``extras`` is the date's
    ``_load_v8_extras`` mapping; ``target_races`` is how many races
    the run was asked to serve for the date (listing entries minus
    the standing Banei exclusion). Returns the run's supply grade:
    scope "none" (no served race on the v1 fallback), "partial"
    (some), "all" (every served race — the 2026-11-12 shape:
    the extras never landed, the 06:00 deadline passed, and the
    whole day fell back in silence) or "none-served" (target races
    exist but the run leaves NOTHING standing — the 2026-11-14/15
    shape: the material sat unstaged all morning, every race
    deferred or skipped, and the old grading called that "none"
    and stayed silent). The "all" and "none-served" grades carry
    an alert payload for the caller to shout about; grading never
    blocks publication.
    """
    fallback_ids = sorted(
        race_id for race_id, lane in standing.items()
        if lane == "v1-prior")
    extras_present = bool(extras)
    report = {"scope": "none", "fallbackIds": fallback_ids,
              "extrasPresent": extras_present,
              "targetRaces": target_races, "alert": None}
    if target_races > 0 and not standing:
        if extras_present:
            cause = (f"although the v8 extras file for {date} is "
                     f"present ({len(extras)} race entries), no "
                     f"race could be served")
            shout_cause = "NO RACE SERVED ALTHOUGH EXTRAS ARE PRESENT"
        else:
            cause = (f"the v8 extras file for {date} is missing or "
                     f"unreadable, and no race was served at all")
            shout_cause = f"V8 EXTRAS FILE MISSING FOR {date}"
        payload = {
            "kind": "arvexq-supply-alert",
            "version": 1,
            "date": date,
            "generatedAt": now.isoformat(timespec="seconds"),
            "scope": "none-served",
            "extrasFilePresent": extras_present,
            "extrasRaces": len(extras),
            "servedRaces": 0,
            "targetRaces": target_races,
            "v1FallbackRaces": 0,
            "fallbackRaceIds": [],
            "message": (f"none of the {target_races} target races "
                        f"for {date} was served by this run: "
                        f"{cause}. No forecast stands for the date "
                        f"from this run."),
        }
        report["scope"] = "none-served"
        report["alert"] = {
            "payload": payload,
            "shout": (f"NO SERVED RACES FOR {date} — "
                      f"{shout_cause}; this run published or left "
                      f"standing none of its {target_races} target "
                      f"races"),
        }
        return report
    if not fallback_ids:
        scope = "none"
    elif len(fallback_ids) == len(standing):
        scope = "all"
    else:
        scope = "partial"
    report["scope"] = scope
    if scope != "all":
        return report
    if extras_present:
        cause = (f"although the v8 extras file for {date} is present "
                 f"({len(extras)} race entries), the v8 lane was not "
                 f"usable for any served race")
        shout_cause = "V8 LANE UNUSABLE FOR EVERY SERVED RACE"
    else:
        cause = (f"the v8 extras file for {date} is missing or "
                 f"unreadable, so no served race could take the v8 "
                 f"lane")
        shout_cause = f"V8 EXTRAS FILE MISSING FOR {date}"
    payload = {
        "kind": "arvexq-supply-alert",
        "version": 1,
        "date": date,
        "generatedAt": now.isoformat(timespec="seconds"),
        "scope": "all",
        "extrasFilePresent": extras_present,
        "extrasRaces": len(extras),
        "servedRaces": len(standing),
        "v1FallbackRaces": len(fallback_ids),
        "fallbackRaceIds": fallback_ids,
        "message": (f"all {len(standing)} served races for {date} "
                    f"stand on the v1 fallback: {cause}. Forecasts "
                    f"are published but degraded."),
    }
    report["alert"] = {
        "payload": payload,
        "shout": (f"ALL {len(standing)} SERVED RACES ON THE V1 "
                  f"FALLBACK — {shout_cause}; forecasts are live "
                  f"but degraded"),
    }
    return report


def publish_date(date: str, dry_run: bool, local_input: dict) -> dict:
    from arvexq.ingest.banei import is_banei
    from arvexq.ingest.full_snapshot_codec import unpack_detail
    from arvexq.prediction.unified_product import verified as verified_unified

    protect_detail = _load_protect()
    summaries = list(local_input["summaries"])

    def _summary_post_key(summary: dict):
        # Process in post-time order (2026-11-15): the workflow's
        # 30-minute timeout can cut a long run short, and the old
        # listing order spent that budget on whatever came first —
        # on 2026-11-14/15 the late races were served while the
        # early ones starved. Earliest post first; a summary with
        # no readable start time keeps its listing place at the end
        # (the sort is stable).
        raw = (summary.get("start_time")
               or summary.get("scheduledStartTime")
               or summary.get("startTime") or "")
        text = str(raw)[:5]
        return (0, text) if text else (1, "")

    summaries = sorted(summaries, key=_summary_post_key)
    counts = {"races": len(summaries), "published": 0, "skipped": 0,
              "frozen": 0, "deferred": 0, "reissued": 0, "failed": 0,
              "receiptMismatch": 0,
              "massArchived": 0, "massArchiveFailed": 0}
    # race id -> ability lane this run leaves the race standing on
    # (published on it now, or already frozen on it); graded at the
    # end of the run by _supply_report so a material shortage is
    # visible in the run's own summary instead of passing silently.
    standing: dict[str, str] = {}
    # Races this run was asked to serve (listing entries minus the
    # Banei exclusion); _supply_report needs it to tell a quiet day
    # apart from a total outage where nothing was served at all.
    targets = 0
    # Collect details for the static-pack builder.
    emitted_details: list[dict] = []
    emitted_summaries: list[dict] = []
    # Same-day-bias source pool (nk-materials-v12): snapshots of
    # the date's races as this run fetches them, in post order.
    # A race's snapshot joins the pool when its detail is fetched
    # — before its own build — so every later build reads the
    # bias from exactly the races whose final results were on
    # record at that point of the run, and the bias module's
    # own ordering filter keeps any later race out regardless.
    day_snapshots: list[dict] = []
    for summary in summaries:
        race_id = summary.get("race_id") or summary.get("id")
        if not race_id or is_banei(summary.get("track"), race_id):
            # Banei is excluded on every route via the shared test;
            # the race-id check fires even when the track is missing
            # (the old track-only check let those races through).
            counts["skipped"] += 1
            continue
        targets += 1
        try:
            old_raw = load_local_input_detail(
                local_input, str(race_id), protect_detail)
            snapshot = _day_race_snapshot(summary, old_raw)
            if snapshot is not None:
                day_snapshots.append(snapshot)
            now = datetime.now(JST)
            new, receipt = build_publish_detail(
                old_raw, summary, now, day_races=day_snapshots)
            if new is None:
                if isinstance(receipt, str) and receipt.startswith("frozen:"):
                    counts["frozen"] += 1
                    try:
                        lane = _standing_lane(unpack_detail(old_raw))
                    except Exception:
                        lane = None
                    if lane:
                        standing[race_id] = lane
                    print(f"FREEZE {race_id}: {receipt}")
                elif (isinstance(receipt, str)
                        and receipt.startswith("deferred:")):
                    counts["deferred"] += 1
                    print(f"DEFER {race_id}: {receipt}")
                else:
                    counts["skipped"] += 1
                    print(f"SKIP {race_id}: {receipt}")
                continue
            revision = ((new.get("preparedMeta") or {})
                        .get("rewritePublish") or {}).get("revision")
            if revision is not None:
                counts["reissued"] += 1
            if isinstance(new.get("massFeatureArchive"), dict):
                counts["massArchived"] += 1
            else:
                # Frozen/skipped races returned above never reach
                # here; a built publication without its feature
                # archive is a research-evidence gap for this race
                # and is named, never silently absorbed.
                counts["massArchiveFailed"] += 1
                mass_err = ((new.get("preparedMeta") or {})
                            .get("rewritePublish") or {}
                            ).get("massFeatureArchiveError")
                print(f"MASS-ARCHIVE-SKIP {race_id}: "
                      f"{mass_err or 'archive not attached'}")
            check = verified_unified(dict(unpack_detail(old_raw),
                                          unifiedForecast=new["unifiedForecast"]))
            if check is None:
                counts["failed"] += 1
                print(f"FAIL {race_id}: product does not self-verify")
                continue
            if dry_run:
                # Fix program B: even a dry run seals the built detail
                # locally and verifies the receipt against the sealed
                # snapshot file (never an API read-back), so the local
                # verification path is exercised end to end.
                try:
                    seal_local_snapshot(new, date)
                    _ok, _reason, _sealed = verify_local_snapshot(
                        date, race_id, receipt, new)
                except Exception as exc:
                    _ok, _reason = False, f"seal-failed: {exc}"
                if not _ok:
                    counts["failed"] += 1
                    counts["receiptMismatch"] += 1
                    print(f"FAIL {race_id}: local snapshot verify "
                          f"failed ({_reason})")
                    continue
                counts["published"] += 1
                lane = _standing_lane(new)
                if lane:
                    standing[race_id] = lane
                print(f"DRY  {race_id}: receipt {receipt[:12]}… verified"
                      + (f" ({revision.get('reason')} reissue)"
                         if revision else ""))
                continue
            _sidecar_ok, _sidecar_reason = (True, "not-surgical")
            if (revision is not None
                    and (revision.get("kind") or revision.get("reason"))
                    in SURGICAL_SIDECAR_RESTORE_KINDS):
                _sidecar_ok, _sidecar_reason = \
                    _restore_pristine_sidecar(new)
            if not _sidecar_ok:
                # The surgical re-issue inherits its sidecar from
                # the projected read, whose signed bytes the
                # projection does not preserve; without the
                # pristine stored sidecar protect_detail would
                # reject the write. Fail closed (the frozen
                # forecast stays; a later cycle retries).
                counts["failed"] += 1
                print(f"FAIL {race_id}: pristine masterAnalysis "
                      f"restore failed ({_sidecar_reason}); "
                      f"keeping the frozen forecast")
                continue
            final = protect_detail(old_raw, new)
            # The self-verify above ran on the pre-protection product,
            # but protect_detail may restore or merge stored blocks.
            # Verify the exact protected product that will be emitted,
            # and fail closed instead of writing an unverifiable receipt.
            final_detail = (unpack_detail(final)
                            if isinstance(final, dict)
                            and "arvexqFullPayload" in final else final)
            protected_check = verified_unified(dict(
                unpack_detail(old_raw),
                unifiedForecast=final_detail.get("unifiedForecast")))
            if protected_check is None:
                counts["failed"] += 1
                counts["receiptMismatch"] += 1
                print(f"FAIL {race_id}: protected product does not "
                      "self-verify (receipt-content-mismatch)")
                continue
            # Seal the exact protected detail locally before emitting
            # the payload, and verify the publication against that file.
            # The seal re-reads and re-hashes its own file, and
            # verify_local_snapshot re-checks the envelope sha256
            # against the restored bytes, the receipt string (64-hex),
            # the sealed content (verified_unified) and the marks
            # blocks — the full strength of the former read-back gate
            # (see the local-snapshot section above).  The receipt
            # covers only the unified product; the marks check exists
            # because the blend-upgrade reissues of 2026-11-07/08
            # stored details whose predictionMarks named the first
            # publication's horses beside the reissue's
            # unifiedForecast — two different ◎ for one race, invisible
            # to the receipt check alone.
            try:
                seal_local_snapshot(final_detail, date)
            except Exception as exc:
                counts["failed"] += 1
                counts["receiptMismatch"] += 1
                print(f"FAIL {race_id}: local snapshot seal failed "
                      f"({type(exc).__name__}: {exc})")
                continue
            # The calling workflow merges this emitted detail into
            # the static packs after this local verification succeeds.
            _ok, _reason, _sealed = verify_local_snapshot(
                date, race_id, receipt, new)
            if not _ok:
                counts["failed"] += 1
                counts["receiptMismatch"] += 1
                print(f"FAIL {race_id}: local snapshot verify failed "
                      f"({_reason})")
                continue
            counts["published"] += 1
            emitted_details.append(final_detail)
            emitted_summaries.append(summary)
            lane = _standing_lane(new)
            if lane:
                standing[race_id] = lane
            print(f"OK   {race_id}: receipt {receipt[:12]}… verified"
                  + (f" ({revision.get('reason')} reissue)"
                     if revision else ""))
        except Exception as exc:  # per-race isolation; report and continue
            counts["failed"] += 1
            print(f"FAIL {race_id}: {type(exc).__name__}: {exc}")
    # Supply visibility (2026-11-12): grade what this run actually
    # served. The counts always carry the grade; a partial fallback
    # names its races on a warning line; a total fallback shouts;
    # and since 2026-11-15 a run that serves NOTHING although
    # target races exist shouts too (scope "none-served").
    # Nothing here blocks or alters publication — the forecasts are
    # already out (or frozen) exactly as before; this only makes a
    # material shortage impossible to miss in the run's own record.
    if emitted_details and not dry_run:
        try:
            emit_path = Path(f"rewrite-publish-payload-{date}.json")
            emit_path.write_text(json.dumps({
                "summaries": emitted_summaries,
                "details": emitted_details,
                "meta": {"source": "arvexq-rewrite-publish-emit-v1",
                         "sync_date": date,
                         "race_count": len(emitted_details)},
            }, ensure_ascii=False), encoding="utf-8")
            print(f"STATIC_PAYLOAD_EMITTED {emit_path} "
                  f"races={len(emitted_details)}")
        except Exception as exc:  # emission must never fail publication
            print(f"STATIC_PAYLOAD_EMIT_FAILED {date}: "
                  f"{type(exc).__name__}: {exc}")
    report = _supply_report(date, standing, _load_v8_extras(date),
                            datetime.now(JST), target_races=targets)
    counts["v1Fallback"] = len(report["fallbackIds"])
    counts["extrasPresent"] = report["extrasPresent"]
    counts["supplyAlert"] = report["scope"]
    if report["scope"] == "partial":
        print(f"SUPPLY WARNING {date}: "
              f"{len(report['fallbackIds'])} of {len(standing)} "
              f"served races stand on the v1 fallback (v8 extras "
              f"file {'present' if report['extrasPresent'] else 'MISSING'}"
              f"): {', '.join(report['fallbackIds'])}")
    elif report["alert"] is not None:
        alert = report["alert"]
        payload_text = json.dumps(alert["payload"],
                                  ensure_ascii=False, indent=2)
        print(f"SUPPLY ALERT {date}: {alert['shout']}")
        # The audit artifact uploads publish-run.log, so the alert
        # record is printed into the run log in full; the dedicated
        # file is also written beside the run for direct pickup.
        print(f"SUPPLY ALERT DETAIL supply-alert-{date}.json:")
        print(payload_text)
        try:
            Path(f"supply-alert-{date}.json").write_text(
                payload_text + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"SUPPLY ALERT {date}: could not write "
                  f"supply-alert-{date}.json ({exc}); the alert "
                  f"above stands")
    return counts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", action="append", default=[])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--local-input", action="store_true", required=True,
        help="Read the local day file and committed packs; emit a "
             "payload for the static-pack builder")
    parser.add_argument(
        "--local-day-file", default="persisted-facts.json",
        help="day file carrying the collection lane's listing "
             "and fresh facts for --local-input")
    parser.add_argument(
        "--local-packs-dir", default="arvexq/ui/static/api-static",
        help="committed static pack tree read as the prior "
             "published state for --local-input")
    args = parser.parse_args()
    dates = args.date
    if not dates:
        today = datetime.now(JST).date()
        dates = [today.isoformat(), (today + timedelta(days=1)).isoformat()]
    try:
        local_day = _load_local_day(Path(args.local_day_file))
    except (OSError, ValueError) as exc:
        print(f"local input day file unreadable: {exc}",
              file=sys.stderr)
        return 2
    total_failed = 0
    for date in dates:
        local_input = _local_input_for_date(
            local_day, date, Path(args.local_packs_dir))
        if local_input is None:
            print(f"local input day file is for "
                  f"{local_day.get('date')}, not {date}; "
                  f"refusing to publish from the wrong facts",
                  file=sys.stderr)
            return 2
        counts = publish_date(date, args.dry_run, local_input)
        total_failed += counts["failed"]
        print(f"{date}: {counts}")
    return 1 if total_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

# Cycle trigger 2026-11-09 15:20 JST: give the env-repair
# marks-resync branch another evaluation while Nagoya 7R is
# still outside its 15-minute lead guard (post 16:05).
