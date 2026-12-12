"""Keibabook training material reaches the packs (2026-12-13).

The keibabook lane stores the JRA training report as
``rewrite/data/kb_forward/<date>/training.json``, keyed by the
pack race id itself, and the original model reads the file
directly — but no lane carried the material into the static
packs, so the app never saw the final-work arrow, the training
summary or the stable talk.  ``attach_training`` grafts them
onto the assembled detail's horses at pack build time, keyed by
race id + horse number with a name check on the training row.
Nothing is invented: horses without material stay without, and
NAR races (empty rows in the file by construction) are never
attached.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import arvexq_static_api_build as build_mod


def setUpModule():
    os.environ["ARVEXQ_PUBLISH_TRAINING"] = "1"


def tearDownModule():
    os.environ.pop("ARVEXQ_PUBLISH_TRAINING", None)


DATE = "2026-12-06"
RID = "jra-2026-12-06-中山-01"


def _material(races):
    return {"date": DATE, "races": races}


def _box():
    return {
        "kbId": "202606050201",
        "horses": {
            "1": {"name": "Alpha", "arrow": "↗",
                  "summary": "一息入れ立て直す", "rows": []},
            "2": {"name": "Bravo", "arrow": "→",
                  "summary": "", "rows": []},
        },
        "card": {
            "1": {"danwa": "○【山田師】稽古は動いています。"},
            "3": {"danwa": "【佐藤師】様子見です。"},
        },
    }


def _detail(rid=RID, circuit="中央"):
    return {
        "id": rid, "circuit": circuit,
        "horses": [{"horseNumber": 1, "name": "Alpha"},
                   {"horseNumber": 2, "name": "Bravo"},
                   {"horseNumber": 3, "name": "Charlie"}],
    }


class AttachTrainingTest(TestCase):
    def _setup(self, material):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        out_dir = root / "arvexq" / "ui" / "static" / "api-static"
        out_dir.mkdir(parents=True)
        if material is not None:
            mat = (root / "rewrite" / "data" / "kb_forward" / DATE
                   / "training.json")
            mat.parent.mkdir(parents=True)
            mat.write_text(json.dumps(material, ensure_ascii=False),
                           encoding="utf-8")
        return root, out_dir

    def _model(self, detail):
        model = build_mod.DayModel(DATE)
        model.details[detail["id"]] = detail
        return model

    def test_attaches_arrow_summary_and_danwa(self):
        _, out_dir = self._setup(_material({RID: _box()}))
        detail = _detail()
        report = build_mod.attach_training(self._model(detail), out_dir)
        self.assertEqual(report, {"races": 1, "horses": 3})
        self.assertEqual(
            detail["horses"][0]["training"],
            {"arrow": "↗", "summary": "一息入れ立て直す",
             "danwa": "○【山田師】稽古は動いています。",
             "source": "keibabook"})
        # An empty summary is dropped; the arrow alone still grafts.
        self.assertEqual(detail["horses"][1]["training"],
                         {"arrow": "→", "source": "keibabook"})
        # A card-only horse receives the stable talk alone.
        self.assertEqual(detail["horses"][2]["training"],
                         {"danwa": "【佐藤師】様子見です。",
                          "source": "keibabook"})
        self.assertEqual(detail["trainingHorses"], 3)

    def test_uncollected_race_attaches_nothing(self):
        _, out_dir = self._setup(_material({}))
        detail = _detail()
        report = build_mod.attach_training(self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("training", detail["horses"][0])
        self.assertNotIn("trainingHorses", detail)

    def test_nar_detail_is_never_attached(self):
        nar_rid = "nar-2026-12-06-佐賀-01"
        _, out_dir = self._setup(_material({nar_rid: _box()}))
        detail = _detail(rid=nar_rid, circuit="地方")
        report = build_mod.attach_training(self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("training", detail["horses"][0])

    def test_name_mismatch_skips_only_that_horse(self):
        _, out_dir = self._setup(_material({RID: _box()}))
        detail = _detail()
        detail["horses"][0]["name"] = "Different"
        report = build_mod.attach_training(self._model(detail), out_dir)
        self.assertEqual(report, {"races": 1, "horses": 2})
        self.assertNotIn("training", detail["horses"][0])
        self.assertIn("training", detail["horses"][1])

    def test_missing_material_is_a_noop(self):
        _, out_dir = self._setup(None)
        detail = _detail()
        report = build_mod.attach_training(self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("training", detail["horses"][0])

    def test_graft_is_on_by_default_without_env(self):
        _, out_dir = self._setup(_material({RID: _box()}))
        detail = _detail()
        saved = os.environ.pop("ARVEXQ_PUBLISH_TRAINING", None)
        try:
            report = build_mod.attach_training(
                self._model(detail), out_dir)
        finally:
            if saved is not None:
                os.environ["ARVEXQ_PUBLISH_TRAINING"] = saved
        self.assertEqual(report, {"races": 1, "horses": 3})
        self.assertIn("training", detail["horses"][0])

    def test_kill_switch_strips_and_grafts_nothing(self):
        _, out_dir = self._setup(_material({RID: _box()}))
        detail = _detail()
        detail["horses"][0]["training"] = {
            "arrow": "↗", "source": "keibabook"}
        saved = os.environ.get("ARVEXQ_PUBLISH_TRAINING")
        os.environ["ARVEXQ_PUBLISH_TRAINING"] = "0"
        try:
            report = build_mod.attach_training(
                self._model(detail), out_dir)
        finally:
            if saved is None:
                os.environ.pop("ARVEXQ_PUBLISH_TRAINING", None)
            else:
                os.environ["ARVEXQ_PUBLISH_TRAINING"] = saved
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("training", detail["horses"][0])
        self.assertNotIn("training", detail["horses"][1])
