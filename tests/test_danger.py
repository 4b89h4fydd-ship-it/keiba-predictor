import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import arvexq_facts as AF  # noqa: E402
import arvexq_danger as DG  # noqa: E402
import arvexq_danger_settle as DS  # noqa: E402


class NameMapTest(unittest.TestCase):
    def setUp(self):
        self.nm = AF.NameMap()
        for a in ("武藤", "横山典", "キング", "江田照"):
            self.nm.know("jra", "jockey", a)
        for a in ("美浦 武藤", "美浦 尾関", "栗東 大久保龍", "美浦 加藤征"):
            self.nm.know("jra", "trainer", a)
        for a in ("栗原大河", "村上弘樹"):
            self.nm.know("nar", "jockey", a)

    def test_identity_and_foreign_initial(self):
        self.assertEqual(self.nm.map("jra", "jockey", "江田照"), "江田照")
        self.assertEqual(self.nm.map("jra", "jockey", "R.キング"), "キング")
        self.assertEqual(self.nm.map("jra", "jockey", "Ｒ．キング"), "キング")

    def test_trainer_full_name_to_archive_short(self):
        self.assertEqual(self.nm.map("jra", "trainer", "尾関知人"), "美浦 尾関")
        self.assertEqual(self.nm.map("jra", "trainer", "武藤 善則"), "美浦 武藤")

    def test_truncated_nar_jockey(self):
        self.assertEqual(self.nm.map("nar", "jockey", "栗原大"), "栗原大河")

    def test_learned_majority_beats_noise(self):
        for _ in range(5):
            self.nm.observe("nar", "jockey", "甲賀弘", "甲賀弘隆")
        self.nm.observe("nar", "jockey", "甲賀弘", "松戸政也")  # a late jockey change
        self.assertEqual(self.nm.map("nar", "jockey", "甲賀弘"), "甲賀弘隆")

    def test_unknown_is_none(self):
        self.assertIsNone(self.nm.map("jra", "jockey", "誰でもない"))

    def test_apprentice_mark_stripped(self):
        self.assertEqual(DG._strip_mark("☆長浜"), "長浜")
        self.assertEqual(DG._strip_mark("▲河原田"), "河原田")


class FactsStateTest(unittest.TestCase):
    def _race(self, day, order, track="園田", dist=1400):
        fins = []
        for pos, name in enumerate(order, 1):
            fins.append({"finish": pos, "horseNumber": pos, "frameNumber": pos, "name": name,
                         "timeSeconds": 90.0 + pos * 0.2, "cornerPositions": [pos, pos],
                         "last3FSeconds": 38.0 + pos * 0.1, "jockey": f"J{pos}", "trainer": f"T{pos}",
                         "carriedWeight": 56.0, "winOdds": 2.0 + pos})
        return {"track": track, "surface": "ダート", "distance": dist, "condition": "良", "finishers": fins}

    def test_no_same_day_leak(self):
        st = AF.FactsState()
        names = ["A", "B", "C", "D", "E", "F"]
        st.update_day("2026-01-01", {"nar-2026-01-01-園田-01": self._race("2026-01-01", names)})
        race = self._race("2026-01-08", list(reversed(names)))
        X1 = st.race_features("nar-2026-01-08-園田-01", race, race["finishers"], "2026-01-08")
        # the features of a race must not depend on that race's own finish order
        race2 = dict(race)
        race2["finishers"] = list(reversed(race["finishers"]))
        X2 = st.race_features("nar-2026-01-08-園田-01", race2, race2["finishers"], "2026-01-08")
        by1 = {f["name"]: X1[i] for i, f in enumerate(race["finishers"])}
        by2 = {f["name"]: X2[i] for i, f in enumerate(race2["finishers"])}
        for n in names:
            np.testing.assert_allclose(np.nan_to_num(by1[n], nan=-1), np.nan_to_num(by2[n], nan=-1))

    def test_last_trainer_kept_for_fallback(self):
        st = AF.FactsState()
        st.update_day("2026-01-01", {"nar-2026-01-01-園田-01": self._race("2026-01-01", list("ABCDEF"))})
        self.assertEqual(st.hist["A"][-1]["trainer"], "T1")

    def test_morning_features_exclude_body_weight(self):
        self.assertNotIn("bw_chg", AF.FEATS_MORNING)
        self.assertNotIn("bw_abs", AF.FEATS_MORNING)


class SettleTest(unittest.TestCase):
    def test_summary_counts_only_judged_runners(self):
        rows = [
            {"date": "d", "raceId": "nar-x-1", "circuit": "nar", "horseNumber": 1, "popularity": 1,
             "danger": True, "judged": True, "finish": 5, "scratched": False, "top3": False},
            {"date": "d", "raceId": "nar-x-2", "circuit": "nar", "horseNumber": 2, "popularity": 1,
             "danger": False, "judged": True, "finish": 1, "scratched": False, "top3": True},
            {"date": "d", "raceId": "nar-x-3", "circuit": "nar", "horseNumber": 3, "popularity": 1,
             "danger": True, "judged": True, "finish": None, "scratched": True, "top3": False},
        ]
        s = DS.summarize(rows)["byCircuit"]["nar"]["pop1"]
        self.assertEqual(s["danger"]["n"], 1)
        self.assertEqual(s["others"]["top3"], 1)
        self.assertEqual(s["all"]["n"], 2)


if __name__ == "__main__":
    unittest.main()
