"""Field-composition correction for the pace-scenario frequencies.

``pace_scenario_freq`` measures how often each pace scenario
(slow / normal / fast, labels per ``pace-label-v2``) was realized for
a race's course profile — but it never looks at the horses actually
entered today. This module adds that missing term: a multinomial
correction fitted on realized labels,

    p_k ∝ prior_k * exp(strength * x · beta_k)     (normal = reference)

where ``prior`` is the measured frequency itself and ``x`` is a small
set of front-strength features of today's field, each computed
walk-forward from an entrant's own past runs (the same first-corner
ratio the pace forecast's style profiles use):

- ``n_front`` / ``front_share``: how many entrants profile as front
  types (mean first-corner ratio <= 0.35, the pace module's
  FRONT_RATIO), as a count and as a share of the profiled field;
- ``field_size``: active runners;
- ``max_f`` / ``f2`` / ``gap12`` / ``top3_sum`` / ``sd_f``: the
  distribution of per-horse front strength ``f = 1 - mean first
  corner ratio`` over each horse's last 8 observed runs (at least 2
  required, else the horse is unprofiled) — strongest, second,
  their gap, the top-3 total, and the spread.

Model v2 (2026-12-05) is segmented, because v1 — one dirt-only fit
on a NAR-heavy corpus — measurably hurt JRA: the standing history
held only 92 JRA rows, so JRA frequencies fell back to the
NAR-dominated surface pool, the coefficients were NAR's, and turf
had no par table at all (no labels, no frequencies, no correction).
v2 therefore carries one parameter block per segment:

- ``nar-dirt``: the v1 parameters, unchanged, on mixed-surface
  profiles — NAR behaviour is identical to v1 by construction;
- ``jra-dirt`` / ``jra-turf``: fitted on JRA races only, on
  *surface-split* profiles (a horse's front strength for a turf
  race comes from its turf runs only — the two surfaces' early
  pace means different things and is never blended);
- every other profile (NAR turf, jumps, unknown surface) has no
  segment: the measured frequency stands alone, exactly as a race
  without enough history does.

Each JRA segment shipped only after beating the raw frequency on
a validation period under the house gate (log-loss improvement
with a Brier guard) and improving the untouched test period; the
frozen parameters and the study record live in
``rewrite/data/pace_scenario_model.json``. Refitting means a new
model version and a fresh out-of-sample study, never an in-place
tweak.

Guard rails, in the house style: the correction applies only when
the frequency's label version matches the model's, only for a
segment the model was fitted on, only when at least 3 entrants
are profiled and they cover at least 60% of the field, and any
failure anywhere leaves the measured frequency exactly as it was.
The frequency's sample / scope / labelVersion provenance is
carried through untouched, and the adjusted dict is stamped with
``modelVersion`` so the published pace text can say honestly that
the field composition was factored in.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Optional

from ..data.normalize import RaceRecord

MODEL_VERSION = "pace-scenario-model-v2"
SCENARIOS = ("slow", "normal", "fast")
JRA_CIRCUIT = "中央"
TURF = "芝"
DIRT = "ダート"


def load_model_params(path) -> Optional[dict]:
    """Load the frozen model parameters, or None when unusable.

    A missing or malformed parameter file means the model does not
    exist: callers fall back to the raw measured frequency, exactly
    as races without enough history fall back to unmeasured.
    """
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    if doc.get("version") != MODEL_VERSION:
        return None
    segments = doc.get("segments")
    if not isinstance(segments, dict) or not segments:
        return None
    for block in segments.values():
        if not isinstance(block, dict):
            return None
        if not isinstance(block.get("features"), list) \
                or not block["features"]:
            return None
        if not isinstance(block.get("coefficients"), dict):
            return None
        if not isinstance(block.get("standardization"), dict):
            return None
        if not isinstance(block.get("strength"), (int, float)):
            return None
    return doc


def segment_key(race: RaceRecord) -> Optional[str]:
    """The fitted segment for this race, or None.

    Segments are keyed by circuit x surface. NAR turf deliberately
    has no segment: the correction was never fitted there, so the
    measured frequency stands alone.
    """
    surface = race.surface.value if race.surface is not None else None
    circuit = race.circuit.value if race.circuit is not None else None
    if surface == TURF:
        return "jra-turf" if circuit == JRA_CIRCUIT else None
    if surface == DIRT:
        return "jra-dirt" if circuit == JRA_CIRCUIT else "nar-dirt"
    return None


def segment_params(race: RaceRecord,
                   params: dict) -> Optional[dict]:
    """The frozen parameter block for this race's segment, or None."""
    key = segment_key(race)
    if key is None:
        return None
    block = (params.get("segments") or {}).get(key)
    return block if isinstance(block, dict) else None


def _front_strength(runner, max_runs: int, min_runs: int,
                    surface: Optional[str]) -> Optional[tuple]:
    """(front strength f, mean first-corner ratio) for one runner.

    Mirrors the study definition: the horse's most recent
    ``max_runs`` past runs with an observed first corner and a field
    of at least 2; fewer than ``min_runs`` such runs leaves the
    horse unprofiled (None), never guessed. When ``surface`` is
    given (surface-split segments), only runs on that surface
    count — a run whose surface is unknown cannot be verified as
    same-surface and does not count either.
    """
    ratios = []
    for run in runner.past_runs:  # normalize sorts newest first
        field = run.field_size.value
        corners = run.corner_positions
        if not isinstance(field, (int, float)) or field < 2:
            continue
        if not corners:
            continue
        if surface is not None and run.surface.value != surface:
            continue
        ratios.append(corners[0] / field)
        if len(ratios) >= max_runs:
            break
    if len(ratios) < min_runs:
        return None
    mean_ratio = sum(ratios) / len(ratios)
    return (1.0 - mean_ratio, mean_ratio)


def field_features(race: RaceRecord, params: dict) -> Optional[dict]:
    """Front-strength features of today's field, or None.

    None when the race's segment has no fitted block, or when too
    few entrants can be profiled from their own past runs — the
    correction then does not apply and the measured frequency
    stands alone.
    """
    block = segment_params(race, params)
    if block is None:
        return None
    elig = block.get("eligibility") or {}
    max_runs = int(elig.get("maxRunsPerHorse", 8))
    min_runs = int(elig.get("minRunsPerHorse", 2))
    front_ratio = float(elig.get("frontRatio", 0.35))
    min_known = int(elig.get("minKnownRunners", 3))
    min_share = float(elig.get("minKnownShare", 0.6))
    split = block.get("profileMode") == "surface-split"
    surface = race.surface.value if split else None

    active = list(race.active_runners)
    field_size = len(active)
    if field_size == 0:
        return None
    strengths = []
    n_front = 0
    for runner in active:
        profile = _front_strength(runner, max_runs, min_runs, surface)
        if profile is None:
            continue
        f_value, mean_ratio = profile
        strengths.append(f_value)
        if mean_ratio <= front_ratio:
            n_front += 1
    known = len(strengths)
    if known < min_known or known / field_size < min_share:
        return None
    strengths.sort(reverse=True)
    mean_f = sum(strengths) / known
    variance = sum((v - mean_f) ** 2 for v in strengths) / known
    return {
        "n_front": n_front,
        "front_share": n_front / known,
        "field_size": field_size,
        "max_f": strengths[0],
        "f2": strengths[1] if known > 1 else 0.0,
        "gap12": (strengths[0] - strengths[1]) if known > 1 else strengths[0],
        "top3_sum": sum(strengths[:3]),
        "sd_f": math.sqrt(variance),
    }


def adjust_probabilities(prior: dict, features: dict,
                         block: dict) -> dict:
    """Apply one segment's fitted correction to a measured frequency.

    ``prior`` carries the raw slow/normal/fast fractions; the result
    is a fresh {slow, normal, fast} dict of corrected probabilities
    (rounded to 4 decimals like the frequencies themselves).
    """
    floor = float(block.get("priorFloor", 0.01))
    strength = float(block["strength"])
    standardization = block["standardization"]
    coefficients = block["coefficients"]
    base = {}
    for name in SCENARIOS:
        base[name] = max(float(prior[name]), floor)
    total = sum(base.values())
    logits = {name: math.log(base[name] / total) for name in SCENARIOS}
    for feature in block["features"]:
        scale = standardization[feature]
        z = (float(features[feature]) - float(scale["mu"])) / float(scale["sd"])
        coef = coefficients[feature]
        logits["slow"] += strength * z * float(coef["slow"])
        logits["fast"] += strength * z * float(coef["fast"])
    peak = max(logits.values())
    weights = {name: math.exp(logits[name] - peak) for name in SCENARIOS}
    norm = sum(weights.values())
    return {name: round(weights[name] / norm, 4) for name in SCENARIOS}


def adjust_scenario_frequency(frequency: Optional[dict],
                              race: RaceRecord,
                              params: Optional[dict]) -> Optional[dict]:
    """Return the frequency, corrected for today's field if possible.

    Every guard returns the input untouched: no params, a label
    version the model was not fitted under, a race whose segment
    has no fitted block, or a field too thin to profile. On success
    the returned dict keeps the frequency's sample / scope /
    labelVersion and gains ``modelVersion`` and ``modelStrength``
    so downstream text can disclose the adjustment.
    """
    if not frequency or not params:
        return frequency
    if frequency.get("labelVersion") != params.get("labelVersion"):
        return frequency
    block = segment_params(race, params)
    if block is None:
        return frequency
    features = field_features(race, params)
    if features is None:
        return frequency
    adjusted = dict(frequency)
    adjusted.update(adjust_probabilities(frequency, features, block))
    adjusted["modelVersion"] = params["version"]
    adjusted["modelStrength"] = block["strength"]
    return adjusted
