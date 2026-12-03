"""Static API pack builder: career history carry-over guard.

Regression for the 2026-11-27 truncation: the packs published in
the morning carried full career histories (one horse with 65 stored
runs), but a 09:43 JST full build from a daytime refresh payload —
whose collection had only re-fetched the recent-form view — cut 122
horses to exactly five stored runs, and the career readiness stamps
followed the thinner data down.  Career history is accumulated
fact: a build must never let a horse's stored past-run lists (or
the audit describing them) shrink below what the race's own
existing pack already holds, must never replace an incoming list
that is at least as rich, and must not invent history for races
whose pack never carried it.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts import arvexq_static_api_build as b

DATE = "2026-11-27"
RID1 = f"nar-{DATE}-名古屋-03"
RID2 = f"nar-{DATE}-名古屋-04"


def runs(n, tag):
    return [{"date": f"2026-01-{i + 1:02d}", "tag": tag} for i in range(n)]


def summary(rid):
    return {"id": rid, "date": DATE, "circuit": "地方", "track": "名古屋",
            "raceNumber": 3, "startTime": "11:00", "title": "3R",
            "surface": "ダート", "distance": 1400, "weather": "晴",
            "condition": "良", "volatility": {"label": "", "score": None},
            "raceStatus": "", "updatedAtEpoch": 0}


def rich_detail(rid):
    return {
        "id": rid, "date": DATE, "track": "名古屋", "raceNumber": 3,
        "horses": [
            {"horseNumber": 1, "name": "甲",
             "allPastRuns": runs(45, "full"),
             "_careerHistoryAudit": {"observedRuns": 45,
                                     "reportedStarts": 45}},
            {"horseNumber": 2, "name": "乙",
             "allPastRuns": runs(7, "full"),
             "_careerHistoryAudit": {"observedRuns": 7,
                                     "reportedStarts": 7}},
        ],
        "preparedMeta": {"diagnosisReady": True},
    }


def thin_detail(rid):
    """A refresh payload detail carrying only the recent-form view."""
    return {
        "id": rid, "date": DATE, "track": "名古屋", "raceNumber": 3,
        "horses": [
            {"horseNumber": 1, "name": "甲",
             "allPastRuns": runs(5, "recent"),
             "_careerHistoryAudit": {"observedRuns": 5,
                                     "reportedStarts": 45}},
            {"horseNumber": 2, "name": "乙",
             "allPastRuns": runs(5, "recent"),
             "_careerHistoryAudit": {"observedRuns": 5,
                                     "reportedStarts": 7}},
        ],
        "preparedMeta": {"diagnosisReady": True},
    }


def sync_payload(details):
    return {"summaries": [summary(d["id"]) for d in details],
            "details": details, "odds_current": []}


def read_pack(out_dir, rid):
    body = json.loads((Path(out_dir) / "race" / f"{rid}.json")
                      .read_text(encoding="utf-8"))
    return body["detail"]


class CareerCarryoverTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name) / "packs"

    def tearDown(self):
        self._tmp.cleanup()

    def _seed_existing(self, details):
        model = b.model_from_sync_payload(sync_payload(details))
        b.build(model, self.out, "2026-11-27T07:00:00+09:00")

    def test_full_build_never_shrinks_stored_history(self):
        self._seed_existing([rich_detail(RID1)])
        incoming = b.model_from_sync_payload(
            sync_payload([thin_detail(RID1)]))
        healed = b.carry_over_career_history(incoming, self.out)
        self.assertEqual(healed, [RID1])
        b.build(incoming, self.out, "2026-11-27T12:00:00+09:00")
        detail = read_pack(self.out, RID1)
        by_no = {h["horseNumber"]: h for h in detail["horses"]}
        self.assertEqual(len(by_no[1]["allPastRuns"]), 45)
        self.assertEqual(by_no[1]["allPastRuns"][0]["tag"], "full")
        self.assertEqual(by_no[1]["_careerHistoryAudit"]["observedRuns"], 45)
        self.assertEqual(len(by_no[2]["allPastRuns"]), 7)

    def test_richer_incoming_history_is_kept(self):
        self._seed_existing([thin_detail(RID1)])
        incoming = b.model_from_sync_payload(
            sync_payload([rich_detail(RID1)]))
        healed = b.carry_over_career_history(incoming, self.out)
        self.assertEqual(healed, [])
        detail = incoming.details[RID1]
        by_no = {h["horseNumber"]: h for h in detail["horses"]}
        self.assertEqual(len(by_no[1]["allPastRuns"]), 45)
        self.assertEqual(by_no[1]["allPastRuns"][0]["tag"], "full")

    def test_race_without_published_history_stays_bare(self):
        bare_seed = thin_detail(RID2)
        for h in bare_seed["horses"]:
            h.pop("allPastRuns")
            h.pop("_careerHistoryAudit")
        self._seed_existing([bare_seed])
        bare = thin_detail(RID2)
        for h in bare["horses"]:
            h.pop("allPastRuns")
            h.pop("_careerHistoryAudit")
        incoming = b.model_from_sync_payload(sync_payload([bare]))
        healed = b.carry_over_career_history(incoming, self.out)
        self.assertEqual(healed, [])
        detail = incoming.details[RID2]
        for h in detail["horses"]:
            self.assertNotIn("allPastRuns", h)


if __name__ == "__main__":
    unittest.main()


AUDIT_VERSION = "arvexq-career-coverage-v1"
READINESS_VERSION = "arvexq-career-readiness-v1"


def some_dates(n):
    from datetime import date as _date, timedelta
    start = _date(2026, 1, 5)
    return [(start + timedelta(days=25 * i)).isoformat() for i in range(n)]


def full_runs(dates):
    return [{"date": d, "finish": 2, "fieldSize": 10} for d in dates]


def full_audit(dates):
    return {"version": AUDIT_VERSION, "requestedAtRaceDate": DATE,
            "reportedStarts": len(dates), "observedRuns": len(dates),
            "complete": True, "failedProviders": []}


def full_evidence(dates):
    return {"asOfRaceDate": DATE, "startDates": sorted(dates)}


def full_horse(no, name, dates):
    return {"horseNumber": no, "name": name,
            "allPastRuns": full_runs(dates),
            "recentRaces": full_runs(dates[:5]),
            "_careerHistoryAudit": full_audit(dates),
            "careerStartEvidence": full_evidence(dates)}


def rich_detail_with_evidence(rid, dates_by_horse):
    horses = [full_horse(no, name, dates)
              for no, (name, dates) in enumerate(dates_by_horse, start=1)]
    return {"id": rid, "date": DATE, "track": "名古屋", "raceNumber": 3,
            "horses": horses, "preparedMeta": {"diagnosisReady": True}}


def stale_blocked_readiness(blocked, complete=0):
    return {"version": READINESS_VERSION, "ready": False,
            "status": "fetching", "activeHorses": 2,
            "completeHorses": complete, "debutClassNoStarts": 0,
            "blockedHorses": blocked}


def thin_detail_with_stale_readiness(rid, dates_by_horse):
    """A daytime refresh payload detail: five recent runs per horse
    plus the readiness summary computed from that thin view."""
    horses = []
    blocked = []
    for no, (name, dates) in enumerate(dates_by_horse, start=1):
        thin = dates[:5]
        horses.append({"horseNumber": no, "name": name,
                       "allPastRuns": full_runs(thin),
                       "recentRaces": full_runs(thin),
                       "_careerHistoryAudit": {"observedRuns": len(thin),
                                               "reportedStarts": len(dates)}})
        blocked.append({"horseNumber": no, "name": name,
                        "state": "partially-acquired",
                        "reason": "fewer-runs-than-reported-starts",
                        "reportedStarts": len(dates),
                        "observedRuns": len(thin)})
    return {"id": rid, "date": DATE, "track": "名古屋", "raceNumber": 3,
            "horses": horses, "preparedMeta": {"diagnosisReady": True},
            "careerReadiness": stale_blocked_readiness(blocked)}


class CareerReadinessRefreshTest(unittest.TestCase):
    """主因C: restored history must re-derive the readiness summary.

    Regression for 2026-12-01 大井8R・金沢6R: the packs carried a
    complete audit (reported == observed) next to a stale blocked
    ``careerReadiness`` computed from the thin five-run view
    (observed=5).  ``carry_over_career_history`` alone restores the
    facts; ``refresh_career_readiness`` must re-derive the summary
    from the assembled detail before the pack is written.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name) / "packs"

    def tearDown(self):
        self._tmp.cleanup()

    def _seed_existing(self, details):
        model = b.model_from_sync_payload(sync_payload(details))
        b.build(model, self.out, "2026-11-27T07:00:00+09:00")

    def test_stale_blocked_readiness_is_rederived_after_carryover(self):
        dates1, dates2 = some_dates(12), some_dates(7)
        pairs = [("甲", dates1), ("乙", dates2)]
        self._seed_existing([rich_detail_with_evidence(RID1, pairs)])
        incoming = b.model_from_sync_payload(
            sync_payload([thin_detail_with_stale_readiness(RID1, pairs)]))
        healed = b.carry_over_career_history(incoming, self.out)
        self.assertEqual(healed, [RID1])
        refreshed = b.refresh_career_readiness(incoming)
        self.assertEqual(refreshed, [RID1])
        detail = incoming.details[RID1]
        readiness = detail["careerReadiness"]
        self.assertTrue(readiness["ready"])
        self.assertEqual(readiness["completeHorses"], 2)
        self.assertEqual(readiness["blockedHorses"], [])
        self.assertTrue(detail["preparedMeta"]["careerReady"])
        b.build(incoming, self.out, "2026-11-27T12:00:00+09:00")
        published = read_pack(self.out, RID1)
        self.assertTrue(published["careerReadiness"]["ready"])
        self.assertEqual(published["careerReadiness"]["completeHorses"], 2)

    def test_genuinely_unverified_horse_stays_blocked(self):
        # 主因B guard: a horse with no runs and an audit that cannot
        # report its starts must stay blocked after the refresh,
        # while its fully-evidenced stablemate is unblocked.
        dates = some_dates(6)
        no_history_audit = {"version": AUDIT_VERSION,
                            "requestedAtRaceDate": DATE,
                            "reportedStarts": None, "observedRuns": 0,
                            "complete": False, "failedProviders": []}
        detail = {"id": RID1, "date": DATE, "track": "名古屋",
                  "raceNumber": 3, "title": "3歳以上 C2",
                  "horses": [full_horse(1, "甲", dates),
                             {"horseNumber": 2, "name": "乙",
                              "_careerHistoryAudit": no_history_audit}],
                  "preparedMeta": {"diagnosisReady": True},
                  "careerReadiness": stale_blocked_readiness([
                      {"horseNumber": 1, "name": "甲",
                       "state": "partially-acquired",
                       "reason": "fewer-runs-than-reported-starts",
                       "reportedStarts": 6, "observedRuns": 5},
                      {"horseNumber": 2, "name": "乙",
                       "state": "acquisition-unverified",
                       "reason": "reported-starts-unknown",
                       "reportedStarts": None, "observedRuns": 0}])}
        model = b.model_from_sync_payload(sync_payload([detail]))
        refreshed = b.refresh_career_readiness(model)
        self.assertEqual(refreshed, [RID1])
        readiness = model.details[RID1]["careerReadiness"]
        self.assertFalse(readiness["ready"])
        self.assertEqual(readiness["completeHorses"], 1)
        self.assertEqual([h["horseNumber"]
                          for h in readiness["blockedHorses"]], [2])
        self.assertEqual(readiness["blockedHorses"][0]["reason"],
                         "reported-starts-unknown")

    def test_refresh_is_idempotent_on_correct_summary(self):
        pairs = [("甲", some_dates(6)), ("乙", some_dates(4))]
        model = b.model_from_sync_payload(
            sync_payload([rich_detail_with_evidence(RID1, pairs)]))
        first = b.refresh_career_readiness(model)
        self.assertEqual(first, [RID1])
        snapshot = json.dumps(model.details[RID1]["careerReadiness"],
                              sort_keys=True)
        second = b.refresh_career_readiness(model)
        self.assertEqual(second, [])
        self.assertEqual(json.dumps(model.details[RID1]["careerReadiness"],
                                    sort_keys=True), snapshot)
        self.assertTrue(model.details[RID1]["careerReadiness"]["ready"])

    def test_refresh_tolerates_empty_roster(self):
        model = b.model_from_sync_payload(sync_payload([
            {"id": RID1, "date": DATE, "track": "名古屋", "raceNumber": 3,
             "horses": [], "preparedMeta": {}}]))
        refreshed = b.refresh_career_readiness(model)
        self.assertEqual(refreshed, [RID1])
        self.assertFalse(model.details[RID1]["careerReadiness"]["ready"])
