#!/usr/bin/env python3
"""horse sex/age time-series capture (research only — never feeds prediction).

User order (2026-12-05): start saving every runner's sex (牡 / 牝 /
セン) and age, day by day, so the "first start after gelding" idea
can be tested later. The historical results archive (2025-01 to
2026-11) carries no sex field per runner, so that hypothesis cannot
be checked on the past; from today on, the same horse's sex can be
diffed across days and a 牡 -> セン change (and the first start
after it) becomes identifiable. Nothing here feeds the prediction
engine, the app or the posts.

Source: the day's race-details files that the production collector
already writes for every JRA and NAR race:
  rewrite/data/nk_forward/<date>/race-details/<raceId>.json
Each file's detail.horses[] carries horseNumber / name / id
(netkeiba horse id) / sex / age, parsed from the netkeiba entry
pages for both circuits, so this capture adds no new scraping — it
only snapshots the fields into a flat research file before the
forward folders rotate away.

Output: rewrite/data/research/horse_sex_age/<date>.jsonl
  one JSON object per horse per race. Races already present in the
  day's file are skipped (re-runs never duplicate a race), so a
  morning pass and an evening pass can both run safely.

Sex values are normalised to 牡 / 牝 / セン (the source abbreviates
geldings as セ); an unknown value is stored as-is and a missing one
as null rather than dropping the runner, so coverage stays visible.
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NK_FORWARD = os.path.join(REPO_ROOT, "rewrite", "data", "nk_forward")
OUT_DIR = os.path.join(REPO_ROOT, "rewrite", "data", "research", "horse_sex_age")

# The source (netkeiba entry pages) abbreviates geldings as セ.
SEX_NORMALIZE = {"セ": "セン"}


def jst_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))


def iso_jst(d: dt.datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%S+09:00")


def already_captured(out_file: str) -> set[str]:
    done: set[str] = set()
    try:
        with open(out_file, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("raceId"):
                    done.add(row["raceId"])
    except FileNotFoundError:
        pass
    return done


def capture(date: str, nk_forward: str, out_dir: str) -> tuple[int, int]:
    details_dir = os.path.join(nk_forward, date, "race-details")
    os.makedirs(out_dir, exist_ok=True)
    out_file = os.path.join(out_dir, f"{date}.jsonl")
    done = already_captured(out_file)
    captured_at = iso_jst(jst_now())
    races = 0
    horses_total = 0
    files = sorted(glob.glob(os.path.join(details_dir, "*.json")))
    if not files:
        print(f"HORSE_SEX_AGE no race-details for date={date} dir={details_dir}")
        return 0, 0
    with open(out_file, "a", encoding="utf-8") as out:
        for path in files:
            try:
                with open(path, encoding="utf-8") as fh:
                    payload = json.load(fh)
            except (OSError, json.JSONDecodeError) as error:
                print(f"HORSE_SEX_AGE_SKIP file={path} {error}", file=sys.stderr)
                continue
            summary = payload.get("summary") or {}
            detail = payload.get("detail") or {}
            race_id = summary.get("race_id") or summary.get("id")
            horses = detail.get("horses") or []
            if not race_id or not horses:
                print(f"HORSE_SEX_AGE_SKIP file={path} no race_id/horses",
                      file=sys.stderr)
                continue
            if race_id in done:
                continue
            for horse in horses:
                sex = horse.get("sex")
                if isinstance(sex, str):
                    sex = SEX_NORMALIZE.get(sex.strip(), sex.strip()) or None
                record = {
                    "version": "arvexq-research-horse-sex-age-v1",
                    "date": summary.get("date") or date,
                    "circuit": summary.get("circuit"),
                    "venue": summary.get("track"),
                    "raceNumber": summary.get("race_no"),
                    "raceId": race_id,
                    "horseNumber": horse.get("horseNumber"),
                    "horseId": horse.get("id"),
                    "name": horse.get("name"),
                    "sex": sex,
                    "age": horse.get("age"),
                    "source": "nk_forward/race-details",
                    "capturedAt": captured_at,
                }
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                horses_total += 1
            out.flush()
            done.add(race_id)
            races += 1
            print(f"HORSE_SEX_AGE_CAPTURED race={race_id} horses={len(horses)}")
    print(f"HORSE_SEX_AGE date={date} races={races} horses={horses_total}")
    return races, horses_total


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", default=None,
                        help="対象日 YYYY-MM-DD（既定: 当日 JST）")
    parser.add_argument("--nk-forward", default=NK_FORWARD)
    parser.add_argument("--out-dir", default=OUT_DIR)
    args = parser.parse_args(argv)
    date = args.date or jst_now().strftime("%Y-%m-%d")
    capture(date, args.nk_forward, args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
