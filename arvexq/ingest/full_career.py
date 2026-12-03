"""Date-bounded observed career history. Unknown coverage is never called complete."""
from __future__ import annotations
import copy
import re
from datetime import date
from typing import Any

def date_key(value: Any) -> str:
    raw = str(value or "").strip().replace("/", "-").replace(".", "-")
    if re.fullmatch(r"\d{8}", raw):
        raw = raw[:4] + "-" + raw[4:6] + "-" + raw[6:]
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except (TypeError, ValueError):
        return ""

def _fill_missing(saved_value: Any, name: str) -> bool:
    if saved_value in (None, "", [], {}):
        return True
    # Producers that never observed the weather write the placeholder
    # "不明"; it is not data, so a real observation may replace it. Every
    # other field keeps strict fill-only semantics.
    return name == "weather" and saved_value == "不明"


def merge_career(existing: Any, incoming: Any, cutoff: str) -> list[dict[str, Any]]:
    end = date_key(cutoff)
    if not end:
        return []
    found: dict[str, dict[str, Any]] = {}
    for raw in [*(existing if isinstance(existing, list) else []),
                *(incoming if isinstance(incoming, list) else [])]:
        if not isinstance(raw, dict):
            continue
        at = date_key(raw.get("date") or raw.get("raceDate") or raw.get("日付"))
        if not at or at >= end:
            continue
        item = copy.deepcopy(raw)
        item["date"] = at
        # A horse cannot have multiple starts on the same day. Merge complementary
        # source fields instead of double counting conflicting provider identities.
        # A horse cannot have two starts on the same calendar date.
        # Date-only identity also deduplicates feeds that omit track or race ID.
        key = at
        if key not in found:
            found[key] = item
            continue
        saved = found[key]
        for name, value in item.items():
            if name in ("cornerPositions", "passing") and isinstance(value, list):
                previous = saved.get(name)
                if not isinstance(previous, list):
                    saved[name] = copy.deepcopy(value)
                else:
                    saved[name] = [
                        v if v not in (None, "", 0) else (value[i] if i < len(value) else v)
                        for i, v in enumerate(previous + [None] * max(0, len(value) - len(previous)))
                    ]
            elif (name == "finish" and saved.get("finish") in (None, "", 0, "0")
                  and item.get("researchOfficialPriorFinishVerified") is True
                  and type(value) is int and value >= 1
                  and (not saved.get("track") or saved.get("track") == item.get("track"))
                  and (not saved.get("raceNumber") or str(saved.get("raceNumber")) == str(item.get("raceNumber")))):
                saved[name] = value
            elif _fill_missing(saved.get(name), name) and value not in (None, "", [], {}):
                saved[name] = copy.deepcopy(value)
    return sorted(found.values(), key=lambda x: x["date"], reverse=True)

_SCRATCH_MARKERS = ("出走取消", "競走取消", "競走除外", "欠場", "取消", "除外",
                    "競走取止め", "競走取り止め", "取止め", "取り止め")


def is_never_started(run: Any) -> bool:
    """True when a dated career row records an entry that never started
    （出走取消 / 競走除外 / 欠場 / 競走取止め）, as opposed to a start.

    A scratched entry is not a start, and neither is an entry in a
    race that was called off before it ran （競走取止め）: the official
    start counts this module verifies against exclude both, so
    counting such a row as an observed run makes a fully acquired
    career look mismatched (2026-12-03 Sonoda 7R: a NAR-CSV row for
    2026-07-08 whose marginText reads 出走取消 sat next to the
    horse's five real starts, the audit read 6 observed vs 5
    reported, and the whole race shipped without a forecast; the
    2026-12-01 水沢/金沢 disabled races were the same story with
    競走取止め rows).  Only explicit markers count: a bare finish of
    0 with no marker stays an observed (if unusable) row, so
    genuinely unexplained extras still fail verification.  A
    mid-race 競走中止 is a start and is deliberately NOT a marker.
    """
    if not isinstance(run, dict):
        return False
    if run.get("scratched") or run.get("withdrawn"):
        return True
    for key in ("marginText", "status", "resultStatus",
                "finishLabel", "finishText"):
        text = str(run.get(key) or "").strip()
        if text and any(marker in text for marker in _SCRATCH_MARKERS):
            return True
    fin = run.get("finish")
    if isinstance(fin, str) and fin.strip().startswith(("取", "除")):
        return True
    return False


def audit_career(horse: dict[str, Any], cutoff: str, requested: int,
                 providers: list[str]) -> dict[str, Any]:
    end = date_key(cutoff)
    merged = merge_career(horse.get("allPastRuns"), horse.get("recentRaces"), cutoff)
    # Entries that never started are not starts: they are recorded
    # for transparency but excluded from the observed-starts account
    # the reported total is verified against.
    non_starts = [r for r in merged if is_never_started(r)]
    runs = [r for r in merged if not is_never_started(r)]
    stats = next((horse[k] for k in ("careerStartEvidence", "careerStats")
                  if isinstance(horse.get(k), dict) and horse[k].get("asOfRaceDate") == end), {})
    # A start count is evidence only for the race date it was computed for.
    # Legacy counts without asOfRaceDate may include later starts.
    bound = stats.get("asOfRaceDate") == end and not stats.get("conflict")
    declared = next((int(stats[k]) for k in ("starts", "totalStarts", "careerStarts")
                     if bound and str(stats.get(k) if stats.get(k) is not None else "").isdigit()), None)
    observed_dates = {r["date"] for r in runs}
    listed = stats.get("startDates") if bound and isinstance(stats.get("startDates"), list) else None
    unobserved = sorted(set(listed) - observed_dates) if listed is not None else None
    unexpected = sorted(observed_dates - set(listed)) if listed is not None else None
    missing = max(0, declared - len(runs)) if declared is not None else None
    dates_ok = listed is None or (not unobserved and not unexpected)
    complete = declared is not None and len(runs) == declared and dates_ok
    return {
        "version": "arvexq-career-coverage-v1", "observedRuns": len(runs),
        "requestedLimit": requested, "requestedAtRaceDate": end,
        "providersAttempted": sorted(set(providers)),
        "reportedStarts": declared, "unobservedMinimum": missing,
        "reportedStartsSource": stats.get("source") if declared is not None else None,
        "reportedStartsConflict": bool(stats.get("conflict")) and stats.get("asOfRaceDate") == end,
        "unobservedDates": unobserved, "unexpectedDates": unexpected,
        "nonStartDates": sorted({r["date"] for r in non_starts}),
        # Exact equality only (over starts; never-started entries are
        # excluded above): more observed starts than reported starts
        # means the count source or the deduplication cannot be
        # trusted as proof.
        "complete": complete,
        "status": ("missing" if not runs and declared != 0 else
                   "unverified" if declared is None else
                   "incomplete" if missing or unobserved else
                   "count-mismatch" if not complete else "reported-starts-covered"),
    }
