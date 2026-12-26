#!/usr/bin/env python3
"""Keep the newer researched reading when a regeneration commits.

arvexq-netkeiba-original checks out main when the run starts, so a
bias-reread apply that lands while the run is still generating is
invisible to it: the run's carry-over preserves the researched blocks
of its (stale) checkout, and the commit - on the reset-and-regraft
retry path in particular - then puts the stale researched block back
over the newer one on main (2026-12-26: the 13:46 Hanshin reread,
signature neutral/neutral@4, was overwritten by the 12:46 reading,
front/neutral@3, this way).

The workflow therefore runs this merge at commit time against the
current origin/main version of the file: for every race, the
researched block with the newer reread stamp (bias.reread.checkedAt,
falling back to researchedAt) wins, whichever file it sits in.  Model
blocks are never taken from the other file - generation stays the
generator's job; this only stops a newer reading from being un-read.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path


def _stamp(block):
    """Freshness stamp of a researched block, or None for other blocks."""
    if not isinstance(block, dict) or block.get("generation") != "researched":
        return None
    reread = (block.get("bias") or {}).get("reread") or {}
    return reread.get("checkedAt") or block.get("researchedAt") or ""


def _key(stamp):
    try:
        return (1, datetime.fromisoformat(stamp).timestamp())
    except Exception:
        return (0, stamp)


def merge_newer_researched(body: dict, other: dict) -> list:
    """Take researched blocks from ``other`` that are newer than body's.

    Returns the race ids whose blocks were replaced.
    """
    if not isinstance(other, dict) or other.get("date") != body.get("date"):
        return []
    changed = []
    races = body.setdefault("races", {})
    for rid, oblk in (other.get("races") or {}).items():
        ostamp = _stamp(oblk)
        if ostamp is None:
            continue
        cstamp = _stamp(races.get(rid))
        if cstamp is None or _key(ostamp) > _key(cstamp):
            races[rid] = oblk
            if isinstance(body.get("withheld"), dict):
                body["withheld"].pop(rid, None)
            changed.append(rid)
    return changed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--newer", required=True,
                    help="file whose newer researched blocks win "
                         "(e.g. the origin/main version at commit time)")
    ap.add_argument("--file", default="",
                    help="file to update in place "
                         "(default: rewrite/data/original_researched/<date>.json)")
    args = ap.parse_args()
    path = Path(args.file) if args.file else \
        Path(f"rewrite/data/original_researched/{args.date}.json")
    body = json.loads(path.read_text(encoding="utf-8"))
    other = json.loads(Path(args.newer).read_text(encoding="utf-8"))
    changed = merge_newer_researched(body, other)
    if changed:
        path.write_text(json.dumps(body, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        print("MERGE_RESEARCHED", body.get("date"),
              "took newer researched blocks for:",
              ",".join(sorted(changed)))
    else:
        print("MERGE_RESEARCHED", body.get("date"),
              "no newer researched blocks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
