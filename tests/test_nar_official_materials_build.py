"""keiba.go.jp horselist CSV -> NAR official material files.

``arvexq_nar_official_materials_build`` normalises the
official data-download horselist CSV (daily or monthly) into
``rewrite/data/nar_official/<date>/horselist.json`` for the
pack graft.  The CSV has no horse id, so identity evidence
(name / birth date / age) travels with the material values,
and values the CSV leaves empty (weights before publication,
records of a debut horse) stay absent — never invented.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import arvexq_nar_official_materials_build as conv

HEADER = ["競馬場", "競走年月日", "レース番号", "枠番", "帽色",
          "馬番", "馬名", "性", "齢", "毛色", "生年月日", "父馬名",
          "母馬名", "母父馬名", "騎手名", "騎手所属", "負担重量",
          "騎手成績", "調教師", "調教師所属", "馬主氏名", "生産牧場名",
          "馬体重", "馬体重増減", "全成績", "ダート左成績",
          "ダート右成績", "当競馬場成績", "うち当距離成績",
          "最高タイム", "最高タイム良馬場", "着順", "タイム", "着差",
          "上がり3F", "人気"]


def _row(**overrides) -> dict:
    row = {h: "" for h in HEADER}
    row.update({"競馬場": "佐賀", "競走年月日": "20261211",
                "レース番号": "1", "馬番": "1", "馬名": "Alpha",
                "生年月日": "20240315", "齢": "2", "馬体重": "460",
                "馬体重増減": "+4", "全成績": "1-0-1-2",
                "ダート左成績": "", "ダート右成績": "1-0-1-2",
                "当競馬場成績": "1-0-1-2", "うち当距離成績": "0-0-1-1",
                "最高タイム": "1:30.1", "最高タイム良馬場": "良1:30.1"})
    row.update(overrides)
    return row


_KEEPALIVE: list = []


def _write_csv(rows: list[dict]) -> Path:
    tmp = TemporaryDirectory()
    _KEEPALIVE.append(tmp)  # keep the directory alive for convert()
    path = Path(tmp.name) / "horselist.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(rows)
    return path


class NarOfficialMaterialsBuildTest(TestCase):
    def test_converts_rows_keyed_by_track_and_race(self):
        path = _write_csv([_row(), _row(**{
            "馬番": "2", "馬名": "Bravo", "生年月日": "20230501",
            "齢": "3", "馬体重": "", "馬体重増減": "",
            "当競馬場成績": "", "うち当距離成績": "",
            "ダート右成績": "", "最高タイム": "",
            "最高タイム良馬場": ""})])
        materials = conv.convert(path)
        self.assertEqual(sorted(materials), ["2026-12-11"])
        mat = materials["2026-12-11"]
        self.assertEqual(mat["source"], "keiba.go.jp")
        self.assertEqual(mat["coverage"],
                         {"races": 1, "horses": 2,
                          "horsesWithWeight": 1})
        box = mat["races"]["佐賀|1"]
        self.assertEqual(box["horses"]["1"], {
            "name": "Alpha", "birthDate": "2024-03-15", "age": 2,
            "bodyWeight": 460, "bodyWeightChange": 4,
            "courseRecord": "1-0-1-2", "distanceRecord": "0-0-1-1",
            "rightRecord": "1-0-1-2", "bestTime": "1:30.1",
            "bestTimeGood": "良1:30.1"})
        # Empty CSV values stay absent — never invented.
        bravo = box["horses"]["2"]
        self.assertNotIn("bodyWeight", bravo)
        self.assertNotIn("courseRecord", bravo)

    def test_groups_by_date_and_parses_signed_change(self):
        path = _write_csv([
            _row(),
            _row(**{"競走年月日": "20261212", "馬体重増減": "-6"}),
            _row(**{"競走年月日": "20261212", "馬番": "x"}),
        ])
        materials = conv.convert(path)
        self.assertEqual(sorted(materials),
                         ["2026-12-11", "2026-12-12"])
        entry = materials["2026-12-12"]["races"]["佐賀|1"]["horses"]["1"]
        self.assertEqual(entry["bodyWeightChange"], -6)
        # The row with a non-numeric horse number is skipped.
        self.assertEqual(
            materials["2026-12-12"]["coverage"]["horses"], 1)

    def test_main_writes_per_date_files(self):
        path = _write_csv([_row()])
        with TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "nar_official"
            import sys
            argv = sys.argv
            sys.argv = ["build", "--csv", str(path),
                        "--out-dir", str(out_dir)]
            try:
                self.assertEqual(conv.main(), 0)
            finally:
                sys.argv = argv
            written = out_dir / "2026-12-11" / "horselist.json"
            self.assertTrue(written.is_file())
            mat = json.loads(written.read_text(encoding="utf-8"))
            self.assertEqual(mat["date"], "2026-12-11")
