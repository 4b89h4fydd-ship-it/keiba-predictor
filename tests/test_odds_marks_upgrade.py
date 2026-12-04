"""Unit tests for the odds-marks upgrade (2026-12-05).

The upgrade (scripts/arvexq_rewrite_publish._odds_marks_upgrade_info)
is the one-time re-issue path for a frozen publication that missed
the complete real market at first publication: the odds-marks stage
runs only on the full-build path, so without it a race first
published by an early cycle whose odds fetch came back incomplete
stays on the materials vector even when a later pre-post cycle's
payload carries the full market. These tests pin the qualification:

* a frozen materials-only publication whose payload now carries a
  real win odd for every active runner qualifies, and the facts
  record the market source / update time it will stand on,
* a publication already carrying the applied oddsMarks stamp never
  qualifies again (exactly-once, and a market-based publication is
  never re-based on a later market),
* a partial market never qualifies,
* forecast (predicted) odds never qualify,
* a scratched runner without odds does not block qualification
  (the stage excludes inactive runners the same way),
* races before the cutover, about to start, or already resulted
  never qualify,
* banei / jumps / debut families never qualify.
"""
from __future__ import annotations

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from scripts.arvexq_rewrite_publish import _odds_marks_upgrade_info

JST = ZoneInfo("Asia/Tokyo")
NOW = datetime(2026, 12, 5, 6, 40, tzinfo=JST)


def _old(**overrides) -> dict:
    old = {
        "id": "nar-2026-12-05-金沢-01",
        "date": "2026-12-05",
        "track": "金沢",
        "surface": "ダート",
        "title": "テスト特別",
        "analysisMode": "",
        "scheduledStartTime": "13:20",
        "horses": [
            {"horseNumber": n, "name": f"H{n}", "winOdds": o,
             "oddsForecast": False}
            for n, o in [(1, 8.0), (2, 2.0), (3, 3.5), (4, 20.0),
                         (5, 5.0), (6, 12.0)]],
        "oddsSource": "netkeiba実オッズ",
        "oddsUpdatedAt": "06:32:45",
        "preparedMeta": {"rewritePublish": {
            "modelVersion": "test-model",
            "publishedAt": "2026-12-05T05:12:00+09:00",
            "firstPublishedAt": "2026-12-05T05:12:00+09:00",
            "abilityLane": "oddsfree-nar-v2",
            "receiptSha256": "a" * 64}},
    }
    old.update(overrides)
    return old


class OddsMarksUpgradeTests(unittest.TestCase):
    def test_complete_market_qualifies(self):
        info = _odds_marks_upgrade_info(_old(), NOW)
        self.assertIsNotNone(info)
        self.assertEqual(info["reason"], "odds-marks-upgrade")
        self.assertEqual(info["oddsSource"], "netkeiba実オッズ")
        self.assertEqual(info["oddsUpdatedAt"], "06:32:45")
        self.assertEqual(info["publishedAt"],
                         "2026-12-05T05:12:00+09:00")

    def test_already_market_based_never_qualifies(self):
        old = _old()
        old["preparedMeta"]["rewritePublish"]["oddsMarks"] = {
            "version": "odds-marks-v1", "applied": True}
        self.assertIsNone(_odds_marks_upgrade_info(old, NOW))

    def test_partial_market_never_qualifies(self):
        old = _old()
        old["horses"][3]["winOdds"] = None
        self.assertIsNone(_odds_marks_upgrade_info(old, NOW))

    def test_forecast_odds_never_qualify(self):
        old = _old()
        for h in old["horses"]:
            h["oddsForecast"] = True
        self.assertIsNone(_odds_marks_upgrade_info(old, NOW))

    def test_scratched_runner_does_not_block(self):
        old = _old()
        old["horses"][3]["winOdds"] = None
        old["horses"][3]["status"] = "出走取消"
        self.assertIsNotNone(_odds_marks_upgrade_info(old, NOW))

    def test_before_cutover_never_qualifies(self):
        old = _old(date="2026-12-04", id="nar-2026-12-04-金沢-01")
        self.assertIsNone(_odds_marks_upgrade_info(old, NOW))

    def test_about_to_start_never_qualifies(self):
        old = _old(scheduledStartTime="06:50")
        self.assertIsNone(_odds_marks_upgrade_info(old, NOW))

    def test_result_never_qualifies(self):
        old = _old(result={"finishers": [{"horseNumber": 2}]})
        self.assertIsNone(_odds_marks_upgrade_info(old, NOW))

    def test_excluded_families_never_qualify(self):
        self.assertIsNone(_odds_marks_upgrade_info(
            _old(track="帯広ば", title="ばんえい競馬"), NOW))
        self.assertIsNone(_odds_marks_upgrade_info(
            _old(surface="芝・障害", id="jra-2026-12-05-中山-04",
                 track="中山"), NOW))
        self.assertIsNone(_odds_marks_upgrade_info(
            _old(title="メイクデビュー中山",
                 id="jra-2026-12-05-中山-05", track="中山"), NOW))

    def test_unreadable_state_never_qualifies(self):
        self.assertIsNone(_odds_marks_upgrade_info(
            _old(preparedMeta={}), NOW))
        self.assertIsNone(_odds_marks_upgrade_info(
            _old(horses=[]), NOW))


if __name__ == "__main__":
    unittest.main()
