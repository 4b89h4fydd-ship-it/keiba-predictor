"""NAR official material reaches the packs (2026-12-13).

The keiba.go.jp data download carries per-horse material for
local racing the netkeiba collection never had — pre-race
body weight and change, the horse's own course / distance /
left / right records and best time — converted by
``arvexq_nar_official_materials_build`` into
``rewrite/data/nar_official/<date>/horselist.json``.
``attach_nar_official`` grafts the values onto the assembled
NAR detail's horses at pack build time, keyed by track + race
number + horse number, with a name check and an age check
(the CSV has no horse id, so identity must be certain).
Nothing is invented: races and horses the CSV does not cover,
all JRA races and banei stay material-less.  Display material
only — never a forecast input.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import arvexq_static_api_build as build_mod


def setUpModule():
    os.environ["ARVEXQ_PUBLISH_NAR_OFFICIAL"] = "1"


def tearDownModule():
    os.environ.pop("ARVEXQ_PUBLISH_NAR_OFFICIAL", None)


DATE = "2026-12-06"


def _material(races: dict) -> dict:
    return {"date": DATE, "material": "nar official horselist",
            "source": "keiba.go.jp", "races": races,
            "coverage": {"races": len(races)}}


def _box() -> dict:
    return {"track": "佐賀", "raceNumber": 1, "horses": {
        "1": {"name": "Alpha", "birthDate": "2024-03-15", "age": 2,
              "bodyWeight": 460, "bodyWeightChange": 4,
              "courseRecord": "1-0-1-2", "distanceRecord": "0-0-1-1",
              "leftRecord": "", "rightRecord": "1-0-1-2",
              "bestTime": "1:30.1", "bestTimeGood": "良1:30.1"},
        "2": {"name": "Bravo", "birthDate": "2023-05-01", "age": 3},
        "3": {"name": "Charlie", "birthDate": "2024-04-01", "age": 3,
              "bodyWeight": 480, "courseRecord": "0-1-0-3"},
    }}


def _detail(rid: str = "nar-2026-12-06-佐賀-01",
            circuit: str = "地方", track: str = "佐賀",
            race_no: int = 1) -> dict:
    return {"id": rid, "circuit": circuit, "track": track,
            "raceNumber": race_no,
            "horses": [{"horseNumber": 1, "name": "Alpha", "age": 2},
                       {"horseNumber": 2, "name": "Bravo", "age": 3},
                       {"horseNumber": 3, "name": "Charlie",
                        "age": 2}]}


class AttachNarOfficialTest(TestCase):
    def _setup(self, material: dict | None) -> tuple[Path, Path]:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        out_dir = root / "arvexq" / "ui" / "static" / "api-static"
        out_dir.mkdir(parents=True)
        if material is not None:
            mat = (root / "rewrite" / "data" / "nar_official" / DATE
                   / "horselist.json")
            mat.parent.mkdir(parents=True)
            mat.write_text(json.dumps(material, ensure_ascii=False),
                           encoding="utf-8")
        return root, out_dir

    def _model(self, detail: dict) -> build_mod.DayModel:
        model = build_mod.DayModel(DATE)
        model.details[detail["id"]] = detail
        return model

    def test_attaches_by_race_and_horse_number(self):
        _, out_dir = self._setup(_material({"佐賀|1": _box()}))
        detail = _detail()
        report = build_mod.attach_nar_official(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 1, "horses": 1})
        self.assertEqual(detail["horses"][0]["narOfficial"], {
            "bodyWeight": 460, "bodyWeightChange": 4,
            "courseRecord": "1-0-1-2", "distanceRecord": "0-0-1-1",
            "rightRecord": "1-0-1-2", "bestTime": "1:30.1",
            "bestTimeGood": "良1:30.1", "birthDate": "2024-03-15",
            "source": "keiba.go.jp"})
        # A row carrying no material value grafts nothing.
        self.assertNotIn("narOfficial", detail["horses"][1])
        self.assertEqual(detail["narOfficialHorses"], 1)

    def test_age_mismatch_skips_same_name_horse(self):
        _, out_dir = self._setup(_material({"佐賀|1": _box()}))
        detail = _detail()
        # Charlie's roster age (2) disagrees with the CSV row (3):
        # same name, not certainly the same horse — no graft.
        report = build_mod.attach_nar_official(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 1, "horses": 1})
        self.assertNotIn("narOfficial", detail["horses"][2])

    def test_name_mismatch_skips_only_that_horse(self):
        _, out_dir = self._setup(_material({"佐賀|1": _box()}))
        detail = _detail()
        detail["horses"][0]["name"] = "Different"
        report = build_mod.attach_nar_official(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("narOfficial", detail["horses"][0])

    def test_jra_detail_is_never_attached(self):
        _, out_dir = self._setup(_material({"佐賀|1": _box()}))
        detail = _detail(rid="jra-2026-12-06-中山-01", circuit="中央",
                         track="中山")
        report = build_mod.attach_nar_official(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("narOfficial", detail["horses"][0])

    def test_banei_detail_is_never_attached(self):
        box = {"track": "帯広ば", "raceNumber": 1,
               "horses": _box()["horses"]}
        _, out_dir = self._setup(_material({"帯広ば|1": box}))
        detail = _detail(rid="nar-2026-12-06-帯広-01", track="帯広ば")
        report = build_mod.attach_nar_official(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("narOfficial", detail["horses"][0])

    def test_uncovered_race_attaches_nothing(self):
        _, out_dir = self._setup(_material({}))
        detail = _detail()
        report = build_mod.attach_nar_official(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("narOfficialHorses", detail)

    def test_missing_material_is_a_noop(self):
        _, out_dir = self._setup(None)
        detail = _detail()
        report = build_mod.attach_nar_official(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("narOfficial", detail["horses"][0])

    def test_graft_is_on_by_default_without_env(self):
        _, out_dir = self._setup(_material({"佐賀|1": _box()}))
        detail = _detail()
        saved = os.environ.pop("ARVEXQ_PUBLISH_NAR_OFFICIAL", None)
        try:
            report = build_mod.attach_nar_official(
                self._model(detail), out_dir)
        finally:
            if saved is not None:
                os.environ["ARVEXQ_PUBLISH_NAR_OFFICIAL"] = saved
        self.assertEqual(report, {"races": 1, "horses": 1})
        self.assertIn("narOfficial", detail["horses"][0])

    def test_kill_switch_strips_and_grafts_nothing(self):
        _, out_dir = self._setup(_material({"佐賀|1": _box()}))
        detail = _detail()
        detail["horses"][0]["narOfficial"] = {
            "bodyWeight": 460, "source": "keiba.go.jp"}
        saved = os.environ.get("ARVEXQ_PUBLISH_NAR_OFFICIAL")
        os.environ["ARVEXQ_PUBLISH_NAR_OFFICIAL"] = "0"
        try:
            report = build_mod.attach_nar_official(
                self._model(detail), out_dir)
        finally:
            if saved is None:
                os.environ.pop("ARVEXQ_PUBLISH_NAR_OFFICIAL", None)
            else:
                os.environ["ARVEXQ_PUBLISH_NAR_OFFICIAL"] = saved
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("narOfficial", detail["horses"][0])
