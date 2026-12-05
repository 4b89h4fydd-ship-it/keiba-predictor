"""Field-composition scenario model (pace-scenario-model-v2).

v1 (2026-12-05) fitted one dirt correction on a NAR-heavy corpus;
it measurably hurt JRA, whose measured frequencies were themselves
mostly the NAR surface pool (the standing history held 92 JRA
rows) and whose turf races had no par table, hence no labels or
frequencies at all. v2 is segmented: nar-dirt keeps the v1
parameters and mixed-surface profiles verbatim, jra-dirt and
jra-turf carry their own fits on surface-split profiles, and
profiles with no fitted segment (NAR turf above all) are never
corrected. These tests pin the mechanics — feature extraction,
segment routing, the guards that leave the measured frequency
untouched, and the provenance stamping — not the fitted values
themselves (those live in the frozen parameter file and are
graded by the forward registration).
"""
import json
import unittest
from pathlib import Path

from rewrite.analysis.pace_scenario_model import (
    MODEL_VERSION, adjust_probabilities, adjust_scenario_frequency,
    field_features, load_model_params, segment_key, segment_params)
from rewrite.data.normalize import normalize_race
from rewrite.test_analysis import CLOSER_RUNS, FRONT_RUNS, MID_RUNS, SUMMARY, horse

PARAMS_PATH = (Path(__file__).resolve().parent / "data"
               / "pace_scenario_model.json")
FREQUENCY = {"slow": 0.30, "normal": 0.45, "fast": 0.25,
             "sample": 40, "scope": "track-surface",
             "labelVersion": "pace-label-v2"}


def run_on(surface, date, corners, finish, behind=0.5):
    """A past-run record on an arbitrary surface (test_analysis.run
    is dirt-only)."""
    return {
        "date": date, "track": "東京", "distance": 1600, "surface": surface,
        "finish": finish, "fieldSize": 10, "cornerPositions": corners,
        "marginText": "", "timeSeconds": 98.0, "jockey": "騎手",
        "condition": "良", "weather": "晴", "timeBehindWinner": behind,
        "marginSeconds": behind, "carriedWeight": 56.0,
    }


def front_runs_on(surface):
    return [run_on(surface, "2026-10-01", [1, 1, 1, 1], 2),
            run_on(surface, "2026-09-01", [2, 1, 1, 1], 3)]


def closer_runs_on(surface):
    return [run_on(surface, "2026-10-01", [9, 8, 5, 3], 1, 0.0),
            run_on(surface, "2026-09-01", [10, 9, 6, 3], 2, 0.2)]


def race_with(horses, **summary_overrides):
    summary = dict(SUMMARY)
    summary.update(summary_overrides)
    return normalize_race(summary, {"horses": horses}, "test://x")


def front_field(n_front=4, n_mid=2, n_closer=2):
    horses = []
    number = 1
    for _ in range(n_front):
        horses.append(horse(number, FRONT_RUNS))
        number += 1
    for _ in range(n_mid):
        horses.append(horse(number, MID_RUNS))
        number += 1
    for _ in range(n_closer):
        horses.append(horse(number, CLOSER_RUNS))
        number += 1
    return race_with(horses)


def field_on(surface, n_front=4, n_closer=4):
    horses = []
    number = 1
    for _ in range(n_front):
        horses.append(horse(number, front_runs_on(surface)))
        number += 1
    for _ in range(n_closer):
        horses.append(horse(number, closer_runs_on(surface)))
        number += 1
    return horses


JRA_TURF = {"circuit": "中央", "track": "東京", "surface": "芝",
            "distance": 2000, "race_id": "jra-2026-10-28-東京-99",
            "title": "テスト芝"}
JRA_DIRT = {"circuit": "中央", "track": "中山", "surface": "ダート",
            "distance": 1800, "race_id": "jra-2026-10-28-中山-99",
            "title": "テストダート"}
NAR_TURF = {"circuit": "地方", "track": "盛岡", "surface": "芝",
            "distance": 1600, "race_id": "nar-2026-10-28-盛岡-99",
            "title": "テスト地方芝"}


class ParamsTests(unittest.TestCase):
    def test_shipped_params_load(self):
        params = load_model_params(PARAMS_PATH)
        self.assertIsNotNone(params)
        self.assertEqual(params["version"], MODEL_VERSION)
        self.assertEqual(params["labelVersion"], "pace-label-v2")
        for key in ("nar-dirt", "jra-dirt", "jra-turf"):
            self.assertIn(key, params["segments"])
            block = params["segments"][key]
            for name in block["features"]:
                self.assertIn(name, block["coefficients"])
                self.assertIn(name, block["standardization"])

    def test_nar_dirt_block_is_the_v1_fit(self):
        # The v2 study's hard constraint: NAR behaviour must not
        # change. The nar-dirt block is the v1 parameter set,
        # pinned here so an accidental refit cannot slip in.
        params = load_model_params(PARAMS_PATH)
        block = params["segments"]["nar-dirt"]
        self.assertEqual(block["strength"], 0.71)
        self.assertEqual(block["profileMode"], "mixed")
        self.assertAlmostEqual(
            block["coefficients"]["n_front"]["slow"], 0.2104)
        self.assertAlmostEqual(
            block["coefficients"]["top3_sum"]["fast"], 0.4831)
        self.assertAlmostEqual(
            block["standardization"]["field_size"]["mu"],
            10.94647280560043)

    def test_missing_params_are_none(self):
        self.assertIsNone(load_model_params(
            PARAMS_PATH.parent / "no-such-file.json"))


class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.params = load_model_params(PARAMS_PATH)

    def test_front_field_features(self):
        feats = field_features(front_field(), self.params)
        self.assertIsNotNone(feats)
        self.assertEqual(feats["field_size"], 8)
        # The four FRONT_RUNS horses profile as front types.
        self.assertEqual(feats["n_front"], 4)
        self.assertAlmostEqual(feats["front_share"], 0.5)
        self.assertGreater(feats["max_f"], 0.8)

    def test_unprofiled_field_has_no_features(self):
        race = race_with([horse(i, []) for i in range(1, 7)])
        self.assertIsNone(field_features(race, self.params))


class SegmentTests(unittest.TestCase):
    def setUp(self):
        self.params = load_model_params(PARAMS_PATH)

    def test_segment_routing(self):
        self.assertEqual(
            segment_key(race_with(field_on("ダート"))), "nar-dirt")
        self.assertEqual(
            segment_key(race_with(field_on("芝"), **JRA_TURF)), "jra-turf")
        self.assertEqual(
            segment_key(race_with(field_on("ダート"), **JRA_DIRT)),
            "jra-dirt")
        self.assertIsNone(
            segment_key(race_with(field_on("芝"), **NAR_TURF)))

    def test_jra_turf_field_is_corrected_and_stamped(self):
        race = race_with(field_on("芝"), **JRA_TURF)
        adjusted = adjust_scenario_frequency(
            dict(FREQUENCY), race, self.params)
        self.assertEqual(adjusted["modelVersion"], MODEL_VERSION)
        self.assertEqual(adjusted["modelStrength"],
                         self.params["segments"]["jra-turf"]["strength"])
        total = adjusted["slow"] + adjusted["normal"] + adjusted["fast"]
        self.assertAlmostEqual(total, 1.0, places=3)

    def test_surface_split_ignores_other_surface_runs(self):
        # A JRA dirt race whose field has only turf past runs: the
        # split profile cannot verify same-surface front strength,
        # so nobody is profiled and the frequency stands alone.
        race = race_with(field_on("芝"), **JRA_DIRT)
        self.assertIsNone(field_features(race, self.params))
        adjusted = adjust_scenario_frequency(
            dict(FREQUENCY), race, self.params)
        self.assertEqual(adjusted, FREQUENCY)
        # The same turf-only field in a NAR dirt race still profiles
        # (nar-dirt keeps v1's mixed-surface profiles).
        nar_race = race_with(field_on("芝"))
        self.assertIsNotNone(field_features(nar_race, self.params))

    def test_nar_turf_is_never_corrected(self):
        race = race_with(field_on("芝"), **NAR_TURF)
        adjusted = adjust_scenario_frequency(
            dict(FREQUENCY), race, self.params)
        self.assertEqual(adjusted, FREQUENCY)
        self.assertNotIn("modelVersion", adjusted)


class AdjustmentTests(unittest.TestCase):
    def setUp(self):
        self.params = load_model_params(PARAMS_PATH)

    def test_adjustment_stamps_model_and_keeps_provenance(self):
        adjusted = adjust_scenario_frequency(
            dict(FREQUENCY), front_field(), self.params)
        self.assertEqual(adjusted["modelVersion"], MODEL_VERSION)
        self.assertEqual(adjusted["sample"], 40)
        self.assertEqual(adjusted["scope"], "track-surface")
        self.assertEqual(adjusted["labelVersion"], "pace-label-v2")
        total = adjusted["slow"] + adjusted["normal"] + adjusted["fast"]
        self.assertAlmostEqual(total, 1.0, places=3)

    def test_label_version_mismatch_is_untouched(self):
        other = dict(FREQUENCY, labelVersion="pace-label-v1")
        adjusted = adjust_scenario_frequency(
            other, front_field(), self.params)
        self.assertEqual(adjusted, other)
        self.assertNotIn("modelVersion", adjusted)

    def test_no_params_is_untouched(self):
        adjusted = adjust_scenario_frequency(
            dict(FREQUENCY), front_field(), None)
        self.assertEqual(adjusted, FREQUENCY)

    def test_unprofiled_field_is_untouched(self):
        race = race_with([horse(i, []) for i in range(1, 7)])
        adjusted = adjust_scenario_frequency(
            dict(FREQUENCY), race, self.params)
        self.assertEqual(adjusted, FREQUENCY)

    def test_zero_strength_returns_floored_prior(self):
        block = json.loads(json.dumps(
            segment_params(front_field(), self.params)))
        block["strength"] = 0.0
        out = adjust_probabilities(FREQUENCY, {
            "n_front": 4, "front_share": 0.5, "field_size": 8,
            "max_f": 0.9, "f2": 0.85, "gap12": 0.05,
            "top3_sum": 2.5, "sd_f": 0.18}, block)
        for name in ("slow", "normal", "fast"):
            self.assertAlmostEqual(out[name], FREQUENCY[name], places=3)

    def test_front_loaded_field_tilts_with_fitted_signs(self):
        # With the shipped nar-dirt coefficients, a field whose front
        # strength is concentrated in a strong top three must not
        # come out identical to a field of closers: the correction
        # is real, and its direction is whatever the out-of-sample
        # fit says.
        front = adjust_scenario_frequency(
            dict(FREQUENCY), front_field(n_front=6, n_mid=1, n_closer=1),
            self.params)
        closer = adjust_scenario_frequency(
            dict(FREQUENCY), front_field(n_front=0, n_mid=2, n_closer=6),
            self.params)
        self.assertNotEqual(
            (front["slow"], front["normal"], front["fast"]),
            (closer["slow"], closer["normal"], closer["fast"]))


if __name__ == "__main__":
    unittest.main()
