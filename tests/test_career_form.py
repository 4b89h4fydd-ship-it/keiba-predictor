"""CareerForm: cumulative jockey / trainer form from the archive.

The walk-forward rule is the point: a total for a date sees only
the races dated strictly before it. Trainer series are keyed by
the bare name — the archive spells trainers with an affiliation
prefix ("大井 調教師A"), the packs without one.
"""
import json
import os
import tempfile
import unittest

from arvexq.prediction.career_form import CareerForm, load


def finisher(number, name, jockey, trainer, finish):
    return {"horseNumber": number, "name": name, "jockey": jockey,
            "trainer": trainer, "finish": finish}


def write_day(root, date, races):
    payload = {"date": date, "races": {
        rid: {"track": "大井", "raceNumber": 1, "finishers": fins}
        for rid, fins in races.items()}}
    with open(os.path.join(root, f"{date}.json"), "w",
              encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)


class CareerFormTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = self._tmp.name
        write_day(root, "2026-10-01", {
            "nar-2026-10-01-大井-01": [
                finisher(1, "アルファ", "騎手A", "大井 調教師A", 1),
                finisher(2, "ブラボー", "騎手B", "大井 調教師B", 3),
                finisher(3, "チャーリー", "騎手A", "大井 調教師A", 4),
                # scratched: no finish, never a start
                finisher(4, "デルタ", "騎手A", "大井 調教師A", None),
            ]})
        write_day(root, "2026-10-02", {
            "nar-2026-10-02-大井-01": [
                finisher(1, "ブラボー", "騎手A", "川崎 調教師A", 2),
                finisher(2, "エコー", "騎手B", "大井 調教師B", 1),
            ]})
        self.form = CareerForm(root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_jockey_sees_only_earlier_dates(self):
        # before any ride: no form
        self.assertEqual(
            self.form.jockey_starts_top3("騎手A", "2026-10-01"),
            (0, 0))
        # after 10-01: 2 starts (the scratch does not count), 1 top3
        self.assertEqual(
            self.form.jockey_starts_top3("騎手A", "2026-10-02"),
            (2, 1))
        # after 10-02: one more start, a 2nd place -> top3 grows
        self.assertEqual(
            self.form.jockey_starts_top3("騎手A", "2026-10-03"),
            (3, 2))

    def test_trainer_bare_name_keys_across_affiliations(self):
        # 調教師A appears as "大井 調教師A" on 10-01 (2 starts, 1 win)
        # and as "川崎 調教師A" on 10-02 (1 start, 0 wins): one series.
        self.assertEqual(
            self.form.trainer_starts_wins("調教師A", "2026-10-02"),
            (2, 1))
        self.assertEqual(
            self.form.trainer_starts_wins("調教師A", "2026-10-03"),
            (3, 1))
        # the archive's prefixed spelling keys the same series
        self.assertEqual(
            self.form.trainer_starts_wins("大井 調教師A", "2026-10-03"),
            (3, 1))

    def test_unknown_names_have_no_form(self):
        self.assertEqual(
            self.form.jockey_starts_top3("騎手Z", "2026-10-03"),
            (0, 0))
        self.assertEqual(
            self.form.trainer_starts_wins("調教師Z", "2026-10-03"),
            (0, 0))
        self.assertEqual(
            self.form.jockey_starts_top3(None, "2026-10-03"), (0, 0))
        self.assertEqual(
            self.form.trainer_starts_wins(None, "2026-10-03"), (0, 0))

    def test_load_missing_dir_is_none(self):
        missing = os.path.join(self._tmp.name, "no-such-dir")
        self.assertIsNone(load(missing))


if __name__ == "__main__":
    unittest.main()
