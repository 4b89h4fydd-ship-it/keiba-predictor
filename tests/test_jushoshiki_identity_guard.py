"""Identity-agreement guard for the jushoshiki builder (2026-12-13
WIN5 incident, second half): the morning's broken plan was built
from a pack whose readings disagreed on which horse carried which
number.  Every number stayed inside the field, so the field-size
guard could not see it; joining name (raceCardView), odds (horses)
and probability (unifiedForecast) by number alone attached one
horse's figures to another horse's name.  These tests pin the
refusal: any disagreement between the pack's own readings fails
the build, and every published plan pick must resolve back to the
candidate of the same number with the same name and odds."""
import tempfile
from pathlib import Path
from unittest import TestCase

from scripts import arvexq_build_jushoshiki as b


def _detail(roster, *, permute=None):
    """roster: {number: (name, winOdds)}.  permute: optional
    {source label: {number: name}} overrides simulating one
    reading whose numbering was scrambled."""
    names = {n: name for n, (name, _o) in roster.items()}
    sources = {
        "raceCardView": [
            {"number": n, "name": name} for n, name in names.items()],
        "horses": [
            {"horseNumber": n, "name": name, "winOdds": odds}
            for n, (name, odds) in roster.items()],
        "oddsView": [
            {"number": n, "name": name, "winOdds": odds}
            for n, (name, odds) in roster.items()],
        "roster": [
            {"horseNumber": n, "name": name} for n, name in names.items()],
    }
    for label, overrides in (permute or {}).items():
        rows = sources[label]
        key = "number" if label in ("raceCardView", "oddsView") else "horseNumber"
        for row in rows:
            if row[key] in overrides:
                row["name"] = overrides[row[key]]
    return {
        "id": "jra-2099-01-01-中山-10",
        "track": "中山",
        "raceNumber": 10,
        "title": "テスト",
        "startTime": "14:45",
        "fieldSize": len(roster),
        "raceCardView": sources["raceCardView"],
        "horses": sources["horses"],
        "oddsView": sources["oddsView"],
        "unifiedForecast": {
            "roster": sources["roster"],
            "diagnosis": [
                {"horseNumber": n, "winProbability": 1.0 / len(roster)}
                for n in roster
            ],
        },
    }


ROSTER = {n: (f"馬{n}", 10.0) for n in range(1, 17)}



class _IsolatedLiveOdds:
    """Point the builder's live-odds overlay at an empty temp dir so
    these fixtures never pick up real published odds (the overlay
    keys off the race id; a fixture id colliding with a real race
    once overwrote the fixture odds in CI and blocked deploys)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._saved_live_odds_dir = b.LIVE_ODDS_DIR
        b.LIVE_ODDS_DIR = Path(self._tmp.name)
        self.addCleanup(
            setattr, b, "LIVE_ODDS_DIR", self._saved_live_odds_dir)

class IdentityGuardTest(_IsolatedLiveOdds, TestCase):
    def test_consistent_card_builds(self):
        entry, _marks = b._race_entry(
            _detail(ROSTER), "jra-2099-01-01-中山-10",
            "2099-01-01", "win5")
        self.assertEqual(len(entry["candidates"]), 16)
        for c in entry["candidates"]:
            self.assertEqual(c["name"], f"馬{c['number']}")
            self.assertEqual(c["winOdds"], 10.0)

    def test_permuted_forecast_roster_is_refused(self):
        # The forecast roster swaps two horses' names: the
        # probabilities would land on the wrong names.
        detail = _detail(ROSTER, permute={"roster": {8: "馬9", 9: "馬8"}})
        with self.assertRaises(SystemExit):
            b._race_entry(detail, "jra-2099-01-01-中山-10",
                          "2099-01-01", "win5")

    def test_permuted_horse_list_is_refused(self):
        # The horse list (the odds source) disagrees with the card:
        # name and odds would be joined from different horses.
        detail = _detail(ROSTER, permute={"horses": {8: "馬9", 9: "馬8"}})
        with self.assertRaises(SystemExit):
            b._race_entry(detail, "jra-2099-01-01-中山-10",
                          "2099-01-01", "win5")

    def test_same_name_under_two_numbers_is_refused(self):
        # Phantom duplicate inside the field: one reading carries
        # the same horse under two numbers.
        detail = _detail(ROSTER, permute={"raceCardView": {16: "馬1"}})
        with self.assertRaises(SystemExit):
            b._race_entry(detail, "jra-2099-01-01-中山-10",
                          "2099-01-01", "win5")

    def test_missing_optional_readings_keep_old_behaviour(self):
        detail = _detail(ROSTER)
        del detail["oddsView"]
        detail["unifiedForecast"].pop("roster")
        entry, _marks = b._race_entry(
            detail, "jra-2099-01-01-中山-10", "2099-01-01", "win5")
        self.assertEqual(len(entry["candidates"]), 16)


class PlanVerificationTest(_IsolatedLiveOdds, TestCase):
    def _races_and_plans(self):
        entry, _marks = b._race_entry(
            _detail(ROSTER), "jra-2099-01-01-中山-10",
            "2099-01-01", "win5")
        plans = {"honsen": {"legs": [{
            "raceId": entry["raceId"],
            "picks": [{"number": c["number"], "name": c["name"],
                       "winOdds": c["winOdds"]}
                      for c in entry["candidates"][:2]],
        }]}}
        return [entry], plans

    def test_matching_plan_passes(self):
        races, plans = self._races_and_plans()
        b.verify_plans_against_candidates(races, plans)

    def test_name_mismatch_fails(self):
        races, plans = self._races_and_plans()
        plans["honsen"]["legs"][0]["picks"][0]["name"] = "別馬"
        with self.assertRaises(SystemExit):
            b.verify_plans_against_candidates(races, plans)

    def test_odds_mismatch_fails(self):
        races, plans = self._races_and_plans()
        plans["honsen"]["legs"][0]["picks"][0]["winOdds"] = 99.9
        with self.assertRaises(SystemExit):
            b.verify_plans_against_candidates(races, plans)

    def test_pair_name_mismatch_fails(self):
        races, plans = self._races_and_plans()
        plans = {"honsen": {"legs": [{
            "raceId": races[0]["raceId"],
            "pairs": [{"firstNumber": 1, "firstName": "別馬",
                       "secondNumber": 2, "secondName": "馬2"}],
        }]}}
        with self.assertRaises(SystemExit):
            b.verify_plans_against_candidates(races, plans)
