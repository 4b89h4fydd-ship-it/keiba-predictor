"""主因B: proven-debutant readiness (AplFreqSum absence proof).

A horse whose career search ran, failed nowhere and observed zero
runs — but no provider could state a total — is blocked as
'reported-starts-unknown'. With a date-bound debutProof (the saved
AplFreqSum data lists the horse as absent) the same horse counts
complete; every weaker evidence shape stays blocked.
"""
import json
import os
import tempfile
import unittest

from arvexq.prediction.career_readiness import assess_career_readiness
from arvexq.prediction.debut_proof import (
    load_absent_map, make_proof, stamp_debut_proofs)

DATE = "2026-10-10"
ROW_ABSENT = "AplFreqSumに当該馬の評価行なし（初出走表示）"
ZERO_STARTS = "AplFreqSumに評価スコアなし（出走歴なし）"


def run(date):
    return {"date": date, "finish": 2, "fieldSize": 10}


def unknown_horse(no, name=None):
    """Career search attempted, nothing found, no total stated."""
    return {"horseNumber": no, "name": name or f"馬{no}",
            "allPastRuns": [],
            "_careerHistoryAudit": {
                "version": "arvexq-career-coverage-v1",
                "requestedAtRaceDate": DATE, "reportedStarts": None,
                "observedRuns": 0, "complete": False,
                "fetchAttempted": True, "evidenceAttempted": True,
                "providersAttempted": ["nar_official",
                                       "netkeiba_verified_career"],
                "failedProviders": [], "failedEvidenceProviders": []}}


def complete_horse(no, dates=("2026-09-01",)):
    rows = [run(d) for d in dates]
    return {"horseNumber": no, "name": f"馬{no}", "allPastRuns": rows,
            "_careerHistoryAudit": {
                "version": "arvexq-career-coverage-v1",
                "requestedAtRaceDate": DATE, "reportedStarts": len(rows),
                "observedRuns": len(rows), "paginationComplete": True,
                "complete": True, "reportedStartsSource": "test",
                "failedProviders": []}}


def race(horses, **kw):
    out = {"id": "nar-2026-10-10-大井-06", "date": DATE, "track": "大井",
           "horses": horses}
    out.update(kw)
    return out


class ProvenDebutantTests(unittest.TestCase):
    def test_unknown_without_proof_stays_blocked(self):
        result = assess_career_readiness(
            race([unknown_horse(1), complete_horse(2)]))
        self.assertFalse(result["ready"])
        self.assertEqual(result["blockedHorses"][0]["name"], "馬1")
        self.assertEqual(result["blockedHorses"][0]["reason"],
                         "reported-starts-unknown")

    def test_proven_debutant_completes_the_race(self):
        detail = race([unknown_horse(1), complete_horse(2)])
        stamped = stamp_debut_proofs(detail, {"1": ROW_ABSENT})
        self.assertEqual(stamped, [1])
        result = assess_career_readiness(detail)
        self.assertTrue(result["ready"])
        self.assertEqual(result["completeHorses"], 2)
        self.assertEqual(result["debutProvenNoStarts"], 1)
        self.assertEqual(result["blockedHorses"], [])

    def test_zero_starts_row_reason_also_proves(self):
        detail = race([unknown_horse(1), complete_horse(2)])
        self.assertEqual(stamp_debut_proofs(detail, {"1": ZERO_STARTS}),
                         [1])
        self.assertTrue(assess_career_readiness(detail)["ready"])

    def test_unrelated_absent_reason_stamps_nothing(self):
        detail = race([unknown_horse(1), complete_horse(2)])
        self.assertEqual(
            stamp_debut_proofs(detail, {"1": "何らかの別の理由"}), [])
        self.assertFalse(assess_career_readiness(detail)["ready"])

    def test_stamp_refuses_a_horse_with_runs(self):
        horse = unknown_horse(1)
        horse["allPastRuns"] = [run("2026-09-01")]
        detail = race([horse, complete_horse(2)])
        self.assertEqual(stamp_debut_proofs(detail, {"1": ROW_ABSENT}),
                         [])

    def test_forged_proof_on_a_runner_stays_blocked(self):
        horse = unknown_horse(1)
        horse["allPastRuns"] = [run("2026-09-01")]
        horse["debutProof"] = make_proof(ROW_ABSENT, DATE)
        result = assess_career_readiness(race([horse, complete_horse(2)]))
        self.assertFalse(result["ready"])

    def test_proof_bound_to_another_date_stays_blocked(self):
        horse = unknown_horse(1)
        horse["debutProof"] = make_proof(ROW_ABSENT, "2026-10-09")
        result = assess_career_readiness(race([horse, complete_horse(2)]))
        self.assertFalse(result["ready"])

    def test_failed_provider_stays_blocked_even_with_proof(self):
        horse = unknown_horse(1)
        horse["_careerHistoryAudit"]["failedProviders"] = ["nar_official"]
        detail = race([horse, complete_horse(2)])
        stamp_debut_proofs(detail, {"1": ROW_ABSENT})
        self.assertFalse(assess_career_readiness(detail)["ready"])

    def test_no_audit_stays_blocked_even_with_proof(self):
        horse = unknown_horse(1)
        del horse["_careerHistoryAudit"]
        horse["debutProof"] = make_proof(ROW_ABSENT, DATE)
        result = assess_career_readiness(race([horse, complete_horse(2)]))
        self.assertFalse(result["ready"])

    def test_banei_is_out_of_scope(self):
        detail = race([unknown_horse(1), complete_horse(2)],
                      id="nar-2026-10-10-帯広-01", track="帯広")
        self.assertEqual(stamp_debut_proofs(detail, {"1": ROW_ABSENT}),
                         [])
        horse = detail["horses"][0]
        horse["debutProof"] = make_proof(ROW_ABSENT, DATE)
        self.assertFalse(assess_career_readiness(detail)["ready"])

    def test_verified_horse_unaffected_by_proof_path(self):
        detail = race([complete_horse(1), complete_horse(2)])
        result = assess_career_readiness(detail)
        self.assertTrue(result["ready"])
        self.assertEqual(result["debutProvenNoStarts"], 0)


class AbsentMapTests(unittest.TestCase):
    def _write_day(self, root):
        day = os.path.join(root, "2026-10-10")
        os.makedirs(os.path.join(day, "nar"))
        with open(os.path.join(day, "course-analysis-targets.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"targets": [{
                "arvexq_race_id": "nar-2026-10-10-大井-06",
                "netkeiba_race_id": "2026101006"}]}, fh)
        with open(os.path.join(day, "nar", "horse-analysis.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"races": {"2026101006": {
                "horses": {},
                "analysis_absent": {"1": ROW_ABSENT}}}}, fh)

    def test_load_absent_map(self):
        with tempfile.TemporaryDirectory() as root:
            self._write_day(root)
            absent = load_absent_map(root, DATE, "nar-2026-10-10-大井-06")
            self.assertEqual(absent, {"1": ROW_ABSENT})

    def test_missing_files_prove_nothing(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertIsNone(
                load_absent_map(root, DATE, "nar-2026-10-10-大井-06"))


if __name__ == "__main__":
    unittest.main()
