"""Card sanity guard for the jushoshiki builder (2026-12-13 WIN5
incident): a pack whose roster numbering exceeds its own field
size must never reach a published plan."""
from unittest import TestCase

from scripts import arvexq_build_jushoshiki as b


def _detail(field_size, roster):
    """roster: {number: (name, winOdds)}"""
    return {
        "id": "jra-2026-12-13-中山-10",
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


class CardGuardTest(TestCase):
    def test_number_beyond_field_size_is_refused(self):
        # The 2026-12-13 中山10R early pack: 16-horse field, but the
        # roster carried numbers 17 and 18.
        roster = {n: (f"馬{n}", 10.0) for n in range(1, 14)}
        roster[17] = ("馬17", 10.0)
        roster[18] = ("馬18", 10.0)
        with self.assertRaises(SystemExit):
            b._race_entry(
                _detail(16, roster), "jra-2026-12-13-中山-10",
                "2026-12-13", "win5")

    def test_consistent_card_builds(self):
        roster = {n: (f"馬{n}", 10.0) for n in range(1, 17)}
        entry, _marks = b._race_entry(
            _detail(16, roster), "jra-2026-12-13-中山-10",
            "2026-12-13", "win5")
        self.assertEqual(len(entry["candidates"]), 16)

    def test_missing_field_size_keeps_old_behaviour(self):
        roster = {n: (f"馬{n}", 10.0) for n in range(1, 5)}
        detail = _detail(0, roster)
        del detail["fieldSize"]
        entry, _marks = b._race_entry(
            detail, "jra-2026-12-13-中山-10", "2026-12-13", "win5")
        self.assertEqual(len(entry["candidates"]), 4)
