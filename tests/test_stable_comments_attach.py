"""Stable comments reach the packs (2026-12-06).

The day-ahead collection lane has always stored each JRA race's
stable (camp) comments — netkeiba's per-race comment page — as
``rewrite/data/nk_forward/<date>/jra/stable-comments.json``, but no
lane carried them into the static packs, so the app and the
per-horse diagnosis never saw them (the 2026-12-06 diagnosis ran
with comments absent).  ``attach_stable_comments`` grafts the text
onto the assembled detail's horses at pack build time, keyed by
netkeiba race id + horse number with a name check.  Nothing is
invented: unpublished races and all NAR races stay comment-less.
"""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import arvexq_static_api_build as build_mod

import os


def setUpModule():
    # 2026-12-09: the graft was off in production (netkeiba's premium
    # text must not reach the public packs); these tests kept the
    # mechanics.  2026-12-13 (owner): the graft is on by default
    # again; the env now only serves as the kill switch (=0 / off).
    os.environ["ARVEXQ_PUBLISH_STABLE_COMMENTS"] = "1"


def tearDownModule():
    os.environ.pop("ARVEXQ_PUBLISH_STABLE_COMMENTS", None)

DATE = "2026-12-06"
NK_ID = "202606050201"


def _material(races: dict) -> dict:
    return {"date": DATE, "material": "stable_comments",
            "source": "race.sp.netkeiba.com/?pid=comment "
                      "(signed-in direct fetch)",
            "races": races,
            "coverage": {"racesChecked": 1, "racesPublished": 1,
                         "horses": 2, "failedRaces": 0}}


def _published_box() -> dict:
    return {"published": True, "horses": {
        "1": {"comment": "坂路で水準の時計で動けた。差はないはず。",
              "name": "Alpha"},
        "2": {"comment": "動けるようになってきた。", "name": "Bravo"},
    }}


def _detail(rid: str = "jra-2026-12-06-中山-01", circuit: str = "中央",
            nk_id: str = NK_ID) -> dict:
    return {"id": rid, "circuit": circuit, "netkeibaRaceId": nk_id,
            "horses": [{"horseNumber": 1, "name": "Alpha"},
                       {"horseNumber": 2, "name": "Bravo"},
                       {"horseNumber": 3, "name": "Charlie"}]}


class AttachStableCommentsTest(TestCase):
    def _setup(self, material: dict | None) -> tuple[Path, Path]:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        out_dir = root / "arvexq" / "ui" / "static" / "api-static"
        out_dir.mkdir(parents=True)
        if material is not None:
            mat = (root / "rewrite" / "data" / "nk_forward" / DATE
                   / "jra" / "stable-comments.json")
            mat.parent.mkdir(parents=True)
            mat.write_text(json.dumps(material, ensure_ascii=False),
                           encoding="utf-8")
        return root, out_dir

    def _model(self, detail: dict) -> build_mod.DayModel:
        model = build_mod.DayModel(DATE)
        model.details[detail["id"]] = detail
        return model

    def test_attaches_by_horse_number(self):
        _, out_dir = self._setup(_material({NK_ID: _published_box()}))
        detail = _detail()
        report = build_mod.attach_stable_comments(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 1, "horses": 2})
        self.assertEqual(detail["horses"][0]["stableComment"],
                         {"text": "坂路で水準の時計で動けた。差はないはず。",
                          "source": "netkeiba"})
        self.assertEqual(detail["horses"][1]["stableComment"]["text"],
                         "動けるようになってきた。")
        # A horse with no comment in the material stays comment-less.
        self.assertNotIn("stableComment", detail["horses"][2])
        self.assertEqual(detail["stableCommentHorses"], 2)

    def test_unpublished_race_attaches_nothing(self):
        box = {"published": False, "horses": {}}
        _, out_dir = self._setup(_material({NK_ID: box}))
        detail = _detail()
        report = build_mod.attach_stable_comments(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("stableComment", detail["horses"][0])
        self.assertNotIn("stableCommentHorses", detail)

    def test_nar_detail_is_never_attached(self):
        _, out_dir = self._setup(_material({NK_ID: _published_box()}))
        detail = _detail(rid="nar-2026-12-06-佐賀-01", circuit="地方")
        report = build_mod.attach_stable_comments(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("stableComment", detail["horses"][0])

    def test_name_mismatch_skips_only_that_horse(self):
        _, out_dir = self._setup(_material({NK_ID: _published_box()}))
        detail = _detail()
        detail["horses"][0]["name"] = "Different"
        report = build_mod.attach_stable_comments(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 1, "horses": 1})
        self.assertNotIn("stableComment", detail["horses"][0])
        self.assertIn("stableComment", detail["horses"][1])

    def test_missing_material_is_a_noop(self):
        _, out_dir = self._setup(None)
        detail = _detail()
        report = build_mod.attach_stable_comments(
            self._model(detail), out_dir)
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("stableComment", detail["horses"][0])

    def test_graft_is_on_by_default_without_env(self):
        # 2026-12-13 (owner): no env set must still graft — the
        # collected comments are reading material for the packs.
        _, out_dir = self._setup(_material({NK_ID: _published_box()}))
        detail = _detail()
        saved = os.environ.pop("ARVEXQ_PUBLISH_STABLE_COMMENTS", None)
        try:
            report = build_mod.attach_stable_comments(
                self._model(detail), out_dir)
        finally:
            if saved is not None:
                os.environ["ARVEXQ_PUBLISH_STABLE_COMMENTS"] = saved
        self.assertEqual(report, {"races": 1, "horses": 2})
        self.assertIn("stableComment", detail["horses"][0])

    def test_kill_switch_strips_and_grafts_nothing(self):
        # ARVEXQ_PUBLISH_STABLE_COMMENTS=0: a comment already on a
        # detail is removed and nothing new is grafted.
        _, out_dir = self._setup(_material({NK_ID: _published_box()}))
        detail = _detail()
        detail["horses"][0]["stableComment"] = {
            "text": "古いコメント", "source": "netkeiba"}
        saved = os.environ.get("ARVEXQ_PUBLISH_STABLE_COMMENTS")
        os.environ["ARVEXQ_PUBLISH_STABLE_COMMENTS"] = "0"
        try:
            report = build_mod.attach_stable_comments(
                self._model(detail), out_dir)
        finally:
            if saved is None:
                os.environ.pop("ARVEXQ_PUBLISH_STABLE_COMMENTS", None)
            else:
                os.environ["ARVEXQ_PUBLISH_STABLE_COMMENTS"] = saved
        self.assertEqual(report, {"races": 0, "horses": 0})
        self.assertNotIn("stableComment", detail["horses"][0])
        self.assertNotIn("stableComment", detail["horses"][1])
