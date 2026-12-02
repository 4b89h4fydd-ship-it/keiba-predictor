"""Tests for the NAR market cap (clean_forecast, 2026-12-02).

The cap is the final NAR stage of nk_foundation_vector: no
runner's issued win probability may exceed
NAR_MARKET_CAP_RATIO times its market-implied probability
(proportional devig), and it runs only with full market
coverage. See the constants note in clean_forecast.py for
the measurement behind the ratio.
"""
import unittest

from rewrite.analysis.clean_forecast import (
    NAR_MARKET_CAP_RATIO,
    apply_market_cap,
    nk_foundation_vector,
    proportional_market,
)


class ProportionalMarketTests(unittest.TestCase):
    def test_full_coverage_normalises(self):
        market = proportional_market({1: 2.0, 2: 4.0, 3: 4.0}, [1, 2, 3])
        self.assertIsNotNone(market)
        self.assertAlmostEqual(sum(market.values()), 1.0)
        self.assertAlmostEqual(market[1], 0.5)
        self.assertAlmostEqual(market[2], 0.25)

    def test_partial_coverage_returns_none(self):
        self.assertIsNone(proportional_market({1: 2.0, 2: 4.0}, [1, 2, 3]))
        self.assertIsNone(proportional_market({1: 2.0, 2: 1.0, 3: 4.0},
                                              [1, 2, 3]))
        self.assertIsNone(proportional_market({}, [1, 2, 3]))


class ApplyMarketCapTests(unittest.TestCase):
    def test_caps_and_renormalises(self):
        vec = {1: 0.60, 2: 0.25, 3: 0.15}
        market = {1: 0.10, 2: 0.50, 3: 0.40}
        out, capped = apply_market_cap(vec, market, 3.0)
        self.assertEqual(capped, 1)
        self.assertAlmostEqual(sum(out.values()), 1.0)
        # Runner 1 was capped at 0.30 before renormalisation,
        # so its issued share stays below the raw 0.60 and
        # the uncapped runners gain share proportionally.
        self.assertLess(out[1], 0.60)
        self.assertGreater(out[2], 0.25)
        self.assertAlmostEqual(out[2] / out[3], 0.25 / 0.15)

    def test_no_cap_when_within_ratio(self):
        vec = {1: 0.20, 2: 0.50, 3: 0.30}
        market = {1: 0.10, 2: 0.50, 3: 0.40}
        out, capped = apply_market_cap(vec, market, 3.0)
        self.assertEqual(capped, 0)
        self.assertEqual(out, vec)


def _entry(forecast_odds):
    return {"horses": {str(n): {"odds": {"forecastWin": o}}
                       for n, o in forecast_odds.items()}}


class FoundationCapIntegrationTests(unittest.TestCase):
    # The materials forecast makes runner 1 a near-certainty
    # (forecast odd 1.3) while the real market prices it at
    # 12.0 — the overconfidence shape the cap exists for.
    NK_ODDS = {1: 1.3, 2: 6.0, 3: 8.0, 4: 12.0, 5: 20.0, 6: 30.0}
    WIN_ODDS = {1: 12.0, 2: 3.5, 3: 5.0, 4: 8.0, 5: 15.0, 6: 25.0}

    def test_nar_vector_honours_cap(self):
        vector, info = nk_foundation_vector(
            sorted(self.WIN_ODDS), _entry(self.NK_ODDS),
            dict(self.WIN_ODDS), segment="nar")
        self.assertIsNotNone(vector)
        self.assertTrue(info["marketCap"]["applied"])
        self.assertGreaterEqual(info["marketCap"]["capped"], 1)
        self.assertAlmostEqual(sum(vector.values()), 1.0)
        # The capped runner's issued share drops from its
        # pre-cap (calibrated-stage) value toward the
        # ceiling: 0.3816 -> 0.3355 on this fixture.
        self.assertLess(vector[1], info["stages"]["calibrated"][1])
        self.assertEqual(info["stages"]["capped"], info["stages"]["final"])

    def test_jra_vector_has_no_cap_stage(self):
        vector, info = nk_foundation_vector(
            sorted(self.WIN_ODDS), _entry(self.NK_ODDS),
            dict(self.WIN_ODDS), segment="jra")
        self.assertIsNotNone(vector)
        self.assertFalse(info["marketCap"]["applied"])

    def test_partial_market_coverage_skips_cap(self):
        win_odds = dict(self.WIN_ODDS)
        del win_odds[6]
        vector, info = nk_foundation_vector(
            sorted(self.WIN_ODDS), _entry(self.NK_ODDS),
            win_odds, segment="nar")
        self.assertIsNotNone(vector)
        self.assertFalse(info["marketCap"]["applied"])


if __name__ == "__main__":
    unittest.main()
