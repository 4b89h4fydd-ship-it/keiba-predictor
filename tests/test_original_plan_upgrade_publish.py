"""Original-plan upgrade (2026-12-15): the one-time re-issue of a
forecast frozen with the issued-probability recommended plan.

By user order the recommended plan (recommendedBets / preRaceBet)
is built from the ORIGINAL marks' probability — the fourPillar
block's stored probability (the original model's, averaged with
the market where the original dealt its marks from that blend) —
not from the issued probability. New publications source the plan
from the stored original block when the incoming detail carries
one; a race already frozen with the issued-probability plan is
re-issued exactly once, stamped kind "original-plan-upgrade",
with ONLY the plan blocks rebuilt. The forecast, probabilities,
marks and the unified product stay byte-for-byte the stored ones.

These tests pin the qualification matrix of
_original_plan_upgrade_info, the surgical property of
_apply_original_plan_upgrade, the exactly-once property, the
fail-closed behaviour, the _original_plan_probabilities reader,
and the build-level gate in build_publish_detail.
"""
from __future__ import annotations

import copy
from datetime import datetime
from unittest import TestCase
from zoneinfo import ZoneInfo

from rewrite.output.api_shape import MODEL_VERSION
from scripts.arvexq_rewrite_publish import (
    _apply_original_plan_upgrade, _canonical_receipt,
    _original_plan_probabilities, _original_plan_upgrade_info,
    _recommended_plan, _restore_pristine_sidecar, build_publish_detail)

JST = ZoneInfo("Asia/Tokyo")
RACE_ID = "nar-2026-12-16-川崎-01"
DATE = "2026-12-16"
POST = "15:00"
PUBLISHED_AT = "2026-12-16T09:05:00+09:00"
NOW = datetime(2026, 12, 16, 10, 0, tzinfo=JST)  # 300 min before post
NAMES = {n: f"馬{n}" for n in range(1, 9)}
# Issued (market-basis) vector: 1 is the clear favourite.
ISSUED_WIN = {1: 0.40, 2: 0.20, 3: 0.12, 4: 0.08,
              5: 0.06, 6: 0.05, 7: 0.05, 8: 0.04}
# Original vector: 5 stands on top instead.
FP_PROBS = {5: 0.38, 1: 0.22, 3: 0.12, 2: 0.09,
            4: 0.07, 6: 0.05, 7: 0.04, 8: 0.03}
MARKET_MARKS = {1: "◎", 2: "○", 3: "▲", 4: "△"}


def stored_detail(*, with_fp=True, fp_probs=None, plan=None,
                  revision=None, post=POST) -> dict:
    horses = [{"horseNumber": n, "name": NAMES[n]} for n in range(1, 9)]
    stored_plan = plan if plan is not None else _recommended_plan(
        RACE_ID, dict(ISSUED_WIN))
    unified = {
        "version": "arvexq-unified-live-v1",
        "raceId": RACE_ID,
        "modelVersion": MODEL_VERSION,
        "roster": [{"horseNumber": n, "name": NAMES[n]}
                   for n in range(1, 9)],
        "marks": [{"horseNumber": n, "markSymbol": MARKET_MARKS.get(n, ""),
                   "winProbability": ISSUED_WIN[n]} for n in range(1, 9)],
        "diagnosis": [{"horseNumber": n, "winProbability": ISSUED_WIN[n],
                       "top3Probability": 0.5} for n in range(1, 9)],
        "ticketPlan": {"status": "参考候補", "items": [],
                       "winExpectedValues": [], "suppressed": {}},
    }
    unified["receiptSha256"] = _canonical_receipt(unified)
    marker = {
        "modelVersion": MODEL_VERSION,
        "publishedAt": PUBLISHED_AT,
        "firstPublishedAt": PUBLISHED_AT,
        "receiptSha256": unified["receiptSha256"],
        "abilityLane": "oddsfree-nar-v2",
    }
    if revision is not None:
        marker["revision"] = revision
    detail = {
        "id": RACE_ID, "date": DATE, "scheduledStartTime": post,
        "predictionStatus": "ready",
        "predictionModelVersion": MODEL_VERSION,
        "horses": horses,
        "predictionMarks": [{"horseNumber": n,
                             "mark": MARKET_MARKS.get(n, "")}
                            for n in range(1, 9)],
        "unifiedForecast": unified,
        "recommendedBets": copy.deepcopy(stored_plan),
        "preRaceBet": {
            "raceId": RACE_ID, "fixedAt": PUBLISHED_AT,
            "fixedBeforePost": True, "fixedMinutesBeforePost": 355,
            "decision": "推奨", "items": copy.deepcopy(stored_plan),
            "modelVersion": MODEL_VERSION,
            "lockPolicy": "arvexq-rewrite-preoff-original-v1",
            "captureStatus": "captured",
        },
        "prediction": {
            "stages": {"probability": {"value": {
                "win": {str(n): p for n, p in ISSUED_WIN.items()},
                "top3": {str(n): 0.5 for n in range(1, 9)}}}},
            "recommendedBets": copy.deepcopy(stored_plan),
            "predictionMarks": [{"horseNumber": n,
                                 "mark": MARKET_MARKS.get(n, "")}
                                for n in range(1, 9)],
        },
        "preparedMeta": {"rewritePublish": marker},
    }
    if with_fp:
        probs = fp_probs if fp_probs is not None else FP_PROBS
        detail["fourPillar"] = {
            "version": "original-v2", "marketBlend": True,
            "horses": [{"horseNumber": n, "probability": probs[n],
                        "mark": ""} for n in range(1, 9)],
        }
    return detail


class OriginalPlanProbabilitiesTests(TestCase):
    def test_reads_and_renormalises(self):
        detail = stored_detail(fp_probs={n: FP_PROBS[n] * 2
                                         for n in FP_PROBS})
        win = _original_plan_probabilities(detail)
        self.assertIsNotNone(win)
        self.assertAlmostEqual(sum(win.values()), 1.0)
        self.assertAlmostEqual(win[5], FP_PROBS[5])

    def test_missing_block_returns_none(self):
        self.assertIsNone(
            _original_plan_probabilities(stored_detail(with_fp=False)))

    def test_missing_runner_returns_none(self):
        probs = dict(FP_PROBS)
        del probs[8]
        detail = stored_detail()
        detail["fourPillar"]["horses"] = [
            h for h in detail["fourPillar"]["horses"]
            if h["horseNumber"] != 8]
        self.assertIsNone(_original_plan_probabilities(detail))

    def test_scratched_runner_excluded(self):
        detail = stored_detail()
        detail["horses"][7]["scratched"] = True
        win = _original_plan_probabilities(detail)
        self.assertIsNotNone(win)
        self.assertNotIn(8, win)
        self.assertAlmostEqual(sum(win.values()), 1.0)


class OriginalPlanQualificationTests(TestCase):
    def test_qualifies_on_frozen_market_plan(self):
        info = _original_plan_upgrade_info(stored_detail(), NOW)
        self.assertIsNotNone(info)
        self.assertEqual(info["reason"], "original-plan-upgrade")
        self.assertEqual(info["minutes"], 300)
        plan = {(b["kind"], tuple(tuple(c) for c in b["combos"]))
                for b in info["plan"]}
        self.assertIn(("複勝", ((5,),)), plan)
        self.assertIn(("ワイド", ((5, 1), (5, 3))), plan)

    def test_no_original_block_never_qualifies(self):
        self.assertIsNone(_original_plan_upgrade_info(
            stored_detail(with_fp=False), NOW))

    def test_already_original_basis_never_qualifies(self):
        plan = _recommended_plan(RACE_ID, dict(FP_PROBS))
        self.assertIsNone(_original_plan_upgrade_info(
            stored_detail(plan=plan), NOW))

    def test_reshaped_plan_never_qualifies(self):
        plan = _recommended_plan(RACE_ID, dict(ISSUED_WIN))
        plan[1]["combos"] = [[1, 2]]  # hand-narrowed wide
        self.assertIsNone(_original_plan_upgrade_info(
            stored_detail(plan=plan), NOW))

    def test_existing_upgrade_revision_blocks(self):
        revision = {"kind": "original-plan-upgrade",
                    "reason": "original-plan-upgrade",
                    "revisedAt": "2026-12-16T09:35:00+09:00",
                    "revisionCount": 1}
        self.assertIsNone(_original_plan_upgrade_info(
            stored_detail(revision=revision), NOW))

    def test_inside_sixty_minutes_never_qualifies(self):
        now = datetime(2026, 12, 16, 14, 1, tzinfo=JST)  # 59 min
        self.assertIsNone(_original_plan_upgrade_info(
            stored_detail(), now))

    def test_exactly_sixty_minutes_qualifies(self):
        now = datetime(2026, 12, 16, 14, 0, tzinfo=JST)  # 60 min
        self.assertIsNotNone(_original_plan_upgrade_info(
            stored_detail(), now))

    def test_missing_stages_never_qualifies(self):
        detail = stored_detail()
        del detail["prediction"]["stages"]
        self.assertIsNone(_original_plan_upgrade_info(detail, NOW))


class RecommendedPlanKindsTests(TestCase):
    """2026-12-22 user order: the plan is 複勝・ワイド only.

    Even a vector whose ◎ stands far above the rest (the old
    conditional-trifecta gate: win ≥ 35% and ≥ 15 points over ○)
    must not add a 3連単 item."""

    def test_dominant_favourite_still_gets_no_trifecta(self):
        plan = _recommended_plan(RACE_ID, dict(ISSUED_WIN))
        self.assertEqual([b["kind"] for b in plan], ["複勝", "ワイド"])

    def test_original_vector_plan_is_place_and_wide_only(self):
        plan = _recommended_plan(RACE_ID, dict(FP_PROBS))
        self.assertEqual([b["kind"] for b in plan], ["複勝", "ワイド"])


class OriginalPlanApplyTests(TestCase):
    def _upgrade(self, detail=None):
        detail = detail if detail is not None else stored_detail()
        info = _original_plan_upgrade_info(detail, NOW)
        self.assertIsNotNone(info)
        info["receipt"] = detail["unifiedForecast"]["receiptSha256"]
        return detail, _apply_original_plan_upgrade(
            detail, info, NOW.isoformat(timespec="seconds"))

    def test_plan_rebuilt_from_original_everywhere(self):
        _old, upgraded = self._upgrade()
        self.assertIsNotNone(upgraded)
        new, _receipt = upgraded
        expected = _recommended_plan(RACE_ID, dict(FP_PROBS))
        self.assertEqual(new["recommendedBets"], expected)
        self.assertEqual(new["prediction"]["recommendedBets"], expected)
        self.assertEqual(new["preRaceBet"]["items"], expected)
        self.assertEqual(new["preRaceBet"]["fixedAt"],
                         NOW.isoformat(timespec="seconds"))
        self.assertEqual(new["preRaceBet"]["fixedMinutesBeforePost"], 300)
        self.assertEqual(new["preRaceBet"]["decision"], "推奨")

    def test_forecast_and_marks_byte_identical(self):
        old, (new, receipt) = self._upgrade()
        self.assertEqual(new["unifiedForecast"], old["unifiedForecast"])
        self.assertEqual(receipt, old["unifiedForecast"]["receiptSha256"])
        self.assertEqual(new["predictionMarks"], old["predictionMarks"])
        self.assertEqual(new["prediction"]["stages"],
                         old["prediction"]["stages"])
        self.assertEqual(new["horses"], old["horses"])
        self.assertEqual(new["fourPillar"], old["fourPillar"])

    def test_revision_stamped_and_first_publication_preserved(self):
        old, (new, _receipt) = self._upgrade()
        marker = new["preparedMeta"]["rewritePublish"]
        self.assertEqual(marker["firstPublishedAt"], PUBLISHED_AT)
        revision = marker["revision"]
        self.assertEqual(revision["kind"], "original-plan-upgrade")
        self.assertEqual(revision["reason"], "original-plan-upgrade")
        self.assertEqual(revision["revisionCount"], 1)
        self.assertEqual(revision["previousReceiptSha256"],
                         old["unifiedForecast"]["receiptSha256"])

    def test_exactly_once(self):
        _old, (new, _receipt) = self._upgrade()
        self.assertIsNone(_original_plan_upgrade_info(new, NOW))

    def test_apply_fails_closed_without_unified(self):
        detail = stored_detail()
        info = _original_plan_upgrade_info(detail, NOW)
        self.assertIsNotNone(info)
        del detail["unifiedForecast"]
        self.assertIsNone(_apply_original_plan_upgrade(
            detail, info, NOW.isoformat(timespec="seconds")))


def _sidecar(*, mangled=False):
    from hashlib import sha256
    import json as _json
    sidecar = {"version": "master-18-factor-shadow-v1",
               "status": "ok",
               "capturedAt": "2026-12-16T09:05:00+09:00",
               "runners": [{"horseNumber": 2, "score100": 55.5}],
               "ticketStyles": []}
    sidecar["contentSha256"] = sha256(_json.dumps(
        sidecar, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False).encode("utf-8")).hexdigest()
    if mangled:
        sidecar["runners"] = [{"horseNumber": 2, "score100": 55.6}]
    return sidecar


class OriginalPlanSidecarRestoreTests(TestCase):
    """The publish loop's pristine-sidecar restore must not strand
    an original-plan re-issue whose sidecar is intact: the seal
    store is per-run in CI, so consulting it for a sidecar whose
    own digest already verifies failed every qualifying race
    with local-snapshot-not-found (production, 2026-12-15)."""

    def _upgraded_with_sidecar(self, sidecar):
        _old, upgraded = OriginalPlanApplyTests()._upgrade()
        new, _receipt = upgraded
        new["masterAnalysis"] = sidecar
        return new

    def test_verified_sidecar_needs_no_snapshot(self):
        new = self._upgraded_with_sidecar(_sidecar())
        ok, reason = _restore_pristine_sidecar(new)
        self.assertTrue(ok)
        self.assertEqual(reason, "sidecar-already-verified")

    def test_mangled_sidecar_still_fails_closed(self):
        new = self._upgraded_with_sidecar(_sidecar(mangled=True))
        ok, reason = _restore_pristine_sidecar(new)
        self.assertFalse(ok)
        self.assertEqual(reason, "local-snapshot-not-found")


class OriginalPlanBuildGateTests(TestCase):
    def test_build_reissues_frozen_market_plan(self):
        detail = stored_detail()
        summary = {"race_id": RACE_ID, "id": RACE_ID}
        new, receipt = build_publish_detail(
            copy.deepcopy(detail), summary, NOW)
        self.assertIsNotNone(new)
        expected = _recommended_plan(RACE_ID, dict(FP_PROBS))
        self.assertEqual(new["recommendedBets"], expected)
        self.assertEqual(new["preRaceBet"]["items"], expected)
        revision = new["preparedMeta"]["rewritePublish"]["revision"]
        self.assertEqual(revision["kind"], "original-plan-upgrade")
        # The unified product (and its receipt) never moved.
        self.assertEqual(receipt, detail["unifiedForecast"]["receiptSha256"])
        self.assertEqual(new["unifiedForecast"], detail["unifiedForecast"])
        self.assertEqual(new["predictionMarks"], detail["predictionMarks"])

    def test_build_leaves_plan_alone_without_original_block(self):
        detail = stored_detail(with_fp=False)
        new, reason = build_publish_detail(
            copy.deepcopy(detail), {"race_id": RACE_ID, "id": RACE_ID}, NOW)
        self.assertIsNone(new)
        self.assertTrue(str(reason).startswith("frozen:"), reason)

    def test_build_leaves_original_basis_plan_alone(self):
        plan = _recommended_plan(RACE_ID, dict(FP_PROBS))
        detail = stored_detail(plan=plan)
        new, reason = build_publish_detail(
            copy.deepcopy(detail), {"race_id": RACE_ID, "id": RACE_ID}, NOW)
        self.assertIsNone(new)
        self.assertTrue(str(reason).startswith("frozen:"), reason)
