"""Scratch watch for the day's トリプル馬単 plan (2026-12-11, owner
order after the 船橋 accident).

What happened: 船橋10R 7番 ジーティーアムール was 競走除外 (illness)
during the day, but the official odds feed expresses that by
dropping the horse from its list, and the plan built that morning
kept the horse in its pairs.  The formal post went out at 19:07
with the excluded horse still in the bets.  The builder has since
learned the feed's rule (a runner missing from a newer live-odds
file is out — see _overlay_live_odds in arvexq_build_jushoshiki.py),
but nothing re-ran the builder between the fixed morning/afternoon
slots and the formal post: the exclusion was only picked up when
somebody noticed by hand.

This watch closes that gap.  The live-odds lane republishes the
official odds every few minutes; right after it does, this script
compares the day's published triple plan against the fresh feed:

- a horse the plans actually bet on (any plan's pairs) that the
  feed now flags as scratched, or that has vanished from the feed
  although the race pack still lists it, means the plan is stale;
- while the plan may still change (before the formal post is due),
  the plan is rebuilt through the normal entry point
  (arvexq_auto_triple.py, which applies the same live odds and
  re-checks the freeze itself);
- once the formal post is due the plan file is frozen — what was
  posted is what the nightly report scores — so the watch only
  reports the detection and never rewrites the file.  The app
  flags the horse on screen from the same feed instead.

Exit status is 0 for every business outcome (clear / rebuilt /
detected-but-frozen); the JSON line on stdout says which.  The
live-odds workflow treats a non-zero exit as a warning only, so a
watch failure never blocks the odds republication itself.

  python scripts/arvexq_triple_scratch_watch.py --date 2026-12-11
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arvexq_auto_triple as autotriple

ROOT = autotriple.ROOT
API = autotriple.API
JST = dt.timezone(dt.timedelta(hours=9))


def plan_numbers(plan: dict) -> dict[str, set[int]]:
    """raceId -> the horse numbers the published plans bet on.

    Every plan in the file counts (本線 / 高配当 / オリジナル):
    a scratched horse in any of them is a stale plan.  The races'
    candidate lists are the whole field, so they are not the
    trigger — the accident was a horse inside the bets.
    """
    out: dict[str, set[int]] = {}
    for plan in (plan.get("plans") or {}).values():
        if not isinstance(plan, dict):
            continue
        for leg in plan.get("legs") or []:
            if not isinstance(leg, dict) or not leg.get("raceId"):
                continue
            numbers = out.setdefault(str(leg.get("raceId")), set())
            for pair in leg.get("pairs") or []:
                if not isinstance(pair, dict):
                    continue
                for key in ("firstNumber", "secondNumber"):
                    try:
                        numbers.add(int(pair[key]))
                    except (KeyError, TypeError, ValueError):
                        continue
    return out


def _pack_stamp(detail: dict) -> dt.datetime | None:
    """The pack's odds capture time, parsed exactly as the
    builder's overlay parses it (HH:MM[:SS] on the race date, or
    an ISO stamp)."""
    stamp = str(detail.get("oddsUpdatedAt") or "")
    try:
        if len(stamp) >= 5 and stamp[2] == ":" and detail.get("date"):
            if len(stamp) == 5:
                stamp += ":00"
            return dt.datetime.fromisoformat(f"{detail['date']}T{stamp}+09:00")
        if stamp:
            return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return None


def out_numbers(live: dict | None, race_id: str,
                pack: dict | None) -> set[int] | None:
    """The numbers the latest official odds say are out, or None
    when the feed cannot judge this race.

    Mirrors _overlay_live_odds: the feed is usable only when it
    is ok, names this race, and is newer than the pack's odds
    stamp.  A usable feed convicts two ways — a row flagged
    scratched, and a pack runner with no row at all (the feed
    lists only horses still running).  A feed with no usable
    rows at all judges nothing.
    """
    if not isinstance(live, dict) or not isinstance(pack, dict):
        return None
    if not live.get("ok") or str(live.get("race_id") or "") != str(race_id):
        return None
    try:
        live_at = dt.datetime.fromisoformat(
            str(live.get("oddsUpdatedAt")).replace("Z", "+00:00"))
    except ValueError:
        return None
    pack_at = _pack_stamp(pack)
    if pack_at is not None and pack_at >= live_at:
        return None
    seen: set[int] = set()
    out: set[int] = set()
    for row in live.get("odds") or []:
        if not isinstance(row, dict):
            continue
        try:
            number = int(row.get("horse_no"))
        except (TypeError, ValueError):
            continue
        seen.add(number)
        if row.get("scratched"):
            out.add(number)
    if not seen:
        return None
    for horse in pack.get("horses") or []:
        if not isinstance(horse, dict):
            continue
        try:
            number = int(horse.get("horseNumber"))
        except (TypeError, ValueError):
            continue
        if number not in seen:
            out.add(number)
    return out


def _load_json(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def detect(date: str, api_dir: str | None = None) -> dict[str, list[int]]:
    """{raceId: [numbers]} — planned horses the fresh feed says
    are out.  Empty when the plan is current, absent, or no feed
    can judge (a feed failure never fabricates a rebuild)."""
    api = api_dir or API
    plan = _load_json(os.path.join(api, "triple-umantan", f"{date}.json"))
    if plan is None:
        return {}
    hits: dict[str, list[int]] = {}
    for race_id, numbers in plan_numbers(plan).items():
        pack_body = _load_json(os.path.join(api, "race", f"{race_id}.json"))
        pack = (pack_body or {}).get("detail") or {}
        live = _load_json(os.path.join(api, "live-odds", f"{race_id}.json"))
        out = out_numbers(live, race_id, pack)
        if out is None:
            continue
        bad = sorted(numbers & out)
        if bad:
            hits[race_id] = bad
    return hits


def decide(hits: dict, frozen_reason: str | None,
           check_only: bool) -> str:
    """clear / rebuild / report-only — the freeze rule and the
    operator's check-only flag both outrank a rebuild."""
    if not hits:
        return "clear"
    if frozen_reason or check_only:
        return "report-only"
    return "rebuild"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, help="target date, YYYY-MM-DD")
    parser.add_argument("--check-only", action="store_true",
                        help="detect and report only; never rebuild")
    args = parser.parse_args(argv)

    hits = detect(args.date)
    frozen = autotriple._frozen(args.date) if hits else None
    action = decide(hits, frozen, args.check_only)
    if action == "clear":
        print(json.dumps({"date": args.date, "scratchWatch": "clear"},
                         ensure_ascii=False))
        return 0
    if action == "report-only":
        print(json.dumps(
            {"date": args.date, "scratchWatch": "detected-not-rebuilt",
             "horses": hits,
             "reason": frozen or "check-only"},
            ensure_ascii=False))
        return 0
    # Rebuild through the normal entry point: it reads the same
    # live odds, excludes the horse, and re-checks the freeze.
    result = subprocess.run(
        [sys.executable,
         os.path.join(ROOT, "scripts", "arvexq_auto_triple.py"),
         "--date", args.date])
    print(json.dumps({"date": args.date, "scratchWatch": "rebuilt",
                      "horses": hits}, ensure_ascii=False))
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
