import json
from datetime import date, timedelta

from arvexq.databanks import own_results_career as m
from arvexq.ingest.full_career import audit_career, merge_career


def make_archive(tmp_path, races_by_day, complete_from="2024-01-01", complete_to="2026-12-12", holes=None):
    holes = holes or {}
    (tmp_path / "results").mkdir()
    for day, races in races_by_day.items():
        (tmp_path / "results" / f"{day}.json").write_text(
            json.dumps({"date": day, "races": races}, ensure_ascii=False), encoding="utf-8")
    days, d = {}, date.fromisoformat(complete_from)
    while d <= date.fromisoformat(complete_to):
        days[d.isoformat()] = {"expected": [], "missing": [holes[d.isoformat()]] if d.isoformat() in holes else []}
        d += timedelta(days=1)
    (tmp_path / "results_coverage.json").write_text(json.dumps({"days": days}), encoding="utf-8")
    m._state.clear()
    return str(tmp_path)


def race(track, no, *fins, title="2歳未勝利"):
    return {"track": track, "raceNumber": no, "title": title, "distance": 1600, "surface": "芝",
            "finishers": [dict(f) for f in fins]}


RACE = {"date": "2026-12-12", "track": "中山", "raceNumber": 5}


def test_counts_whole_career_of_a_young_horse(tmp_path):
    root = make_archive(tmp_path, {
        "2026-09-07": {"jra-2026-09-07-中山-01": race("中山", 1, {"finish": 3, "name": "ワカイウマ"})},
        "2026-10-12": {"jra-2026-10-12-東京-02": race("東京", 2, {"finish": 0, "finishLabel": "中止", "name": "ワカイウマ"})},
        "2026-11-02": {"jra-2026-11-02-東京-03": race("東京", 3, {"finish": 0, "finishLabel": "取消", "name": "ワカイウマ"})},
    })
    horse = {"name": "ワカイウマ", "age": "2", "recentRaces": [{"date": "2026-09-07", "finish": 3}]}
    out = m.fetch_ledger_career(horse, RACE, research=root)
    ev = out["careerStartEvidence"]
    assert ev["starts"] == 2 and ev["startDates"] == ["2026-09-07", "2026-10-12"]
    horse["careerStartEvidence"] = ev
    horse["allPastRuns"] = merge_career(None, out["allPastRuns"], "2026-12-12")
    audit = audit_career(horse, "2026-12-12", 1000, [m.SOURCE])
    assert audit["complete"] is True and audit["reportedStarts"] == 2


def test_debut_horse_counts_zero(tmp_path):
    root = make_archive(tmp_path, {})
    out = m.fetch_ledger_career({"name": "シンマ", "age": "2"}, RACE, research=root)
    assert out["careerStartEvidence"]["starts"] == 0


def test_window_before_the_archive_gives_nothing(tmp_path):
    root = make_archive(tmp_path, {}, complete_from="2025-01-01")
    assert m.fetch_ledger_career({"name": "フルウマ", "age": "4"}, RACE, research=root) == {}


def test_a_hole_in_the_window_gives_nothing(tmp_path):
    root = make_archive(tmp_path, {}, holes={"2026-08-02": "jra-2026-08-02-新潟-01"})
    assert m.fetch_ledger_career({"name": "シンマ", "age": "2"}, RACE, research=root) == {}


def test_a_nar_only_hole_does_not_block_a_jra_runner(tmp_path):
    root = make_archive(tmp_path, {}, holes={"2026-08-02": "nar-2026-08-02-門別-11"})
    assert m.fetch_ledger_career({"name": "シンマ", "age": "2"}, RACE, research=root)["careerStartEvidence"]["starts"] == 0


def test_unlabelled_zero_or_unknown_known_run_gives_nothing(tmp_path):
    root = make_archive(tmp_path, {
        "2026-09-07": {"jra-2026-09-07-中山-01": race("中山", 1, {"finish": 0, "name": "ナゾ"})},
    })
    assert m.fetch_ledger_career({"name": "ナゾ", "age": "2"}, RACE, research=root) == {}
    root2 = make_archive(tmp_path / "b", {}) if (tmp_path / "b").mkdir() is None else None
    stray = {"name": "ガイコク", "age": "3", "recentRaces": [{"date": "2026-05-01", "finish": 1}]}
    assert m.fetch_ledger_career(stray, RACE, research=root2) == {}


def test_two_rows_on_one_date_give_nothing(tmp_path):
    root = make_archive(tmp_path, {
        "2026-09-07": {"jra-2026-09-07-中山-01": race("中山", 1, {"finish": 1, "name": "ダブリ"}),
                       "nar-2026-09-07-大井-01": race("大井", 1, {"finish": 2, "name": "ダブリ"})},
    })
    assert m.fetch_ledger_career({"name": "ダブリ", "age": "2"}, RACE, research=root) == {}
