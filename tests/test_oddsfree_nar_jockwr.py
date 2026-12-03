"""oddsfree-nar-v2: the proven-debutant jockey signal (jock_wr).

The signal exists only for proven debutants — in the accumulated
training records (injected from the results archive) exactly as in
the target date's built records — and it is exempt from the serving
coverage drop, since its sparsity is the design.
"""
import json
import os
import tempfile
import unittest

from arvexq.prediction import oddsfree_nar as lane


def _record(race_id, date, field, signals, winner):
    return {"race_id": race_id, "date": date, "segment": "nar",
            "field": field, "signals": signals, "feat": {},
            "winner": winner, "top3": [winner]}


class JockWrSignalTests(unittest.TestCase):
    def test_signal_registered_and_kept(self):
        self.assertIn("jock_wr", lane.SIGNALS)
        self.assertNotIn("jock_wr", lane.NAR_DROP)
        names = lane.feature_names()
        self.assertIn("jock_wr_pct", names)
        self.assertIn("jock_wr_miss", names)

    def test_percentile_ranks_only_carriers(self):
        signals = {"1": {"jock_wr": 0.30}, "2": {"jock_wr": 0.10},
                   "3": {"jock_wr": None}, "4": {"jock_wr": None}}
        X, names = lane.build_features(
            {"signals": signals, "field": [1, 2, 3, 4], "feat": {}},
            extra_drop=tuple(k for k in lane.SIGNALS
                             if k not in lane.NAR_DROP
                             and k != "jock_wr"))
        pct = names.index("jock_wr_pct")
        miss = names.index("jock_wr_miss")
        self.assertAlmostEqual(X[1][pct], 0.75)
        self.assertAlmostEqual(X[2][pct], 0.25)
        self.assertEqual(X[3][miss], 1.0)
        self.assertEqual(X[1][miss], 0.0)

    def test_serving_drop_exempts_jock_wr(self):
        # one debutant in a 20-runner field carries the signal: 5%
        signals = {str(n): {"press_all": 1.0, "nk_avg5": 50.0,
                            "jock_wr": (0.2 if n == 1 else None),
                            "course_jockey": (0.2 if n == 1 else None)}
                   for n in range(1, 21)}
        recs = {"r1": {"field": list(range(1, 21)), "signals": signals}}
        drop = lane.serving_drop(recs)
        self.assertNotIn("jock_wr", drop)
        # a genuinely thin ordinary signal still drops
        self.assertIn("course_jockey", drop)


class JockWrInjectionTests(unittest.TestCase):
    """Training-side injection from a throwaway results archive."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = self._tmp.name
        days = {
            "2026-09-01": {"nar-2026-09-01-大井-01": [
                {"horseNumber": 1, "name": "古参", "jockey": "騎手A",
                 "finish": 1},
                {"horseNumber": 2, "name": "二番", "jockey": "騎手B",
                 "finish": 2}]},
            "2026-10-01": {"nar-2026-10-01-大井-01": [
                {"horseNumber": 1, "name": "古参", "jockey": "騎手B",
                 "finish": 2},
                {"horseNumber": 2, "name": "新顔", "jockey": "騎手A",
                 "finish": 1}]},
        }
        for date, races in days.items():
            payload = {"date": date, "races": {
                rid: {"track": "大井", "raceNumber": 1, "finishers": fins}
                for rid, fins in races.items()}}
            with open(os.path.join(root, f"{date}.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
        self._old_env = os.environ.get("ARVEXQ_JOCKEY_FORM_DIR")
        os.environ["ARVEXQ_JOCKEY_FORM_DIR"] = root
        from arvexq.prediction import jockey_form
        jockey_form._CACHE.clear()

    def tearDown(self):
        if self._old_env is None:
            os.environ.pop("ARVEXQ_JOCKEY_FORM_DIR", None)
        else:
            os.environ["ARVEXQ_JOCKEY_FORM_DIR"] = self._old_env
        from arvexq.prediction import jockey_form
        jockey_form._CACHE.clear()
        self._tmp.cleanup()

    def test_only_the_debutant_is_stamped(self):
        record = _record(
            "nar-2026-10-01-大井-01", "2026-10-01", [1, 2],
            {"1": {"jock_wr": None}, "2": {"jock_wr": None}}, winner=2)
        lane._inject_jock_wr([record], lane.DEFAULT_DATA_DIR)
        # 古参 is a veteran: never stamped
        self.assertIsNone(record["signals"]["1"]["jock_wr"])
        # 新顔 debuts here; 騎手A was 1-for-1 before this date
        self.assertAlmostEqual(record["signals"]["2"]["jock_wr"], 1.0)


if __name__ == "__main__":
    unittest.main()
