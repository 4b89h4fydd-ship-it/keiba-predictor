"""Regression checks for immutable betting analytics and ticket funnel."""
from __future__ import annotations
import unittest
from scripts.arvexq_bet_funnel import summarize


class BettingFunnelTests(unittest.TestCase):

    def test_funnel_distinguishes_real_skip_from_capture_failure(self):
        reports = [
            {"status": "sealed", "ticket": "recorded", "bet_decision": "通常買い",
             "bet_item_kinds": ["馬連"], "morning_primary_type": "的中重視型",
             "ticket_result": {"version": "arvexq-frozen-result-audit-v1",
                               "honmeiPresent": True, "honmeiTop3Hit": True, "honmeiWinHit": False}},
            {"status": "sealed", "ticket": "recorded", "bet_decision": "見送り",
             "bet_item_kinds": [], "bet_reason": "先行位置取りの観測根拠不足"},
            {"status": "sealed", "ticket": "capture-failed"},
            {"status": "missing-preoff-seal"},
        ]
        a = summarize(reports)
        self.assertEqual(a["scheduledRaces"], 4)
        self.assertEqual(a["issuedRaces"], 1)
        self.assertEqual(a["intentionalSkippedRaces"], 1)
        self.assertEqual(a["unavailableOrInvalidBets"], 1)
        self.assertEqual(a["skipReasons"]["pace-evidence"], 1)
        self.assertEqual(a["honmei"]["evaluatedFinalRacesWithMark"], 1)
        self.assertEqual(a["honmei"]["top3ObservedRate"], 1)
        self.assertEqual(a["honmei"]["winObservedRate"], 0)
        self.assertEqual(a["issueRateAmongRecorded"], .5)

    def test_empty_funnel_has_no_fake_success_rate(self):
        a = summarize([])
        self.assertIsNone(a["issueRateAmongRecorded"])
        self.assertIsNone(a["honmei"]["top3ObservedRate"])


if __name__ == "__main__":
    unittest.main()
