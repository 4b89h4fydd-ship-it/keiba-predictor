"""Contracts for the factual data audit's handling of observed records."""
from copy import deepcopy

from arvexq.ingest.career_transport import pack_horse
from arvexq.quality.fact_audit import audit_day, observed

DAY = "2026-10-15"
RID = "nar-2026-10-15-名古屋-01"


def test_missing_fields_and_zero_weight_change_are_distinguished_without_mutation():
    horse = pack_horse({"horseNumber": 2, "bodyWeightChange": 0,
                        "allPastRuns": [{"date": "2026-09-01", "finish": 2}]}, DAY)
    bundle = {"date": DAY, "races": [{"id": RID}],
              "details": [{"id": RID, "date": DAY, "horses": [horse]}],
              "readErrors": []}
    before = deepcopy(bundle)
    result = audit_day(bundle)
    assert result["missingHorseFields"]["bodyWeightChange"] == 0
    assert result["missingHorseFields"]["frameNumber"] == 1
    assert result["observed"]["observedPriorRuns"] == 1
    assert result["observed"]["verifiedCareerArchives"] == 1
    assert bundle == before
    assert observed("bodyWeightChange", 0) and not observed("bodyWeight", 0)
    assert not observed("bodyWeightChange", float("nan"))


def test_future_history_and_duplicate_horses_are_validation_errors():
    bundle = {"date": DAY, "races": [{"id": RID}], "details": [
        {"id": RID, "date": DAY, "horses": [
            {"horseNumber": 1, "allPastRuns": [{"date": DAY}]}, {"horseNumber": 1}]}]}
    result = audit_day(bundle)
    assert len(result["validationErrors"]) == 2
    assert result["observed"]["observedPriorRuns"] == 0


def test_fractional_and_out_of_range_identities_are_reported_without_rewriting():
    bundle = {"date": DAY, "races": [{"id": RID}], "details": [
        {"id": RID, "date": DAY, "horses": [
            {"horseNumber": 1.5}, {"horseNumber": 19, "frameNumber": 9}]}]}
    before = deepcopy(bundle)
    result = audit_day(bundle)
    assert len(result["validationErrors"]) == 3 and bundle == before


def test_out_of_range_frame_audit_retains_observed_value_and_runner_identity():
    bundle = {"date": DAY, "races": [{"id": RID}], "details": [
        {"id": RID, "date": DAY, "horses": [
            {"horseNumber": 12, "frameNumber": 12, "name": "観測馬"}]}]}
    before = deepcopy(bundle)
    result = audit_day(bundle)
    assert result["validationErrors"] == [{
        "raceId": RID, "horseNumber": 12, "frameNumber": 12,
        "horseName": "観測馬", "error": "frame number outside 1..8"}]
    assert bundle == before


def test_same_named_runner_across_races_is_flagged_without_mutating_facts():
    second = RID[:-2] + "02"
    bundle = {"date": DAY, "races": [{"id": RID}, {"id": second}],
              "details": [
                  {"id": RID, "date": DAY, "horses": [
                      {"name": "重複馬", "horseNumber": 12, "frameNumber": 7}]},
                  {"id": second, "date": DAY, "horses": [
                      {"name": "重複馬", "horseNumber": 12, "frameNumber": 7},
                      {"name": "別馬", "horseNumber": 3, "frameNumber": 2}]}]}
    before = deepcopy(bundle)
    result = audit_day(bundle)
    assert result["validationErrors"] == [
        {"raceId": second, "otherRaceId": RID, "horseName": "重複馬",
         "horseNumber": 12, "error": "same runner name in multiple races on day"}]
    assert bundle == before


def test_same_named_runner_single_race_not_reported_as_cross_race():
    bundle = {"date": DAY, "races": [{"id": RID}],
              "details": [{"id": RID, "date": DAY, "horses": [
                  {"name": "重複馬", "horseNumber": 12, "frameNumber": 7}]}]}
    assert audit_day(bundle)["validationErrors"] == []
