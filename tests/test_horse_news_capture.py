"""horse_news capture regressions (2026-12-06 fix).

The lane saved zero rows from its creation while every run reported
success. Three independent defects compounded:

  1. BANDS held 3-tuples but capture_once unpacked 4 values, so every
     pass crashed with ValueError before capturing anything (the
     workflow swallowed it as a warning).
  2. The comment page was fetched anonymously; the production
     collector's verified pattern is a signed-in session.
  3. Strict T-30/T-10 windows meant a late-starting job lost every
     band, and nothing treated a zero-save race day as a failure.

These tests pin the band decision (in-window / late / too early /
after the off), the lateCapture marking, and the zero-save guard.
Network and the clock are stubbed; the comment-page HTML is a fixture
in the production parser's shape.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import arvexq_horse_news_capture as cap

JST = dt.timezone(dt.timedelta(hours=9))

COMMENT_HTML = """
<html><body>
<table class="Stable_Comment">
<tr><td>1</td><td>馬名</td></tr>
<tr><td colspan="2">状態は上向いている。勝ち負けの競馬を期待。</td></tr>
<tr><td>2</td><td>馬名</td></tr>
<tr><td colspan="2">前走より落ち着きがある。</td></tr>
</table>
</body></html>
"""

NO_COMMENT_HTML = "<html><body><p>no table here</p></body></html>"


def _race(post_time: str) -> dict:
    return {
        "arvexqId": "jra-2026-12-06-中京-12",
        "netkeibaRaceId": "202607040212",
        "track": "中京", "raceNumber": 12,
        "postTime": post_time,
        "horses": {"1": {"name": "テストイチ"}, "2": {"name": "テストニ"}},
    }


def _at(hour: int, minute: int) -> dt.datetime:
    return dt.datetime(2026, 12, 6, hour, minute, tzinfo=JST)


class BandDecisionTests(TestCase):
    def _run(self, now, html=COMMENT_HTML):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out_path = str(Path(tmp.name) / "2026-12-06.jsonl")
        saved: set = set()
        with patch.object(cap, "jst_now", return_value=now), \
                patch.object(cap, "get_session", return_value=object()), \
                patch.object(cap, "fetch_comment_html", return_value=html), \
                patch.object(cap.time, "sleep", return_value=None):
            written = cap.capture_once("2026-12-06", [_race("12:25")],
                                       saved, out_path)
        rows = []
        if Path(out_path).exists():
            rows = [json.loads(line)
                    for line in Path(out_path).read_text(encoding="utf-8").splitlines()]
        return written, saved, rows

    def test_in_window_band30_only(self):
        # 25 min before the off: band 30 is in its window, band 10 is
        # still too early.
        written, saved, rows = self._run(_at(12, 0))
        self.assertEqual(written, 2)
        self.assertEqual(saved, {("jra-2026-12-06-中京-12", 30)})
        self.assertTrue(all(r["band"] == 30 for r in rows))
        self.assertTrue(all(r["lateCapture"] is False for r in rows))
        self.assertEqual(rows[0]["minsToOff"], 25.0)
        self.assertEqual(rows[0]["name"], "テストイチ")

    def test_late_band30_and_in_window_band10(self):
        # 15 min before the off: band 30's window has passed (late
        # capture), band 10 is in its window.
        written, saved, rows = self._run(_at(12, 10))
        self.assertEqual(written, 4)
        self.assertEqual(len(saved), 2)
        by_band = {}
        for r in rows:
            by_band.setdefault(r["band"], r["lateCapture"])
        self.assertEqual(by_band, {30: True, 10: False})

    def test_both_bands_just_before_off(self):
        # 5 min before the off: band 10 still in window, band 30 late.
        written, saved, rows = self._run(_at(12, 20))
        self.assertEqual(written, 4)
        self.assertEqual(len(saved), 2)

    def test_after_off_captures_nothing(self):
        written, saved, rows = self._run(_at(12, 26))
        self.assertEqual((written, rows), (0, []))
        self.assertEqual(saved, set())

    def test_too_early_captures_nothing(self):
        written, saved, rows = self._run(_at(11, 0))
        self.assertEqual((written, rows), (0, []))
        self.assertEqual(saved, set())

    def test_no_comment_table_writes_coverage_row(self):
        written, saved, rows = self._run(_at(12, 0), html=NO_COMMENT_HTML)
        self.assertEqual(written, 1)
        self.assertEqual(rows[0]["kind"], "no-comments")
        self.assertEqual(saved, {("jra-2026-12-06-中京-12", 30)})

    def test_already_saved_band_is_not_refetched(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out_path = str(Path(tmp.name) / "2026-12-06.jsonl")
        saved = {("jra-2026-12-06-中京-12", 30)}
        with patch.object(cap, "jst_now", return_value=_at(12, 0)), \
                patch.object(cap, "fetch_comment_html",
                             side_effect=AssertionError("must not fetch")):
            written = cap.capture_once("2026-12-06", [_race("12:25")],
                                       saved, out_path)
        self.assertEqual(written, 0)


class ParseTests(TestCase):
    def test_parse_stable_comments(self):
        comments = cap.parse_stable_comments(COMMENT_HTML)
        self.assertEqual(comments, {
            "1": "状態は上向いている。勝ち負けの競馬を期待。",
            "2": "前走より落ち着きがある。",
        })

    def test_parse_without_table_returns_none(self):
        self.assertIsNone(cap.parse_stable_comments(NO_COMMENT_HTML))


class ZeroSaveGuardTests(TestCase):
    def _check(self, races, pack_count, lines=None):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out_path = str(Path(tmp.name) / "2026-12-06.jsonl")
        if lines is not None:
            Path(out_path).write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in lines),
                encoding="utf-8")
        return cap.check_saved("2026-12-06", races, pack_count, out_path)

    def test_non_race_day_is_ok(self):
        self.assertEqual(self._check([], 0), 0)

    def test_mapping_failure_on_race_day_fails(self):
        self.assertEqual(self._check([], 36), 1)

    def test_zero_saved_on_race_day_fails(self):
        self.assertEqual(self._check([_race("12:25")], 36), 1)

    def test_saved_bands_pass(self):
        row = {"kind": "horse_news", "race": "jra-2026-12-06-中京-12",
               "band": 30}
        self.assertEqual(self._check([_race("12:25")], 36, lines=[row]), 0)

    def test_no_comments_coverage_counts_as_saved(self):
        row = {"kind": "no-comments", "race": "jra-2026-12-06-中京-12",
               "band": 10}
        self.assertEqual(self._check([_race("12:25")], 36, lines=[row]), 0)


class SessionSetupTests(TestCase):
    def test_login_without_credentials_fails_loudly(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(cap.CaptureError):
                cap.login()
