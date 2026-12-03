"""JockeyForm: cumulative jockey record from the results archive.

The walk-forward rule is the point: a rate for a date sees only the
races dated strictly before it.
"""
import json
import os
import tempfile
import unittest

from arvexq.prediction.jockey_form import JockeyForm, load


def finisher(number, name, jockey, finish):
    return {"horseNumber": number, "name": name, "jockey": jockey,
            "finish": finish}


def write_day(root, date, races):
    payload = {"date": date, "races": {
        rid: {"track": "大井", "raceNumber": 1, "finishers": fins}
        for rid, fins in races.items()}}
    with open(os.path.join(root, f"{date}.json"), "w",
              encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)


class JockeyFormTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = self._tmp.name
        write_day(root, "2026-10-01", {
            "nar-2026-10-01-大井-01": [
                finisher(1, "アルファ", "騎手A", 1),
                finisher(2, "ブラボー", "騎手B", 2),
                finisher(3, "チャーリー", "騎手A", 3),
                # scratched: no finish, never a start
                finisher(4, "デルタ", "騎手A", None),
            ]})
        write_day(root, "2026-10-02", {
            "nar-2026-10-02-大井-01": [
                finisher(1, "ブラボー", "騎手A", 2),
                finisher(2, "エコー", "騎手B", 1),
            ]})
        write_day(root, "2026-10-03", {
            "nar-2026-10-03-大井-01": [
                finisher(1, "アルファ", "騎手A", 1),
                finisher(2, "フォックス", "騎手C", 2),
            ]})
        self.form = JockeyForm(root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_rate_sees_only_earlier_dates(self):
        # before any ride: no form
        self.assertIsNone(self.form.win_rate("騎手A", "2026-10-01"))
        # after 10-01: 2 starts (the scratch does not count), 1 win
        self.assertEqual(self.form.starts_wins("騎手A", "2026-10-02"),
                         (2, 1))
        self.assertAlmostEqual(self.form.win_rate("騎手A", "2026-10-02"),
                               0.5)
        # after 10-02: 3 starts, still 1 win
        self.assertAlmostEqual(self.form.win_rate("騎手A", "2026-10-03"),
                               1 / 3)
        # after 10-03: 4 starts, 2 wins
        self.assertAlmostEqual(self.form.win_rate("騎手A", "2026-10-04"),
                               0.5)

    def test_same_day_results_never_leak(self):
        # 騎手C's first ride is 10-03 itself: no rate for that date
        self.assertIsNone(self.form.win_rate("騎手C", "2026-10-03"))
        self.assertEqual(self.form.starts_wins("騎手C", "2026-10-04"),
                         (1, 0))

    def test_unknown_jockey_has_no_form(self):
        self.assertIsNone(self.form.win_rate("騎手Z", "2026-10-04"))
        self.assertEqual(self.form.starts_wins("騎手Z", "2026-10-04"),
                         (0, 0))

    def test_debut_race_detection(self):
        self.assertEqual(self.form.debut_race_id("アルファ"),
                         "nar-2026-10-01-大井-01")
        self.assertEqual(self.form.debut_race_id("フォックス"),
                         "nar-2026-10-03-大井-01")
        self.assertIsNone(self.form.debut_race_id("未出走"))

    def test_race_runners(self):
        runners = self.form.race_runners("nar-2026-10-02-大井-01")
        self.assertEqual(runners[1], ("ブラボー", "騎手A"))
        self.assertEqual(self.form.race_runners("nar-2099-01-01-大井-01"),
                         {})

    def test_load_missing_dir_is_none(self):
        self.assertIsNone(load("/nonexistent-results-dir-xyz"))


if __name__ == "__main__":
    unittest.main()
