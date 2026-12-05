"""Field-composition scenario model (pace-scenario-model-v1).

The correction fitted in the 2026-12-05 study: the measured
pace-scenario frequency is the prior, today's entrants' front
strength tilts it. These tests pin the mechanics — feature
extraction from the horses' own past runs, the guards that leave
the measured frequency untouched, and the provenance stamping —
not the fitted values themselves (those live in the frozen
parameter file and are graded by the forward registration).
"""
import json
import unittest
from pathlib import Path

from rewrite.analysis.pace_scenario_model import (
    MODEL_VERSION, adjust_probabilities, adjust_scenario_frequency,
    field_features, load_model_params)
from rewrite.data.normalize import normalize_race
from rewrite.test_analysis import CLOSER_RUNS, FRONT_RUNS, MID_RUNS, SUMMARY, horse

PARAMS_PATH = (Path(__file__).resolve().parent / "data"
               / "pace_scenario_model.json")
FREQUENCY = {"slow": 0.30, "normal": 0.45, "fast": 0.25,
             "sample": 40, "scope": "track-surface",
             "labelVersion": "pace-label-v2"}


def race_with(horses):
    return normalize_race(SUMMARY, {"horses": horses}, "test://x")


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


class ParamsTests(unittest.TestCase):
    def test_shipped_params_load(self):
        params = load_model_params(PARAMS_PATH)
        self.assertIsNotNone(params)
        self.assertEqual(params["version"], MODEL_VERSION)
        self.assertEqual(params["labelVersion"], "pace-label-v2")
        for name in params["features"]:
            self.assertIn(name, params["coefficients"])
            self.assertIn(name, params["standardization"])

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
        params = json.loads(json.dumps(self.params))
        params["strength"] = 0.0
        out = adjust_probabilities(FREQUENCY, {
            "n_front": 4, "front_share": 0.5, "field_size": 8,
            "max_f": 0.9, "f2": 0.85, "gap12": 0.05,
            "top3_sum": 2.5, "sd_f": 0.18}, params)
        for name in ("slow", "normal", "fast"):
            self.assertAlmostEqual(out[name], FREQUENCY[name], places=3)

    def test_front_loaded_field_tilts_with_fitted_signs(self):
        # With the shipped coefficients, a field whose front strength
        # is concentrated in a strong top three must not come out
        # identical to a field of closers: the correction is real,
        # and its direction is whatever the out-of-sample fit says.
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
