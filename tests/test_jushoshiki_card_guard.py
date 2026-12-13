"""Card sanity guard for the jushoshiki builder (2026-12-13 WIN5
incident): a pack whose roster numbering exceeds its own field
size must never reach a published plan."""
import tempfile
from pathlib import Path
from unittest import TestCase

from scripts import arvexq_build_jushoshiki as b


class _IsolatedLiveOdds:
    """Point the builder's live-odds overlay at an empty temp dir so
    these fixtures never pick up real published odds (the overlay
    keys off the race id; a fixture id colliding with a real race
    once overwrote fixture odds in CI and blocked deploys for over
    two hours — see test_jushoshiki_identity_guard.py).  The
    fixture id is fictional (2099) for the same reason."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._saved_live_odds_dir = b.LIVE_ODDS_DIR
        b.LIVE_ODDS_DIR = Path(self._tmp.name)
        self.addCleanup(
            setattr, b, "LIVE_ODDS_DIR", self._saved_live_odds_dir)


def _detail(field_size, roster):
    """roster: {number: (name, winOdds)}"""
    return {
        "id": "jra-2099-01-01-中山-10",
        "track": "中山",
        "raceNumber": 10,
        "title": "テスト",
        "startTime": "14:45",
        "fieldSize": field_size,
        "raceCardView": [
            {"number": n, "name": name} for n, (name, _o) in roster.items()
        ],
        "horses": [
            {"horseNumber": n, "name": name, "winOdds": odds}
            for n, (name, odds) in roster.items()
        ],
        "unifiedForecast": {
            "diagnosis": [
                {"horseNumber": n, "winProbability": 1.0 / len(roster)}
                for n in roster
            ]
        },
    }


class CardGuardTest(_IsolatedLiveOdds, TestCase):
    def test_number_beyond_field_size_is_refused(self):
        # The 2026-12-13 中山10R early pack: 16-horse field, but the
        # roster carried numbers 17 and 18.
        roster = {n: (f"馬{n}", 10.0) for n in range(1, 14)}
        roster[17] = ("馬17", 10.0)
        roster[18] = ("馬18", 10.0)
        with self.assertRaises(SystemExit):
            b._race_entry(
                _detail(16, roster), "jra-2099-01-01-中山-10",
                "2099-01-01", "win5")

    def test_consistent_card_builds(self):
        roster = {n: (f"馬{n}", 10.0) for n in range(1, 17)}
        entry, _marks = b._race_entry(
            _detail(16, roster), "jra-2099-01-01-中山-10",
            "2099-01-01", "win5")
        self.assertEqual(len(entry["candidates"]), 16)

    def test_missing_field_size_keeps_old_behaviour(self):
        roster = {n: (f"馬{n}", 10.0) for n in range(1, 5)}
        detail = _detail(0, roster)
        del detail["fieldSize"]
        entry, _marks = b._race_entry(
            detail, "jra-2099-01-01-中山-10", "2099-01-01", "win5")
        self.assertEqual(len(entry["candidates"]), 4)
