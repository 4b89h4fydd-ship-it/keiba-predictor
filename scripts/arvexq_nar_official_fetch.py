#!/usr/bin/env python3
"""Fetch today's keiba.go.jp daily race file and build today's
NAR official material (``rewrite/data/nar_official/<date>/
horselist.json``) with ``arvexq_nar_official_materials_build``.

This is the download half of the NAR official material lane;
the converter itself never fetches anything.  Programmatic
download is officially permitted for this endpoint only (the
keiba.go.jp data-download manual), under the official rate
limit for daily files of one download per 2 minutes.  This
script downloads exactly once per run and never retries; the
collect workflow runs it a few times a day, hours apart, so
the limit is met by construction.

Why several runs a day: the daily file is republished about
every 2 minutes, but a horse's body weight appears in it only
after the venue announces it on the morning of the race day
(at 02:40 on 2026-12-13 every weight was still empty, while
records and best times were already there).  Each run
therefore rewrites today's material from the freshest file:

  * early morning - records / best times before the pack builds
  * late morning  - day-meeting weights (first races ~10:30)
  * mid afternoon - night-meeting weights (first races ~14:30)
  * early evening - late cards (Kochi / Obihiro) before the
    evening pack builds

Fail-soft by design: a download error, a file that is not a
ZIP, a ZIP without a horselist, or a day with no NAR racing
all leave the existing material untouched and exit 0, so this
lane can never break the pack builds downstream.  The graft
side (``attach_nar_official``) also does nothing when the
material is absent.  Display material only - nothing here may
feed a forecast, a mark or a bet (verified 2026-12-13: every
signal in it is already priced by the market).

Usage:
  python3 scripts/arvexq_nar_official_fetch.py \
      [--date 2026-12-13] [--out-dir rewrite/data/nar_official]
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import sys
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

DAILY_URL = ("https://www.keiba.go.jp/KeibaWeb/DataDownload/"
             "RaceDataDownload?type=daily")
USER_AGENT = "arvexq-nar-official-collect/1.0"
_JST = timezone(timedelta(hours=9))


def _load_converter():
    """Load the sibling converter module by path (works both
    from the repo root and from inside scripts/)."""
    path = (Path(__file__).resolve().parent
            / "arvexq_nar_official_materials_build.py")
    spec = importlib.util.spec_from_file_location(
        "arvexq_nar_official_materials_build", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def download(url: str = DAILY_URL) -> bytes:
    """One download of the daily race ZIP.  No retries - the
    official limit for daily files is one download per
    2 minutes, and the lane's schedule spaces runs by hours."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def _horselist_member(zf: zipfile.ZipFile) -> str | None:
    for name in zf.namelist():
        if Path(name).name.endswith("_horselist.csv"):
            return name
    return None


def run(date: str, out_root: Path, download_fn=download) -> int:
    """Fetch -> convert -> write today's material.  Always
    returns 0; the log line says what happened."""
    try:
        blob = download_fn(DAILY_URL)
    except Exception as exc:  # network, HTTP, timeout - transient
        print("NAR_OFFICIAL_FETCH_DOWNLOAD_FAILED", repr(exc))
        return 0
    if blob[:2] != b"PK":
        print("NAR_OFFICIAL_FETCH_NOT_A_ZIP", "bytes", len(blob))
        return 0
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            member = _horselist_member(zf)
            if member is None:
                print("NAR_OFFICIAL_FETCH_NO_HORSELIST",
                      zf.namelist())
                return 0
            raw = zf.read(member)
    except zipfile.BadZipFile as exc:
        print("NAR_OFFICIAL_FETCH_BAD_ZIP", repr(exc))
        return 0
    conv = _load_converter()
    with tempfile.TemporaryDirectory() as tmp:
        csv_path = Path(tmp) / Path(member).name
        csv_path.write_bytes(raw)
        materials = conv.convert(csv_path)
    material = materials.get(date)
    if material is None:
        # No NAR racing today, or the file for today is not
        # published yet.  Normal - nothing to write.
        print("NAR_OFFICIAL_FETCH_NO_RACES", date)
        return 0
    out_path = out_root / date / "horselist.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(material, ensure_ascii=False, sort_keys=True),
        encoding="utf-8")
    cov = material["coverage"]
    print("NAR_OFFICIAL_FETCH_WRITTEN", date, "races", cov["races"],
          "horses", cov["horses"], "withWeight",
          cov["horsesWithWeight"], "->", out_path)
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", default=None,
                   help="material date YYYY-MM-DD (default: today JST)")
    p.add_argument("--out-dir", default=None,
                   help="materials root (default: "
                        "<repo>/rewrite/data/nar_official)")
    args = p.parse_args()

    date = args.date or datetime.now(_JST).strftime("%Y-%m-%d")
    if args.out_dir:
        out_root = Path(args.out_dir)
    else:
        out_root = (Path(__file__).resolve().parent.parent
                    / "rewrite" / "data" / "nar_official")
    try:
        return run(date, out_root)
    except Exception as exc:  # last-resort fail-soft
        print("NAR_OFFICIAL_FETCH_ERROR", repr(exc))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
