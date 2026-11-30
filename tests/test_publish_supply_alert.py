"""Supply visibility for the rewrite publish lane (2026-11-12).

The 2026-11-12 incident: the v8 extras export had stopped the
night before, so when the 06:00 deferral deadline passed, all 48
of the day's races published on the v1 fallback — and the publish
run's own summary said nothing about the missing material, so
nobody noticed until the evening. Publishing must never block on
the shortage, but the run must now grade its own supply from the
lanes it leaves races standing on: counts carry v1Fallback /
extrasPresent / supplyAlert, a partial fallback prints a SUPPLY
WARNING naming the races, and a total fallback prints a SUPPLY
ALERT plus the alert record (also written to
supply-alert-<date>.json beside the run).

These tests pin the grading helper, and publish_date's accounting
across the fresh-publish shape of the incident (unpublished race,
no extras — since 2026-11-15 the race defers until post instead
of falling back at 06:00, and the run alerts on serving nothing),
the normal extras-present day, and
frozen races standing on mixed lanes.
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import urllib.parse
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo

from rewrite.output.api_shape import MODEL_VERSION
from scripts.arvexq_rewrite_publish import (
    _marker_lane, _standing_lane, _supply_report, publish_date)

JST = ZoneInfo("Asia/Tokyo")
DATE = "2099-01-01"
POST = "20:50"
FIXED_NOW = datetime(2099, 1, 1, 10, 0, tzinfo=JST)
RACE_ID = "nar-2099-01-01-高知-01"
NAMES = {1: "アアア", 2: "イイイ", 3: "ウウウ", 4: "エエエ", 5: "オオオ"}
ODDS = {1: 2.4, 2: 3.1, 3: 5.5, 4: 9.0, 5: 21.0}
RECEIPT = "a" * 64


class _FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return FIXED_NOW


def past_run(day: str, finish: int, *, distance=1400) -> dict:
    return {
        "date": day, "track": "高知", "raceNumber": 3,
        "distance": distance, "surface": "ダート", "condition": "良",
        "finish": finish, "fieldSize": 10, "timeSeconds": 92.0 + finish,
        "last3fSeconds": 38.0, "cornerPositions": [3, 3, 2],
        "carriedWeight": 55, "jockey": "騎手", "winOdds": 4.0,
        "bodyWeight": 470, "marginSeconds": 0.4,
    }


def fresh_detail() -> dict:
    """A never-published pre-off detail, as fetched from the API."""
    horses = []
    for number in (1, 2, 3, 4, 5):
        horses.append({
            "horseNumber": number, "name": NAMES[number],
            "frameNumber": number, "age": 4, "sex": "牡",
            "carriedWeight": 55.0, "jockey": "騎手", "trainer": "調教師",
            "winOdds": ODDS[number], "popularity": number,
            "allPastRuns": [
                past_run("2098-12-20", number),
                past_run("2098-12-06", (number % 5) + 1),
                past_run("2098-11-15", ((number + 1) % 5) + 1,
                         distance=1500),
            ],
        })
    return {
        "id": RACE_ID, "date": DATE, "circuit": "地方", "track": "高知",
        "raceNumber": 1, "scheduledStartTime": POST,
        "distance": 1500, "surface": "ダート", "condition": "良",
        "horses": horses,
    }


def frozen_detail(race_id: str, lane: str) -> dict:
    """An already-published detail standing frozen on ``lane``."""
    return {
        "id": race_id,
        "date": DATE,
        "track": "高知",
        "scheduledStartTime": POST,
        "predictionStatus": "ready",
        "predictionModelVersion": MODEL_VERSION,
        "preparedMeta": {"rewritePublish": {
            "modelVersion": MODEL_VERSION,
            "publishedAt": "2099-01-01T08:00:00+09:00",
            "receiptSha256": RECEIPT,
            "abilityLane": lane}},
        "unifiedForecast": {
            "receiptSha256": RECEIPT,
            "roster": [{"horseNumber": 1, "name": "アアア"},
                       {"horseNumber": 2, "name": "イイイ"},
                       {"horseNumber": 3, "name": "ウウウ"}]},
        "horses": [{"horseNumber": 1, "name": "アアア"},
                   {"horseNumber": 2, "name": "イイイ"},
                   {"horseNumber": 3, "name": "ウウウ"}],
    }


EXTRAS = {RACE_ID: {"segment": "nar",
                    "extras": {str(n): {"elo": 1500.0} for n in NAMES}}}


def run_publish(details: dict, extras: dict, predict=None):
    """publish_date (dry-run) over a fake API serving ``details``.

    Returns (counts, stdout, cwd) with the alert file, if any, left
    in the returned temp directory for inspection.
    """
    summaries = [{"race_id": rid, "id": rid, "track": "高知"}
                 for rid in details]

    def fake_get(url: str):
        if url.startswith("/api/races"):
            return {"races": summaries}
        rid = urllib.parse.unquote(url.rsplit("/", 1)[-1])
        return {"detail": details[rid]}

    # No-fallback (2026-11-30): a fresh NAR publish on a
    # post-cutover date reaches the odds-free materials lane, and
    # only an applied outcome is issued. The healthy-day fixture
    # therefore stands on the materials lane applying; without
    # this stub the date has no materials records file and the
    # race is not published at all.
    oddsfree_applied = {
        "status": "applied", "version": "oddsfree-nar-v2",
        "probs": {1: 0.30, 2: 0.25, 3: 0.20, 4: 0.15, 5: 0.10},
        "coverage": {"press_all": 1.0, "nk_avg5": 1.0,
                     "pace_c3_pct": 1.0},
        "temperature": 1.1, "train_races": 210,
        "train_dates": ["2098-12-31"]}
    if predict is None:
        predict = oddsfree_applied
    tmp = tempfile.TemporaryDirectory()
    stdout = io.StringIO()
    cwd = os.getcwd()
    os.chdir(tmp.name)
    try:
        with patch("scripts.arvexq_rewrite_publish._get",
                   side_effect=fake_get), \
                patch("scripts.arvexq_rewrite_publish._load_protect",
                      return_value=lambda old, new: new), \
                patch("scripts.arvexq_rewrite_publish._load_v8_extras",
                      return_value=extras), \
                patch("arvexq.prediction.oddsfree_nar.predict_race",
                      return_value=predict), \
                patch("scripts.arvexq_rewrite_publish.datetime",
                      _FixedDateTime), \
                redirect_stdout(stdout):
            counts = publish_date(DATE, None, True)
    finally:
        os.chdir(cwd)
    return counts, stdout.getvalue(), tmp


class MarkerLaneTests(TestCase):
    def test_reads_ability_lane(self):
        detail = {"preparedMeta": {"rewritePublish": {
            "abilityLane": "v1-prior"}}}
        self.assertEqual(_marker_lane(detail), "v1-prior")

    def test_unreadable_details_have_no_lane(self):
        self.assertIsNone(_marker_lane({}))
        self.assertIsNone(_marker_lane({"preparedMeta": {}}))
        self.assertIsNone(_marker_lane(
            {"preparedMeta": {"rewritePublish": {}}}))
        self.assertIsNone(_marker_lane(None))
        self.assertIsNone(_marker_lane("nope"))


class StandingLaneTests(TestCase):
    def test_oddsfree_stamp_wins_over_scaffolding_lane(self):
        detail = {"preparedMeta": {"rewritePublish": {
            "abilityLane": "v1-prior",
            "oddsfreeNar": {"applied": True}}}}
        self.assertEqual(_standing_lane(detail), "oddsfree-nar")
        detail = {"preparedMeta": {"rewritePublish": {
            "abilityLane": "v8-elo-speed2",
            "oddsfreeJra": {"applied": True}}}}
        self.assertEqual(_standing_lane(detail), "oddsfree-jra")

    def test_without_applied_stamp_the_ability_lane_stands(self):
        detail = {"preparedMeta": {"rewritePublish": {
            "abilityLane": "v9b-cal-market",
            "oddsfreeNar": {"applied": False}}}}
        self.assertEqual(_standing_lane(detail), "v9b-cal-market")
        self.assertIsNone(_standing_lane({}))


class SupplyReportTests(TestCase):
    def test_no_races_no_fallback(self):
        report = _supply_report(DATE, {}, {}, FIXED_NOW)
        self.assertEqual(report["scope"], "none")
        self.assertIsNone(report["alert"])

    def test_top_lane_only_is_none(self):
        standing = {"r1": "v9b-cal-market", "r2": "v8-elo-speed2"}
        report = _supply_report(DATE, standing, {}, FIXED_NOW)
        self.assertEqual(report["scope"], "none")
        self.assertEqual(report["fallbackIds"], [])

    def test_partial_fallback_is_distinguished(self):
        standing = {"r1": "v1-prior", "r2": "v9b-cal-market"}
        report = _supply_report(DATE, standing, {"r2": {}}, FIXED_NOW)
        self.assertEqual(report["scope"], "partial")
        self.assertEqual(report["fallbackIds"], ["r1"])
        self.assertTrue(report["extrasPresent"])
        self.assertIsNone(report["alert"])

    def test_all_fallback_extras_missing_alerts(self):
        standing = {"r1": "v1-prior", "r2": "v1-prior"}
        report = _supply_report(DATE, standing, {}, FIXED_NOW)
        self.assertEqual(report["scope"], "all")
        self.assertFalse(report["extrasPresent"])
        alert = report["alert"]
        self.assertIn("ALL 2 SERVED RACES ON THE V1 FALLBACK",
                      alert["shout"])
        self.assertIn("V8 EXTRAS FILE MISSING", alert["shout"])
        payload = alert["payload"]
        self.assertEqual(payload["kind"], "arvexq-supply-alert")
        self.assertEqual(payload["date"], DATE)
        self.assertEqual(payload["scope"], "all")
        self.assertEqual(payload["servedRaces"], 2)
        self.assertEqual(payload["v1FallbackRaces"], 2)
        self.assertEqual(payload["fallbackRaceIds"], ["r1", "r2"])
        self.assertFalse(payload["extrasFilePresent"])
        self.assertIn("missing or unreadable", payload["message"])

    def test_no_targets_empty_standing_stays_quiet(self):
        # A date with no target races at all (e.g. only Banei on
        # the listing) is a quiet day, not an outage.
        report = _supply_report(DATE, {}, {}, FIXED_NOW,
                                target_races=0)
        self.assertEqual(report["scope"], "none")
        self.assertIsNone(report["alert"])

    def test_targets_but_nothing_served_alerts(self):
        report = _supply_report(DATE, {}, {}, FIXED_NOW,
                                target_races=3)
        self.assertEqual(report["scope"], "none-served")
        self.assertFalse(report["extrasPresent"])
        alert = report["alert"]
        self.assertIn("NO SERVED RACES FOR " + DATE, alert["shout"])
        self.assertIn("V8 EXTRAS FILE MISSING", alert["shout"])
        payload = alert["payload"]
        self.assertEqual(payload["kind"], "arvexq-supply-alert")
        self.assertEqual(payload["scope"], "none-served")
        self.assertEqual(payload["servedRaces"], 0)
        self.assertEqual(payload["targetRaces"], 3)
        self.assertEqual(payload["v1FallbackRaces"], 0)
        self.assertIn("no race was served at all",
                      payload["message"])

    def test_targets_nothing_served_extras_present(self):
        extras = {"r1": {"segment": "nar", "extras": {"1": {}}}}
        report = _supply_report(DATE, {}, extras, FIXED_NOW,
                                target_races=2)
        self.assertEqual(report["scope"], "none-served")
        self.assertTrue(report["extrasPresent"])
        self.assertIn("no race could be served",
                      report["alert"]["payload"]["message"])

    def test_all_fallback_extras_present_names_other_cause(self):
        standing = {"r1": "v1-prior"}
        extras = {"r1": {"segment": "nar", "extras": {"1": {}}}}
        report = _supply_report(DATE, standing, extras, FIXED_NOW)
        self.assertEqual(report["scope"], "all")
        self.assertTrue(report["extrasPresent"])
        self.assertIn("was not usable", report["alert"]["payload"]
                      ["message"])


class PublishSupplyAlertTests(TestCase):
    def test_fresh_publish_without_extras_is_quiet(self):
        # Since the old forecast routes were deleted (2026-11-30)
        # a missing extras file no longer degrades or defers a
        # publication: the v8 extras only feed the ability
        # scaffolding (display scores), and the issued
        # probabilities are the materials lane's. The race
        # publishes, its standing lane is the materials lane (not
        # the v1 scaffolding it happens to stand on), and the day
        # is quiet — the extras file's absence is recorded in the
        # counts, not shouted.
        counts, out, tmp = run_publish({RACE_ID: fresh_detail()}, {})
        with tmp:
            self.assertEqual(counts["published"], 1)
            self.assertEqual(counts["v1Fallback"], 0)
            self.assertFalse(counts["extrasPresent"])
            self.assertEqual(counts["supplyAlert"], "none")
            self.assertNotIn("SUPPLY ALERT", out)
            self.assertFalse(
                (Path(tmp.name) / f"supply-alert-{DATE}.json")
                .exists())

    def test_fresh_publish_without_records_alerts(self):
        # The none-served shape of the new build: the date has no
        # materials records file, so the materials lane cannot
        # apply and — the old routes being deleted — the race is
        # not published at all. The run serves nothing and says so
        # loudly (scope "none-served").
        counts, out, tmp = run_publish(
            {RACE_ID: fresh_detail()}, {},
            predict={"status": "unavailable",
                     "version": "oddsfree-nar-v2"})
        with tmp:
            self.assertEqual(counts["published"], 0)
            self.assertEqual(counts["skipped"], 1)
            self.assertEqual(counts["v1Fallback"], 0)
            self.assertFalse(counts["extrasPresent"])
            self.assertEqual(counts["supplyAlert"], "none-served")
            self.assertIn("SUPPLY ALERT", out)
            self.assertIn("NO SERVED RACES FOR " + DATE, out)
            alert_file = Path(tmp.name) / f"supply-alert-{DATE}.json"
            self.assertTrue(alert_file.exists())
            payload = json.loads(
                alert_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["scope"], "none-served")
            self.assertEqual(payload["servedRaces"], 0)
            self.assertEqual(payload["targetRaces"], 1)
            self.assertFalse(payload["extrasFilePresent"])

    def test_fresh_publish_with_extras_is_quiet(self):
        counts, out, tmp = run_publish(
            {RACE_ID: fresh_detail()}, EXTRAS)
        with tmp:
            self.assertEqual(counts["published"], 1)
            self.assertEqual(counts["v1Fallback"], 0)
            self.assertTrue(counts["extrasPresent"])
            self.assertEqual(counts["supplyAlert"], "none")
            self.assertNotIn("SUPPLY ALERT", out)
            self.assertNotIn("SUPPLY WARNING", out)
            self.assertFalse(
                (Path(tmp.name) / f"supply-alert-{DATE}.json")
                .exists())

    def test_frozen_mix_warns_partial_without_alert_file(self):
        v1_id = "nar-2099-01-01-高知-11"
        v8_id = "nar-2099-01-01-高知-12"
        counts, out, tmp = run_publish(
            {v1_id: frozen_detail(v1_id, "v1-prior"),
             v8_id: frozen_detail(v8_id, "v8-elo-speed2")}, {})
        with tmp:
            self.assertEqual(counts["frozen"], 2)
            self.assertEqual(counts["v1Fallback"], 1)
            self.assertEqual(counts["supplyAlert"], "partial")
            self.assertIn("SUPPLY WARNING", out)
            self.assertIn(v1_id, out)
            self.assertNotIn("SUPPLY ALERT", out)
            self.assertFalse(
                (Path(tmp.name) / f"supply-alert-{DATE}.json")
                .exists())

    def test_frozen_all_v1_alerts(self):
        v1a = "nar-2099-01-01-高知-11"
        v1b = "nar-2099-01-01-高知-12"
        counts, out, tmp = run_publish(
            {v1a: frozen_detail(v1a, "v1-prior"),
             v1b: frozen_detail(v1b, "v1-prior")}, {})
        with tmp:
            self.assertEqual(counts["frozen"], 2)
            self.assertEqual(counts["v1Fallback"], 2)
            self.assertEqual(counts["supplyAlert"], "all")
            self.assertIn("SUPPLY ALERT", out)
            payload = json.loads(
                (Path(tmp.name) / f"supply-alert-{DATE}.json")
                .read_text(encoding="utf-8"))
            self.assertEqual(payload["fallbackRaceIds"], [v1a, v1b])


class PublishOrderTests(TestCase):
    def test_processing_follows_post_time_order(self):
        # The listing hands the late race first; publish_date must
        # still process the early-post race first (2026-11-15), so
        # a run cut short by the workflow timeout loses the late
        # races, not the early ones.
        late = "nar-2099-01-01-高知-12"
        early = "nar-2099-01-01-高知-01"
        details = {late: frozen_detail(late, "v8-elo-speed2"),
                   early: frozen_detail(early, "v8-elo-speed2")}
        summaries = [
            {"race_id": late, "id": late, "track": "高知",
             "start_time": "20:50"},
            {"race_id": early, "id": early, "track": "高知",
             "start_time": "10:00"},
        ]

        def fake_get(url: str):
            if url.startswith("/api/races"):
                return {"races": summaries}
            rid = urllib.parse.unquote(url.rsplit("/", 1)[-1])
            return {"detail": details[rid]}

        stdout = io.StringIO()
        with patch("scripts.arvexq_rewrite_publish._get",
                   side_effect=fake_get), \
                patch("scripts.arvexq_rewrite_publish._load_protect",
                      return_value=lambda old, new: new), \
                patch("scripts.arvexq_rewrite_publish._load_v8_extras",
                      return_value={}), \
                patch("scripts.arvexq_rewrite_publish.datetime",
                      _FixedDateTime), \
                redirect_stdout(stdout):
            counts = publish_date(DATE, None, True)
        out = stdout.getvalue()
        self.assertEqual(counts["frozen"], 2)
        self.assertLess(out.index(f"FREEZE {early}"),
                        out.index(f"FREEZE {late}"))


if __name__ == "__main__":
    import unittest
    unittest.main()
