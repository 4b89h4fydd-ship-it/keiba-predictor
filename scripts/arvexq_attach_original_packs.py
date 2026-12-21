#!/usr/bin/env python3
"""Graft the day's original onto the race packs already published.

The original reaches a pack only when a lane rebuilds that race
(arvexq_static_api_build.py -> attach_researched_original).  A race the
legacy engine did not issue (2026-12-09: 名古屋3R "insufficient scored
runners", 名古屋10R no 3rd-corner data) is never rebuilt after the
morning original is computed, so it kept no original: no marks, no
全頭診断, no bets in the app, and the morning post gate counted it as
not ready.  This step runs after the original workflow and attaches the
original to every pack of the date that lacks it (or carries an older
one), leaving everything else in the pack untouched.

    python scripts/arvexq_attach_original_packs.py --date 2026-12-09
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arvexq_researched_original as ro  # noqa: E402

ROOT = HERE.parent
OUT_DIR = ROOT / "arvexq" / "ui" / "static" / "api-static"


class _Model:
    def __init__(self, date, details):
        self.date = date
        self.details = details


def run(date: str, out_dir: Path = OUT_DIR) -> dict:
    race_dir = out_dir / "race"
    files = sorted(race_dir.glob(f"*-{date}-*.json"))
    packs, details = {}, {}
    for f in files:
        try:
            pack = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        det = pack.get("detail") if isinstance(pack, dict) else None
        if not isinstance(det, dict) or not det.get("id"):
            continue
        packs[det["id"]] = (f, pack)
        details[det["id"]] = det
    def _marks_view(d):
        # The attach may now change more than the original block
        # (the Kochi keshi guard also re-deals predictionMarks
        # and the views derived from them), so the write-back
        # watches every mark-bearing key.
        return json.dumps({k: d.get(k) for k in (
            "fourPillar", "predictionMarks", "combinedMarks",
            "recommended", "originalModel")}, sort_keys=True,
            ensure_ascii=False)

    before = {rid: _marks_view(d) for rid, d in details.items()}
    report = ro.attach_researched_original(_Model(date, details), out_dir)
    changed = 0
    for rid, (f, pack) in packs.items():
        after = _marks_view(details[rid])
        if after == before[rid]:
            continue
        raw = f.read_text(encoding="utf-8")
        if raw.startswith("{\n"):
            text = json.dumps(pack, ensure_ascii=False,
                              indent=1 if raw.startswith('{\n "') else 2)
        else:  # the packs are minified
            text = json.dumps(pack, ensure_ascii=False, separators=(",", ":"))
        f.write_text(text
                     + ("\n" if raw.endswith("\n") else ""), encoding="utf-8")
        changed += 1
    print("ATTACH_ORIGINAL_PACKS", date, "packs", len(packs), "changed", changed,
          "report", report)
    return {"packs": len(packs), "changed": changed}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    run(a.date)
    return 0


if __name__ == "__main__":
    sys.exit(main())
