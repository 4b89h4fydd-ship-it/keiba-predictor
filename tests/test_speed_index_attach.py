"""Speed index reaches the packs (2026-12-13).

The day-ahead collection lane stores each JRA race's netkeiba
speed index table as ``rewrite/data/nk_forward/<date>/jra/
speed-index.json``, and the materials build already folds the
values into the original model's features — but no lane carried
them into the static packs, so the app never saw the numbers.
``attach_speed_index`` grafts the values onto the assembled
detail's horses at pack build time, keyed by netkeiba race id +
horse number with a name check.  Nothing is invented: a row
whose values are all empty, unpublished races and all NAR
races stay index-less.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import arvexq_static_api_build as build_mod


def setUpModule():
    os.environ["ARVEXQ_PUBLISH_SPEED_INDEX"] = "1"


def tearDownModule():
    os.environ.pop("ARVEXQ_PUBLISH_SPEED_INDEX", None)


DATE = "2026-12-06"
NK_ID = "202606050201"


def _material(races: dict) -> dict:
    return {"date": DATE, "material": "speed index",
            "races": races,
            "coverage": {"races": 1}}


def _box() -> dict:
    return {"horses": {
        "1": {"name": "Alpha", "nk_best": 83, "nk_avg5": 71.5,
              "nk_dist": 83, "nk_course": None,
              "nk_recent": [70, 83, 70]},
        "2": {"name": "Bravo", "nk_best": None, "nk_avg5": None,
              "nk_dist": None, "nk_course": None,
              "nk_recent": [None, None, None]},
    }}


def _detail(rid: str = "jra-2026-12-06-中山-01", circuit: str = "中央",
            nk_id: str = NK_ID) -> dict:
    return {"id": rid, "circuit": circuit, "netkeibaRaceId": nk_id,
            "horses": [{"horseNumber": 1, "name": "Alpha"},
                       {"horseNumber": 2, "name": "Bravo"},
                       {"horseNumber": 3, "name": "Charlie"}]}


class AttachSpeedIndexTest(TestCase):
    def _setup(self, material: dict | None) -> tuple[Path, Path]:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        out_dir = root / "arvexq" / "ui" / "static" / "api-static"
        out_dir.mkdir(parents=True)
        if material is not None:
            mat = (root / "rewrite" / "data" / "nk_forward" / DATE
                   / "jra" / "speed-index.json")
            mat.parent.mkdir(parents=True)
            mat.write_text(json.dumps(material, ensure_ascii=False),
                           encoding="utf-8")
        return root, out_dir

    def _model(self, detail: dict) -> build_mod.DayModel:
        model = build_mod.DayModel(DATE)
        model.details[detail["id"]] = detail
        return model

    def test_attaches_by_horse_number(self):
        _, out_dir = self._setup(_material({NK_ID: _box()}))
        detail = _detail()
        report = build_mod.attach_speed_index(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 1, "horses": 1})
        self.assertEqual(detail["horses"][0]["speedIndex"],
                         {"nk_best": 83, "nk_avg5": 71.5,
                          "nk_dist": 83,
                          "nk_recent": [70, 83, 70],
                          "source": "netkeiba"})
        # An all-empty row grafts nothing.
        self.assertNotIn("speedIndex", detail["horses"][1])
        # A horse with no row in the material stays index-less.
        self.assertNotIn("speedIndex", detail["horses"][2])
        self.assertEqual(detail["speedIndexHorses"], 1)

    def test_uncollected_race_attaches_nothing(self):
        _, out_dir = self._setup(_material({}))
        detail = _detail()
        report = build_mod.attach_speed_index(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("speedIndex", detail["horses"][0])
        self.assertNotIn("speedIndexHorses", detail)

    def test_nar_detail_is_never_attached(self):
        _, out_dir = self._setup(_material({NK_ID: _box()}))
        detail = _detail(rid="nar-2026-12-06-佐賀-01", circuit="地方")
        report = build_mod.attach_speed_index(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("speedIndex", detail["horses"][0])

    def test_name_mismatch_skips_only_that_horse(self):
        box = _box()
        box["horses"]["2"] = {"name": "Bravo", "nk_best": 55,
                              "nk_avg5": None, "nk_dist": None,
                              "nk_course": None, "nk_recent": None}
        _, out_dir = self._setup(_material({NK_ID: box}))
        detail = _detail()
        detail["horses"][0]["name"] = "Different"
        report = build_mod.attach_speed_index(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 1, "horses": 1})
        self.assertNotIn("speedIndex", detail["horses"][0])
        self.assertIn("speedIndex", detail["horses"][1])

    def test_missing_material_is_a_noop(self):
        _, out_dir = self._setup(None)
        detail = _detail()
        report = build_mod.attach_speed_index(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("speedIndex", detail["horses"][0])

    def test_graft_is_on_by_default_without_env(self):
        _, out_dir = self._setup(_material({NK_ID: _box()}))
        detail = _detail()
        saved = os.environ.pop("ARVEXQ_PUBLISH_SPEED_INDEX", None)
        try:
            report = build_mod.attach_speed_index(
                self._model(detail), out_dir)
        finally:
            if saved is not None:
                os.environ["ARVEXQ_PUBLISH_SPEED_INDEX"] = saved
        self.assertEqual(report, {"races": 1, "horses": 1})
        self.assertIn("speedIndex", detail["horses"][0])

    def test_kill_switch_strips_and_grafts_nothing(self):
        _, out_dir = self._setup(_material({NK_ID: _box()}))
        detail = _detail()
        detail["horses"][0]["speedIndex"] = {
            "nk_best": 10, "source": "netkeiba"}
        saved = os.environ.get("ARVEXQ_PUBLISH_SPEED_INDEX")
        os.environ["ARVEXQ_PUBLISH_SPEED_INDEX"] = "0"
        try:
            report = build_mod.attach_speed_index(
                self._model(detail), out_dir)
        finally:
            if saved is None:
                os.environ.pop("ARVEXQ_PUBLISH_SPEED_INDEX", None)
            else:
                os.environ["ARVEXQ_PUBLISH_SPEED_INDEX"] = saved
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("speedIndex", detail["horses"][0])
        self.assertNotIn("speedIndex", detail["horses"][1])
