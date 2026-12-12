"""Completeness of a day's original (researched) file.

The morning gate of arvexq-netkeiba-original used to treat the mere
existence of rewrite/data/original_researched/<date>.json as "the
day is done".  On 2026-12-13 an early 03:05 run wrote the file with
every JRA race withheld (the keibabook tables had not been collected
yet), and the gate then blocked the whole day: no JRA original was
ever generated.  A file counts as done only when every race the
generator attempts is actually generated - none withheld for missing
materials, none missing outright.

The generator (arvexq_netkeiba_original.build_day) attempts every
race in the day pack except the classes it skips by design: jump
races (surface 障害) and 帯広 (banei).  Those are excluded here too,
so a normal day can reach "complete".

Usage:
    python3 scripts/arvexq_original_completeness.py --date 2026-12-13
    python3 scripts/arvexq_original_completeness.py --date 2026-12-13 --check

Prints one JSON line: {"expected", "generated", "withheld",
"missing", "complete"}.  With --check the exit status is 0 only
when the day is complete (1 = partial, 2 = no day pack to judge by).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "arvexq" / "ui" / "static" / "api-static"
RESEARCHED = ROOT / "rewrite" / "data" / "original_researched"


def expected_races(day: dict) -> list[str]:
    """Race ids the generator would attempt from a day pack: all of
    them except jump races and banei, which build_day skips."""
    out = []
    for row in day.get("races") or []:
        rid = str(row.get("id") or "")
        if not rid:
            continue
        if row.get("surface") == "障害" or "帯広" in rid:
            continue
        out.append(rid)
    return out


def assess(day: dict, researched: dict | None) -> dict:
    """Compare a day pack with a researched file.  `researched=None`
    (no file, or an unreadable one) means nothing is generated yet."""
    expected = expected_races(day)
    if not isinstance(researched, dict):
        return {"expected": len(expected), "generated": 0,
                "withheld": [], "missing": list(expected),
                "complete": False}
    races = researched.get("races") or {}
    withheld = researched.get("withheld") or {}
    generated = [r for r in expected if r in races]
    held = [r for r in expected if r in withheld and r not in races]
    missing = [r for r in expected
               if r not in races and r not in withheld]
    return {"expected": len(expected), "generated": len(generated),
            "withheld": held, "missing": missing,
            "complete": not held and not missing}


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--day", default="",
                    help="day pack path (default: the static API tree)")
    ap.add_argument("--researched", default="",
                    help="researched file path (default: rewrite/data)")
    ap.add_argument("--check", action="store_true",
                    help="exit 0 only when the day is complete")
    args = ap.parse_args()
    day_path = (Path(args.day) if args.day
                else PACKS / "day" / f"{args.date}.json")
    res_path = (Path(args.researched) if args.researched
                else RESEARCHED / f"{args.date}.json")
    day = _load(day_path)
    if not isinstance(day, dict):
        print(json.dumps({"error": f"no day pack at {day_path}"}))
        return 2
    out = assess(day, _load(res_path))
    print(json.dumps(out, ensure_ascii=False))
    if args.check:
        return 0 if out["complete"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
