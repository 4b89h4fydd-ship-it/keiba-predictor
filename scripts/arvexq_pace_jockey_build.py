#!/usr/bin/env python3
"""Build the frozen jockey early-position stats for pace.py.

Replays the results archive chronologically (the same walk-forward
accumulation the 2026-12-06 pace rework measured with): for every
ride, the residual is the horse's actual first-corner position
ratio minus that horse's own prior baseline (the plain mean of its
earlier first-corner ratios). Aggregated per jockey as
(residual sum, ride count); pace.py shrinks it by sum/(n+20) and
applies it, times the per-circuit lambda, to the start / corner3 /
corner4 stage orders only.

Usage: arvexq_pace_jockey_build.py ARCHIVE_JSONL OUT_JSON
The archive is the research results file (one race per line:
date, circuit, fieldSize, runners[{name, jockey, corners, finish}],
障害 excluded). The output is committed to
rewrite/data/pace_jockey_stats.json and loaded by the publisher;
regenerate it when the archive is refreshed.
"""
import json
import sys
from collections import defaultdict


def main() -> int:
    src, out_path = sys.argv[1], sys.argv[2]
    races = []
    for line in open(src, encoding="utf-8"):
        r = json.loads(line)
        if r.get("surface") == "障害":
            continue
        races.append(r)
    races.sort(key=lambda r: (r["date"], r["rid"]))

    horse_start_agg = defaultdict(lambda: [0.0, 0])
    jockey_resid = defaultdict(lambda: [0.0, 0])
    first_date = races[0]["date"] if races else None
    last_date = races[-1]["date"] if races else None
    for r in races:
        field = r["fieldSize"]
        if not field or field < 2:
            continue
        for rn in r["runners"]:
            cp = [v for v in (rn.get("corners") or [])
                  if isinstance(v, (int, float))]
            if not cp:
                continue
            s_r = cp[0] / field
            base_sum, base_n = horse_start_agg[rn["name"]]
            if base_n and rn.get("jockey"):
                jockey_resid[rn["jockey"]][0] += s_r - base_sum / base_n
                jockey_resid[rn["jockey"]][1] += 1
            horse_start_agg[rn["name"]][0] += s_r
            horse_start_agg[rn["name"]][1] += 1

    table = {name: [round(s, 4), n]
             for name, (s, n) in sorted(jockey_resid.items()) if n >= 5}
    doc = {
        "version": "pace-jockey-stats-v1",
        "fitWindow": [first_date, last_date],
        "definition": ("per-ride residual = first-corner position "
                       "ratio - the horse's prior mean first-corner "
                       "ratio; aggregated as [residual sum, rides]; "
                       "pace.py applies lambda * sum / (rides + 20)"),
        "jockeys": table,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(f"jockeys: {len(table)}  window: {first_date}..{last_date}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
