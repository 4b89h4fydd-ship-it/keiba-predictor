"""Race grade reaches the packs (2026-12-13).

The collector reads netkeiba's own grade notation off the
race-card page title (「阪神ＪＦ(G1) 出馬表 | …」) and stores it
as ``grade`` on the race-details material, but no lane carried it
into the static packs, so the scope builder and the posting lane
kept guessing the graded category from abbreviated titles and
missed races like 阪神JF / カペラS (their scope categories were
win5-only, grade null).  ``attach_race_grade`` grafts the
collected grade onto the assembled detail and day row as
``raceGrade`` — and owns the field: a race whose material has no
grade loses any raceGrade an upstream lane happened to carry
(historically unreliable: ordinary JRA specials carried "G1").
Nothing is inferred from the title here.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import arvexq_static_api_build as build_mod

DATE = "2026-12-13"
RID = "jra-2026-12-13-阪神-11"


def _detail(rid: str = RID, **kw) -> dict:
    d = {"id": rid, "circuit": "中央", "track": "阪神",
         "raceNumber": 11, "title": "阪神JF", "horses": []}
    d.update(kw)
    return d


def _row(rid: str = RID, **kw) -> dict:
    r = {"id": rid, "date": DATE, "circuit": "中央", "track": "阪神",
         "raceNumber": 11, "title": "阪神JF"}
    r.update(kw)
    return r


class AttachRaceGradeTest(TestCase):
    def setUp(self):
        os.environ.pop("ARVEXQ_PUBLISH_RACE_GRADE", None)

    def tearDown(self):
        os.environ.pop("ARVEXQ_PUBLISH_RACE_GRADE", None)

    def _setup(self, materials: dict | None) -> tuple[Path, Path]:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        out_dir = root / "arvexq" / "ui" / "static" / "api-static"
        out_dir.mkdir(parents=True)
        if materials is not None:
            det_dir = (root / "rewrite" / "data" / "nk_forward" / DATE
                       / "race-details")
            det_dir.mkdir(parents=True)
            for rid, payload in materials.items():
                (det_dir / f"{rid}.json").write_text(
                    json.dumps(payload, ensure_ascii=False),
                    encoding="utf-8")
        return root, out_dir

    def _model(self, detail: dict, row: dict) -> build_mod.DayModel:
        model = build_mod.DayModel(DATE)
        model.details[detail["id"]] = detail
        model.summaries[row["id"]] = row
        return model

    def test_grade_grafted_onto_detail_and_day_row(self):
        _, out_dir = self._setup({RID: {
            "summary": {"id": RID, "title": "阪神JF", "grade": "G1"},
            "detail": {"id": RID, "title": "阪神JF", "grade": "G1"}}})
        model = self._model(_detail(), _row())
        report = build_mod.attach_race_grade(model, out_dir)
        self.assertEqual(report["races"], 1)
        self.assertEqual(model.details[RID]["raceGrade"], "G1")
        self.assertEqual(model.summaries[RID]["raceGrade"], "G1")

    def test_grade_read_from_detail_block_when_summary_lacks_it(self):
        _, out_dir = self._setup({RID: {
            "summary": {"id": RID, "title": "カペラS"},
            "detail": {"id": RID, "title": "カペラS", "grade": "G3"}}})
        model = self._model(_detail(), _row())
        build_mod.attach_race_grade(model, out_dir)
        self.assertEqual(model.details[RID]["raceGrade"], "G3")

    def test_no_grade_in_material_strips_upstream_value(self):
        _, out_dir = self._setup({RID: {
            "summary": {"id": RID, "title": "甲東特別", "grade": None},
            "detail": {"id": RID, "title": "甲東特別"}}})
        model = self._model(_detail(raceGrade="G1"),
                            _row(raceGrade="G1"))
        report = build_mod.attach_race_grade(model, out_dir)
        self.assertEqual(report["races"], 0)
        self.assertNotIn("raceGrade", model.details[RID])
        self.assertNotIn("raceGrade", model.summaries[RID])

    def test_missing_material_file_strips_upstream_value(self):
        _, out_dir = self._setup({})
        model = self._model(_detail(raceGrade="G1"),
                            _row(raceGrade="G1"))
        build_mod.attach_race_grade(model, out_dir)
        self.assertNotIn("raceGrade", model.details[RID])
        self.assertNotIn("raceGrade", model.summaries[RID])

    def test_non_strict_grade_in_material_is_not_grafted(self):
        _, out_dir = self._setup({RID: {
            "summary": {"id": RID, "grade": "OP"},
            "detail": {"id": RID, "grade": "G9"}}})
        model = self._model(_detail(), _row())
        report = build_mod.attach_race_grade(model, out_dir)
        self.assertEqual(report["races"], 0)
        self.assertNotIn("raceGrade", model.details[RID])

    def test_kill_switch_strips(self):
        os.environ["ARVEXQ_PUBLISH_RACE_GRADE"] = "0"
        _, out_dir = self._setup({RID: {
            "summary": {"id": RID, "grade": "G1"},
            "detail": {"id": RID, "grade": "G1"}}})
        model = self._model(_detail(raceGrade="G1"),
                            _row(raceGrade="G1"))
        report = build_mod.attach_race_grade(model, out_dir)
        self.assertEqual(report["races"], 0)
        self.assertNotIn("raceGrade", model.details[RID])
        self.assertNotIn("raceGrade", model.summaries[RID])
