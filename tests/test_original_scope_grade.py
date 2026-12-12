"""grade_of: the pack's collected raceGrade is the source of truth.

The collector reads netkeiba's own grade notation off the
race-card page title and the static build grafts it onto the pack
as raceGrade.  grade_of must prefer it — abbreviated titles like
「阪神JF」「カペラS」 carry no grade marker, so the title-based
fallback alone misses them (2026-12-13: both races' scope entries
were win5-only, grade null).  The fallback stays for packs built
before the grade was collected, and a raceGrade outside the
strict collected form is ignored, never trusted.
"""
from unittest import TestCase

from scripts import arvexq_original_scope as sc


class GradeOfRaceGradeTest(TestCase):
    def test_race_grade_wins_for_abbreviated_titles(self):
        self.assertEqual(
            sc.grade_of({"title": "阪神JF", "raceGrade": "G1"}), "G1")
        self.assertEqual(
            sc.grade_of({"title": "カペラS", "raceGrade": "G3"}), "G3")
        self.assertEqual(
            sc.grade_of({"title": "中日新聞杯", "raceGrade": "G3"}),
            "G3")
        self.assertEqual(
            sc.grade_of({"title": "クイーン賞", "raceGrade": "Jpn3"}),
            "Jpn3")

    def test_abbreviated_title_without_race_grade_still_misses(self):
        # Documents the pre-fix gap the collected grade closes.
        self.assertIsNone(sc.grade_of({"title": "阪神JF"}))
        self.assertIsNone(sc.grade_of({"title": "カペラS"}))

    def test_non_strict_race_grade_is_ignored(self):
        self.assertIsNone(
            sc.grade_of({"title": "知立S", "raceGrade": "OP"}))
        self.assertEqual(
            sc.grade_of({"title": "有馬記念(G1)", "raceGrade": "G9"}),
            "G1")

    def test_title_fallback_unchanged(self):
        self.assertEqual(sc.grade_of({"title": "有馬記念(G1)"}), "G1")
        self.assertIsNone(sc.grade_of({"title": "甲東特別"}))
        self.assertIsNone(
            sc.grade_of({"title": "甲東特別", "raceGrade": None}))
