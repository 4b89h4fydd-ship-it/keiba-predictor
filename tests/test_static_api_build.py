"""Static API pack builder: --input shapes, Banei exclusion, merge mode.

Migration block A (GitHub-only): packs must be buildable from the lane
payloads alone (sync payload / official snapshot / day response), with
no API read-back, and delta payloads must overlay existing packs via
--merge-existing without shrinking the day.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts import arvexq_static_api_build as b

DATE = "2026-11-21"
RID1 = f"jra-{DATE}-東京-01"
RID2 = f"jra-{DATE}-東京-02"
BANEI_ID = f"nar-{DATE}-帯広-01"


def detail(rid, track="東京", mark="◎"):
    return {
        "id": rid, "date": DATE, "track": track, "raceNumber": 1,
        "horses": [{"horseNumber": 1, "name": "甲"},
                   {"horseNumber": 2, "name": "乙"}],
        "predictionMarks": [{"mark": mark, "horseNumber": 1}],
        "recommendedBets": [{"type": "単勝", "horseNumbers": [1]}],
        "preparedMeta": {"diagnosisReady": True},
        "massFeatureSnapshot": {"should": "be stripped"},
    }


def summary(rid, track="東京"):
    return {"id": rid, "date": DATE, "circuit": "中央", "track": track,
            "raceNumber": 1, "startTime": "10:00", "title": "1R",
            "surface": "芝", "distance": 1600, "weather": "晴",
            "condition": "良", "volatility": {"label": "", "score": None},
            "raceStatus": "", "updatedAtEpoch": 0}


def sync_payload():
    return {
        "summaries": [summary(RID1), summary(RID2), summary(BANEI_ID, "帯広")],
        "details": [detail(RID1), detail(RID2), detail(BANEI_ID, "帯広")],
        "odds_current": [{"race_id": RID1, "horse_no": 1, "win_odds": 2.4}],
        "meta": {"race_count": 3, "sync_date": DATE},
    }


def build_to(payload, out, **kw):
    model = b.detect_model(payload)
    return b.build(model, Path(out), "2026-11-23T00:00:00+09:00", **kw)


class StaticApiBuildTests(unittest.TestCase):
    def test_sync_payload_builds_day_and_race_packs(self):
        with tempfile.TemporaryDirectory() as td:
            result = build_to(sync_payload(), td)
            self.assertEqual(result["races"], 2)
            self.assertEqual(result["details"], 2)
            self.assertEqual(result["missing"], [])
            day = json.loads((Path(td) / "day" / f"{DATE}.json").read_text())
            self.assertEqual(day["raceCount"], 2)
            body = json.loads((Path(td) / "race" / f"{RID1}.json").read_text())
            self.assertEqual(body["detail"]["predictionMarks"][0]["mark"], "◎")
            self.assertTrue(body["detail"]["recommendedBets"])
            self.assertNotIn("massFeatureSnapshot", body["detail"])
            # odds rows lose their race_id, mirroring the API shape
            self.assertEqual(body["odds"], [{"horse_no": 1, "win_odds": 2.4}])
            self.assertTrue(body["analysis_ready"])

    def test_banei_excluded_everywhere(self):
        with tempfile.TemporaryDirectory() as td:
            result = build_to(sync_payload(), td)
            self.assertEqual(result["skippedBanei"], 2)  # summary + detail
            self.assertFalse((Path(td) / "race" / f"{BANEI_ID}.json").exists())
            day = json.loads((Path(td) / "day" / f"{DATE}.json").read_text())
            self.assertNotIn(BANEI_ID, [r["id"] for r in day["races"]])

    def test_wrapped_sync_rows_propagate_updated_at(self):
        payload = sync_payload()
        payload["details"] = [
            {"race_id": d["id"], "payload": d, "updated_at": 123,
             "analysis_ready": True} for d in payload["details"]]
        with tempfile.TemporaryDirectory() as td:
            build_to(payload, td)
            body = json.loads((Path(td) / "race" / f"{RID1}.json").read_text())
            self.assertEqual(body["detail_updated_at"], 123)

    def test_official_snapshot_shape_detected(self):
        payload = {"date": DATE, "results": [
            {"id": RID1, "detail": {
                "summary": {"race_id": RID1, "race_date": DATE,
                            "circuit": "中央", "track": "東京", "race_no": 1,
                            "start_time": "10:00", "title": "1R",
                            "surface": "芝", "distance": 1600,
                            "weather": "晴", "condition": "良",
                            "volatility_label": "", "volatility_score": None,
                            "race_status": "", "updated_at": 0},
                "detail": detail(RID1), "odds": [],
                "analysis_ready": True, "detail_updated_at": 7}}]}
        with tempfile.TemporaryDirectory() as td:
            result = build_to(payload, td)
            self.assertEqual((result["races"], result["details"]), (1, 1))
            body = json.loads((Path(td) / "race" / f"{RID1}.json").read_text())
            self.assertEqual(body["detail_updated_at"], 7)

    def test_day_response_shape_detected(self):
        payload = {"date": DATE, "races": [summary(RID1)],
                   "details": [detail(RID1)]}
        with tempfile.TemporaryDirectory() as td:
            result = build_to(payload, td)
            self.assertEqual((result["races"], result["details"]), (1, 1))

    def test_merge_existing_overlays_delta_without_shrinking_day(self):
        with tempfile.TemporaryDirectory() as td:
            build_to(sync_payload(), td)
            # Delta: only race 2 changed (new mark), plus odds-only rows
            # for race 1 whose detail is not in the delta.
            delta = {"summaries": [summary(RID1), summary(RID2)],
                     "details": [detail(RID2, mark="○")],
                     "odds_current": [{"race_id": RID1, "horse_no": 2,
                                       "win_odds": 9.9}],
                     "meta": {"sync_date": DATE, "live_delta": True}}
            model = b.detect_model(delta)
            base = b.model_from_existing_packs(Path(td), DATE)
            merged = b.merge_models(base, model)
            result = b.build(merged, Path(td), "2026-11-23T01:00:00+09:00")
            self.assertEqual(result["races"], 2)
            self.assertEqual(result["details"], 2)
            body2 = json.loads((Path(td) / "race" / f"{RID2}.json").read_text())
            self.assertEqual(body2["detail"]["predictionMarks"][0]["mark"], "○")
            body1 = json.loads((Path(td) / "race" / f"{RID1}.json").read_text())
            self.assertEqual(body1["detail"]["predictionMarks"][0]["mark"], "◎")
            self.assertEqual(body1["odds"], [{"horse_no": 2, "win_odds": 9.9}])

    def test_unrecognized_shape_rejected(self):
        with self.assertRaises(ValueError):
            b.detect_model({"hello": "world"})


PAYOUTS = [{"type": "単勝", "combination": "1", "amount": 250},
           {"type": "複勝", "combination": "1", "amount": 110}]


def final_result(order=(1, 2), payouts=None, source="NAR公式競走成績"):
    return {"status": "確定",
            "finishers": [{"horseNumber": n, "finish": i + 1}
                          for i, n in enumerate(order)],
            "payouts": list(payouts) if payouts else [],
            "source": source}


def detail_with_result(rid, result):
    d = detail(rid)
    d["result"] = result
    return d


def payload_with_result(rid, result):
    return {"summaries": [summary(rid)],
            "details": [detail_with_result(rid, result)],
            "meta": {"sync_date": DATE}}


class PayoutCarryOverTests(unittest.TestCase):
    def test_payouts_carried_over_onto_payoutless_final_result(self):
        with tempfile.TemporaryDirectory() as td:
            build_to(payload_with_result(RID1, final_result(payouts=PAYOUTS)), td)
            # A later facts-lane build carries the same final result
            # (same finishers) but no payout table and no source.
            incoming = final_result(payouts=[], source=None)
            model = b.detect_model(payload_with_result(RID1, incoming))
            healed = b.carry_over_payouts(model, Path(td))
            self.assertEqual(healed, [RID1])
            result = model.details[RID1]["result"]
            self.assertEqual(result["payouts"], PAYOUTS)
            self.assertEqual(result["source"], "NAR公式競走成績")
            # And the graft survives the write: the rebuilt pack still
            # shows the payouts.
            b.build(model, Path(td), "2026-11-23T02:00:00+09:00")
            body = json.loads((Path(td) / "race" / f"{RID1}.json").read_text())
            self.assertEqual(body["detail"]["result"]["payouts"], PAYOUTS)

    def test_payouts_not_grafted_when_finish_order_differs(self):
        with tempfile.TemporaryDirectory() as td:
            build_to(payload_with_result(RID1, final_result(payouts=PAYOUTS)), td)
            # A corrected result (different winner) must not inherit
            # the stale payout table.
            model = b.detect_model(payload_with_result(
                RID1, final_result(order=(2, 1), payouts=[], source=None)))
            self.assertEqual(b.carry_over_payouts(model, Path(td)), [])
            self.assertEqual(model.details[RID1]["result"]["payouts"], [])

    def test_incoming_payouts_always_win(self):
        with tempfile.TemporaryDirectory() as td:
            build_to(payload_with_result(RID1, final_result(payouts=PAYOUTS)), td)
            own = [{"type": "単勝", "combination": "1", "amount": 260}]
            model = b.detect_model(payload_with_result(
                RID1, final_result(payouts=own)))
            self.assertEqual(b.carry_over_payouts(model, Path(td)), [])
            self.assertEqual(model.details[RID1]["result"]["payouts"], own)

    def test_no_graft_when_prior_result_not_final(self):
        with tempfile.TemporaryDirectory() as td:
            provisional = final_result(payouts=PAYOUTS)
            provisional["status"] = "速報"
            build_to(payload_with_result(RID1, provisional), td)
            model = b.detect_model(payload_with_result(
                RID1, final_result(payouts=[], source=None)))
            self.assertEqual(b.carry_over_payouts(model, Path(td)), [])
            self.assertEqual(model.details[RID1]["result"]["payouts"], [])


NONFINISHERS = [{"horseNumber": 3, "name": "丙", "finish": 0,
                 "finishLabel": "除外", "status": "除外", "marginText": "",
                 "bodyWeight": 462, "bodyWeightChange": -3}]


def rich_result(order=(1, 2)):
    """The result-lane shape: full finisher fields, nonFinishers,
    weather / condition / laps alongside the finish order."""
    return {"status": "確定",
            "finishers": [
                {"horseNumber": n, "finish": i + 1,
                 "finishLabel": f"{i + 1}着", "frameNumber": n,
                 "name": "甲" if n == 1 else "乙",
                 "timeSeconds": 90.0 + i, "marginText": "",
                 "cornerPositions": [1, 1], "winOdds": 2.5,
                 "popularity": 1, "bodyWeight": 500,
                 "bodyWeightChange": 0, "last3FSeconds": 36.0}
                for i, n in enumerate(order)],
            "payouts": list(PAYOUTS), "source": "NAR公式競走成績",
            "nonFinishers": [dict(x) for x in NONFINISHERS],
            "raceLapTimes": [12.5, 11.9], "weather": "晴",
            "condition": "良", "sourceUrl": "https://example.invalid/r"}


def slim_result(order=(1, 2)):
    """The facts-lane slim shape: same finish order, finishers
    reduced to number / placing / time, no nonFinishers, no
    weather / laps (2026-12-03 lane-direct full build)."""
    return {"status": "確定",
            "finishers": [
                {"horseNumber": n, "finish": i + 1, "frameNumber": n,
                 "name": "甲" if n == 1 else "乙",
                 "timeSeconds": 90.0 + i, "cornerPositions": [1, 1]}
                for i, n in enumerate(order)],
            "payouts": list(PAYOUTS), "source": "NAR公式競走成績"}


class ResultEnrichmentCarryOverTests(unittest.TestCase):
    def test_slim_final_result_regains_nonfinishers_and_fields(self):
        with tempfile.TemporaryDirectory() as td:
            build_to(payload_with_result(RID1, rich_result()), td)
            model = b.detect_model(payload_with_result(RID1, slim_result()))
            healed = b.carry_over_result_enrichment(model, Path(td))
            self.assertEqual(healed, [RID1])
            result = model.details[RID1]["result"]
            self.assertEqual(result["nonFinishers"], NONFINISHERS)
            self.assertEqual(result["raceLapTimes"], [12.5, 11.9])
            self.assertEqual(result["weather"], "晴")
            self.assertEqual(result["condition"], "良")
            fin = result["finishers"][0]
            self.assertEqual(fin["finishLabel"], "1着")
            self.assertEqual(fin["winOdds"], 2.5)
            self.assertEqual(fin["bodyWeight"], 500)
            self.assertEqual(fin["last3FSeconds"], 36.0)
            # The graft survives the write.
            b.build(model, Path(td), "2026-11-23T02:00:00+09:00")
            body = json.loads((Path(td) / "race" / f"{RID1}.json").read_text())
            self.assertEqual(body["detail"]["result"]["nonFinishers"],
                             NONFINISHERS)

    def test_no_fill_when_finish_order_differs(self):
        with tempfile.TemporaryDirectory() as td:
            build_to(payload_with_result(RID1, rich_result()), td)
            model = b.detect_model(payload_with_result(
                RID1, slim_result(order=(2, 1))))
            self.assertEqual(b.carry_over_result_enrichment(model, Path(td)), [])
            self.assertNotIn("nonFinishers", model.details[RID1]["result"])

    def test_incoming_values_never_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            build_to(payload_with_result(RID1, rich_result()), td)
            incoming = slim_result()
            own = [{"horseNumber": 3, "name": "丙", "finish": 0,
                    "finishLabel": "取消", "status": "取消"}]
            incoming["nonFinishers"] = own
            incoming["finishers"][0]["marginText"] = "大差"
            model = b.detect_model(payload_with_result(RID1, incoming))
            b.carry_over_result_enrichment(model, Path(td))
            result = model.details[RID1]["result"]
            self.assertEqual(result["nonFinishers"], own)
            self.assertEqual(result["finishers"][0]["marginText"], "大差")

    def test_no_fill_when_prior_result_not_final(self):
        with tempfile.TemporaryDirectory() as td:
            provisional = rich_result()
            provisional["status"] = "速報"
            build_to(payload_with_result(RID1, provisional), td)
            model = b.detect_model(payload_with_result(RID1, slim_result()))
            self.assertEqual(b.carry_over_result_enrichment(model, Path(td)), [])
            self.assertNotIn("nonFinishers", model.details[RID1]["result"])

    def test_no_fill_when_incoming_result_not_final(self):
        with tempfile.TemporaryDirectory() as td:
            build_to(payload_with_result(RID1, rich_result()), td)
            incoming = slim_result()
            incoming["status"] = "速報"
            model = b.detect_model(payload_with_result(RID1, incoming))
            self.assertEqual(b.carry_over_result_enrichment(model, Path(td)), [])
            self.assertNotIn("nonFinishers", model.details[RID1]["result"])


if __name__ == "__main__":
    unittest.main()
