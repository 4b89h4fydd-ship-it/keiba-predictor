"""Date-bound proof that a runner is a genuine debutant (主因B).

The career audit can only call a career complete when a provider
states the runner's lifetime start count. For a true debutant no
provider states 0: the career listing is empty and the totals source
stays silent, so the audit lands on 'reported-starts-unknown' and
readiness blocks the whole race (2026-12-01 大井6R チュウオーレオ —
the audit had run, found no starts and failed nowhere, yet could not
prove the zero).

netkeiba's own race analysis (AplFreqSum) asserts the same fact from
the other side: it carries no evaluation row for a horse with no
starts — the frontend renders 初出走 for exactly those horses — and
the collection lane records that absence per race (``analysis_absent``
in the date's horse-analysis.json) with two confirmed shapes: no row
at all, or a row whose race_count is 0 with no scores.

A horse is a *proven debutant* for one race date when BOTH legs hold
on that date:

* the detail itself shows zero eligible pre-race runs, and
* the date's saved AplFreqSum data lists the horse as absent.

The stamp is a plain evidence dict on the horse (``debutProof``).
The readiness layer re-validates it against the career analysis on
every pass, so a stamp whose detail later gains past runs
(carry-over, archive recovery) stops counting. Nothing here invents
a start count: the proof is only ever the conjunction of the two
observed facts, bound to one race date. 帯広 (banei) is excluded:
its forward packs cannot fetch past runs at all, so a zero there is
not an observation (2026-12-03 debut-materials investigation).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from arvexq.career_missing import KEYS as _RUN_KEYS
from arvexq.ingest.banei import is_banei
from arvexq.ingest.full_career import date_key, merge_career

DEBUT_PROOF_VERSION = "arvexq-debut-proof-v1"

_ROW_ABSENT_MARK = "評価行なし"
_ZERO_STARTS_MARK = "出走歴なし"


def basis_for_reason(reason: Any) -> str | None:
    """Map a collector ``analysis_absent`` reason to a proof basis.

    Only the two confirmed AplFreqSum absence shapes qualify; any
    other (or future) reason string proves nothing here."""
    text = str(reason or "")
    if _ROW_ABSENT_MARK in text:
        return "apl-freq-sum-row-absent"
    if _ZERO_STARTS_MARK in text:
        return "apl-freq-sum-zero-starts"
    return None


def make_proof(reason: Any, race_date: Any) -> dict[str, Any] | None:
    basis = basis_for_reason(reason)
    end = date_key(race_date)
    if basis is None or not end:
        return None
    return {"version": DEBUT_PROOF_VERSION, "asOfRaceDate": end,
            "basis": basis, "source": "netkeiba-race-api-apl-freq-sum"}


def _eligible_runs(horse: dict[str, Any], cutoff: str) -> list:
    candidates = []
    for key in _RUN_KEYS:
        values = horse.get(key)
        if isinstance(values, list):
            candidates.extend(v for v in values if isinstance(v, dict))
    return merge_career([], candidates, cutoff)


def stamp_debut_proofs(detail: dict[str, Any] | None,
                       absent: dict[str, Any] | None) -> list[int]:
    """Stamp ``debutProof`` on the detail's proven debutants.

    ``absent`` is the race's ``analysis_absent`` map (horse number as
    string -> collector reason). A horse is stamped only when the
    AplFreqSum leg (its number is in the map with a confirmed reason)
    and the pack leg (zero eligible pre-race runs in the detail
    itself) both hold. Returns the stamped horse numbers; stamping
    is idempotent for the same race date and never overwrites a
    proof already bound to that date."""
    if not isinstance(detail, dict) or not isinstance(absent, dict):
        return []
    if is_banei(detail.get("track"), detail.get("id")):
        return []
    cutoff = date_key(detail.get("date") or detail.get("raceDate"))
    if not cutoff:
        return []
    stamped = []
    for horse in detail.get("horses") or []:
        if not isinstance(horse, dict):
            continue
        number = horse.get("horseNumber")
        if not isinstance(number, int) or isinstance(number, bool):
            continue
        reason = absent.get(str(number))
        if reason is None:
            continue
        proof = make_proof(reason, cutoff)
        if proof is None:
            continue
        existing = horse.get("debutProof")
        if isinstance(existing, dict) \
                and existing.get("version") == DEBUT_PROOF_VERSION \
                and existing.get("asOfRaceDate") == cutoff:
            continue
        if _eligible_runs(horse, cutoff):
            continue
        horse["debutProof"] = proof
        stamped.append(number)
    return stamped


def proof_holds(horse: dict[str, Any], analysis: dict[str, Any],
                race: dict[str, Any]) -> bool:
    """Re-validate a stamp against the career analysis (readiness).

    The stamp alone is never enough: the analysis must independently
    show the exact 主因B hole — the career search ran, failed
    nowhere, observed zero eligible runs, and no provider could
    state a total ('reported-starts-unknown'). Any other state
    (runs present, fetch failure, conflicting sources, a sidecar
    recovery error surfacing as another reason) keeps the horse
    unverified, stamp or not."""
    if is_banei(race.get("track"), race.get("id")):
        return False
    proof = horse.get("debutProof")
    if not isinstance(proof, dict):
        return False
    if proof.get("version") != DEBUT_PROOF_VERSION:
        return False
    cutoff = date_key(race.get("date") or race.get("raceDate"))
    if not cutoff or proof.get("asOfRaceDate") != cutoff:
        return False
    if analysis.get("career_state") != "no-history":
        return False
    evidence = analysis.get("acquisition_evidence") or {}
    if evidence.get("reason") != "reported-starts-unknown":
        return False
    if int(evidence.get("currentEligibleRuns") or 0) != 0:
        return False
    audit = horse.get("_careerHistoryAudit")
    if not isinstance(audit, dict) or audit.get("failedProviders"):
        return False
    return bool(audit.get("fetchAttempted")
                or audit.get("evidenceAttempted")
                or audit.get("providersAttempted"))


def load_absent_map(nk_forward_root: Any, date: Any,
                    race_id: Any) -> dict[str, Any] | None:
    """The race's ``analysis_absent`` map from the saved collection.

    Reads the date's course-analysis-targets (arvexq race id ->
    netkeiba race id) and the circuit's horse-analysis.json under
    ``nk_forward_root/<date>/``. None when any leg of that chain is
    missing — absence of the file proves nothing and stamps
    nothing."""
    end = date_key(date)
    rid = str(race_id or "")
    if not end or not rid:
        return None
    circuit = rid.split("-", 1)[0]
    if circuit not in ("nar", "jra"):
        return None
    base = Path(nk_forward_root) / end
    try:
        targets = json.loads(
            (base / "course-analysis-targets.json").read_text(
                encoding="utf-8"))
        net_id = None
        for target in targets.get("targets") or []:
            if isinstance(target, dict) \
                    and target.get("arvexq_race_id") == rid:
                net_id = target.get("netkeiba_race_id")
                break
        if not net_id:
            return None
        payload = json.loads(
            (base / circuit / "horse-analysis.json").read_text(
                encoding="utf-8"))
    except (OSError, ValueError):
        return None
    races = payload.get("races") if isinstance(payload, dict) else None
    entry = (races or {}).get(str(net_id))
    if not isinstance(entry, dict):
        return None
    absent = entry.get("analysis_absent")
    return absent if isinstance(absent, dict) else None
