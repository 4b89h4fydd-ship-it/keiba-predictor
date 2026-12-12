#!/usr/bin/env python3
"""Build per-date NAR official material files from a keiba.go.jp
horselist CSV.

The static pack build (scripts/arvexq_static_api_build.py) reads
``rewrite/data/nar_official/<date>/horselist.json`` — the
transport that carries the NAR's own official data-download
material into the packs, in the same style as the nk_forward /
kb_forward material trees.  This builder is the normaliser
between the download side and that file.

Input is a horselist CSV from the keiba.go.jp data download
(daily or monthly; fetched through the connector helper, which
enforces the official rate limits — this script never fetches
anything itself).  The CSV has no horse id, so each row keeps
its identity evidence (name, birth date, age) next to the
material values; the pack-side graft re-checks name and age
against the roster before handing a row over.

Material carried per horse (all figures as of before the
race): the pre-race body weight and its change, the horse's
own record at this course and at this distance, its dirt
left- / right-handed records, and its best time (overall and
on good going).  Display material only — every one of these
signals was verified as already priced by the market
(2026-12-13), so nothing here may feed a forecast, a mark or
a bet.

Usage:
  python3 scripts/arvexq_nar_official_materials_build.py \
      --csv /path/to/20261213_horselist.csv \
      [--out-dir rewrite/data/nar_official] [--date 2026-12-13]

Without --date, one material file is written per race date
present in the CSV (a monthly CSV therefore fills a month).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

_INT_RE = re.compile(r"^[+-]?\d+$")

# CSV column -> material field, for the verbatim record strings.
_RECORD_COLUMNS = (
    ("当競馬場成績", "courseRecord"),
    ("うち当距離成績", "distanceRecord"),
    ("ダート左成績", "leftRecord"),
    ("ダート右成績", "rightRecord"),
    ("最高タイム", "bestTime"),
    ("最高タイム良馬場", "bestTimeGood"),
)


def _iso_date(raw: str) -> str:
    raw = (raw or "").strip()
    if re.match(r"^\d{8}$", raw):
        return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]}"
    return raw


def _int_or_none(raw: Any) -> int | None:
    text = str(raw or "").strip()
    if _INT_RE.match(text):
        return int(text)
    return None


def convert(csv_path: Path) -> dict[str, dict]:
    """CSV rows -> {date: material} in the pack graft's shape."""
    by_date: dict[str, dict[str, dict]] = {}
    skipped = 0
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            date = _iso_date(row.get("競走年月日") or "")
            track = (row.get("競馬場") or "").strip()
            race_no = _int_or_none(row.get("レース番号"))
            horse_no = _int_or_none(row.get("馬番"))
            name = (row.get("馬名") or "").strip()
            if not date or not track or not race_no or not horse_no \
                    or not name:
                skipped += 1
                continue
            entry: dict[str, Any] = {"name": name}
            birth = _iso_date(row.get("生年月日") or "")
            if birth:
                entry["birthDate"] = birth
            age = _int_or_none(row.get("齢"))
            if age is not None:
                entry["age"] = age
            weight = _int_or_none(row.get("馬体重"))
            if weight is not None:
                entry["bodyWeight"] = weight
            change = _int_or_none(row.get("馬体重増減"))
            if change is not None:
                entry["bodyWeightChange"] = change
            for column, field in _RECORD_COLUMNS:
                value = (row.get(column) or "").strip()
                if value:
                    entry[field] = value
            races = by_date.setdefault(date, {})
            box = races.setdefault(
                f"{track}|{race_no}",
                {"track": track, "raceNumber": race_no, "horses": {}})
            box["horses"][str(horse_no)] = entry
    materials: dict[str, dict] = {}
    for date, races in sorted(by_date.items()):
        horses = sum(len(b["horses"]) for b in races.values())
        with_weight = sum(
            1 for b in races.values() for e in b["horses"].values()
            if "bodyWeight" in e)
        materials[date] = {
            "date": date,
            "material": "nar official horselist",
            "source": "keiba.go.jp",
            "races": races,
            "coverage": {"races": len(races), "horses": horses,
                         "horsesWithWeight": with_weight},
        }
    if skipped:
        print("NAR_OFFICIAL_MATERIALS_SKIPPED_ROWS", skipped)
    return materials


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--csv", required=True,
                   help="keiba.go.jp horselist CSV (daily or monthly)")
    p.add_argument("--out-dir", default=None,
                   help="materials root (default: "
                        "<repo>/rewrite/data/nar_official)")
    p.add_argument("--date", default=None,
                   help="write only this date (YYYY-MM-DD)")
    args = p.parse_args()

    csv_path = Path(args.csv)
    if not csv_path.is_file():
        print(f"NAR_OFFICIAL_MATERIALS_NO_CSV {csv_path}")
        return 2
    if args.out_dir:
        out_root = Path(args.out_dir)
    else:
        out_root = (Path(__file__).resolve().parent.parent
                    / "rewrite" / "data" / "nar_official")

    materials = convert(csv_path)
    written = 0
    for date, material in materials.items():
        if args.date and date != args.date:
            continue
        out_path = out_root / date / "horselist.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(material, ensure_ascii=False, sort_keys=True),
            encoding="utf-8")
        cov = material["coverage"]
        print("NAR_OFFICIAL_MATERIALS", date, "races", cov["races"],
              "horses", cov["horses"], "withWeight",
              cov["horsesWithWeight"], "->", out_path)
        written += 1
    if not written:
        print("NAR_OFFICIAL_MATERIALS_NOTHING_WRITTEN",
              "date", args.date or "(any)")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
