from arvexq.databanks import nar_official_career as m
from arvexq.ingest.full_career import audit_career, merge_career

HEAD = ("<tr>" + "".join(f"<th>{h}</th>" for h in [
    "年月日", "競馬場", "R", "競走名", "格組", "距離", "天候・馬場", "頭数", "枠", "馬番", "人気",
    "着順", "タイム", "差", "上3F", "体重", "騎手(所属)", "重量", "調教師", "収得賞金",
    "1着馬または(2着馬)"]) + "</tr>")


def row(cells):
    return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


LISTING = "<table>" + HEAD + "".join([
    row(["2026/11/06", "船橋", "11", "特別", "Ａ２", "1800", "晴", "重", "ナ", "14", "5", "7", "6",
         "5", "1:56.8", "0.6", "40.5", "501", "張田昂 (船橋)", "55.0", "林正人", "500,000", "X"]),
    row(["2025/08/30", "船橋", "10", "賞", "Ｃ１", "1800", "晴", "良", "ナ", "0", "5", "5", "",
         "取止", "", "", "", "486", "山中悠 (船橋)", "55.0", "林正人", "0", ""]),
    row(["2025/01/18", "Ｊ中京", "12", "２勝クラス", "", "芝1600", "晴", "良", "", "13", "5", "9",
         "4", "5", "1:34.6", "0.5", "35.2", "438", "某 (栗東)", "57.0", "某", "0", "Y"]),
]) + "</table>"

PROFILE = ("<td>生涯成績</td><td>生涯</td>" + "".join(f"<td>{x}</td>" for x in
           [0, 0, 0, 0, 2, 0, 2]) + "<td>0.0%</td>")

CARD = ('<a href="../DataRoom/HorseMarkInfo?k_lineageLoginCode=30042403196">テスト馬</a>'
        '<a href="../DataRoom/HorseMarkInfo?k_lineageLoginCode=1">ベツノウマ</a>')


def fake_get(url):
    if "DebaTable" in url:
        assert "k_babaCode=19" in url and "k_raceNo=11" in url
        return CARD
    if "HorseMarkInfo" in url:
        return LISTING
    if "RaceHorseInfo" in url:
        return PROFILE
    raise AssertionError(url)


RACE = {"date": "2026-12-11", "track": "船橋", "raceNumber": 11}


def test_listing_counts_from_the_end_and_skips_non_starts():
    rows = m.parse_listing(LISTING)
    assert [r["kind"] for r in rows] == ["finished", "not-started", "finished"]
    assert rows[2]["track"] == "中京" and rows[2]["surface"] == "芝"
    assert rows[0]["surface"] == "ダート" and rows[0]["horseNumber"] == 7


def test_total_must_match_its_placing_columns():
    assert m.parse_total(PROFILE) == 2
    bad = PROFILE.replace("<td>2</td><td>0.0%", "<td>3</td><td>0.0%")
    assert m.parse_total(bad) is None


def test_evidence_and_runs_complete_the_audit():
    # The saved entry for the 取止 day must not count as a start.
    horse = {"name": "テスト馬", "allPastRuns": [{"date": "2025-08-30", "finish": 0, "track": "船橋"}]}
    out = m.fetch_official_career(fake_get, horse, RACE)
    ev = out["careerStartEvidence"]
    assert ev["starts"] == 2 and ev["asOfRaceDate"] == "2026-12-11"
    assert ev["startDates"] == ["2025-01-18", "2026-11-06"]
    horse["careerStartEvidence"] = ev
    horse["allPastRuns"] = merge_career(horse["allPastRuns"], out["allPastRuns"], "2026-12-11")
    audit = audit_career(horse, "2026-12-11", 1000, [m.SOURCE])
    assert audit["complete"] is True and audit["reportedStarts"] == 2


def test_total_mismatch_or_unknown_run_gives_nothing():
    horse = {"name": "テスト馬"}
    assert m.fetch_official_career(lambda u: PROFILE.replace("<td>2</td><td>0.0%", "<td>3</td><td>0.0%").replace(
        "<td>2</td><td>0</td>", "<td>3</td><td>0</td>") if "RaceHorseInfo" in u else fake_get(u), horse, RACE) == {}
    stranger = {"name": "テスト馬", "allPastRuns": [{"date": "2026-01-01", "finish": 3}]}
    assert m.fetch_official_career(fake_get, stranger, RACE) == {}
    assert m.fetch_official_career(fake_get, {"name": "いない馬"}, RACE) == {}


def test_later_runs_are_not_counted_for_an_earlier_race():
    out = m.fetch_official_career(fake_get, {"name": "テスト馬"}, {**RACE, "date": "2026-01-01"})
    assert out["careerStartEvidence"]["starts"] == 1
    assert all(r["date"] < "2026-01-01" for r in out["allPastRuns"])


def test_debut_horse_with_no_run_table_has_zero_starts():
    zero = PROFILE.replace("<td>2</td><td>0</td><td>2</td>", "<td>0</td><td>0</td><td>0</td>")
    get = lambda u: "<p>no table</p>" if "HorseMarkInfo" in u else (zero if "RaceHorseInfo" in u else fake_get(u))
    out = m.fetch_official_career(get, {"name": "テスト馬"}, RACE)
    assert out["careerStartEvidence"]["starts"] == 0
    # A broken listing next to a non-zero total still proves nothing.
    get2 = lambda u: "<p>no table</p>" if "HorseMarkInfo" in u else fake_get(u)
    assert m.fetch_official_career(get2, {"name": "テスト馬"}, RACE) == {}
