#!/usr/bin/env python3
"""Tests for arvexq_original_scope / arvexq_original_materials.

Synthetic packs in a temp dir; no network, no repo data.
Run: python3 scripts/test_arvexq_original_scope.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arvexq_original_scope as S
import arvexq_original_materials as M

FAILED = []


def check(name, cond):
    print(("PASS" if cond else "FAIL"), name)
    if not cond:
        FAILED.append(name)


def horse(num, odds, pop, runs=None, rank3=None):
    return {"horseNumber": num, "name": f"H{num}", "winOdds": odds,
            "popularity": pop, "scratched": False,
            "recentRaces": runs if runs is not None else [
                {"date": "2026-11-20", "track": "東京", "surface": "芝",
                 "distance": 1600, "finish": 3, "fieldSize": 12,
                 "last3fRank": rank3, "bodyWeight": 480}]}


def detail(rid, circuit, title, horses, block=True, surface="芝"):
    d = {"id": rid, "date": "2026-12-07", "circuit": circuit,
         "track": "東京" if circuit == "中央" else "船橋",
         "raceNumber": 11, "title": title, "surface": surface,
         "distance": 1600, "horses": horses,
         "trackSpeed": {"evidence": 0.9}}
    if block:
        d["fourPillar"] = {"horses": [
            {"horseNumber": h["horseNumber"], "abilityRank": i + 1,
             "mark": "◎" if i == 0 else "○", "probability": p}
            for i, (h, p) in enumerate(zip(horses, [0.5, 0.2, 0.1, 0.05]))]}
    return d


def main():
    # ---- grade_of / kochi (posting-lane mirror) ----
    check("G title", S.grade_of({"title": "第27回 チャンピオンズカップ（GⅠ）", "circuit": "中央"}) == "G1")
    check("jun-jusho excluded", S.grade_of({"title": "準重賞 テストS", "circuit": "中央"}) is None)
    check("NAR jusho title", S.grade_of({"title": "第18回 勝島王冠3上オープン重賞", "circuit": "地方"}) == "重賞")
    check("NAR class race not graded", S.grade_of({"title": "第2回 誕生記念Ｃ１", "circuit": "地方"}) is None)
    check("kochi final", S.is_kochi_final({"track": "高知", "title": "ファイナルレースＣ３記者選抜"}))
    check("kochi non-final", not S.is_kochi_final({"track": "高知", "title": "Ｃ３－１"}))

    # ---- seisen A/B/C + vetoes ----
    # A: self top stands clear (prob .5 vs .2) and the market
    # prices it at 2.4 — better than the self view's fair 2.0.
    hs = [horse(1, 2.4, 1), horse(2, 5.0, 2), horse(3, 8.0, 4), horse(4, 6.0, 3)]
    v = S.evaluate_seisen(detail("jra-x", "中央", "テスト", hs), None)  # no block -> None
    check("no self view -> no seisen", v is None)
    d = detail("jra-x", "中央", "テスト", hs)
    v = S.evaluate_seisen(d, d["fourPillar"])
    check("A qualifies", v and v["category"] == "A"
          and v["plan"][0]["kind"] == "単勝" and v["plan"][1]["kind"] == "複勝")
    # A vetoed when the favourite is 1.x and it IS the self top.
    hs2 = [horse(1, 1.5, 1), horse(2, 5.0, 2), horse(3, 8.0, 4), horse(4, 6.0, 3)]
    d2 = detail("jra-x", "中央", "テスト", hs2)
    check("A vetoed at 1.x favourite", S.evaluate_seisen(d2, d2["fourPillar"]) is None)
    # B: favourite at 6.0, self ranks it 4th.
    hs3 = [horse(1, 6.0, 1), horse(2, 3.0, 2), horse(3, 4.0, 3), horse(4, 9.0, 4)]
    d3 = detail("jra-x", "中央", "テスト", hs3)
    blk = {"horses": [
        {"horseNumber": 2, "abilityRank": 1, "probability": 0.30},
        {"horseNumber": 3, "abilityRank": 2, "probability": 0.25},
        {"horseNumber": 4, "abilityRank": 3, "probability": 0.20},
        {"horseNumber": 1, "abilityRank": 4, "probability": 0.10}]}
    v = S.evaluate_seisen(d3, blk)
    check("B qualifies", v and v["category"] == "B"
          and all(1 not in c for b in v["plan"] for c in b["combos"]))
    check("B plan kinds", v and [b["kind"] for b in v["plan"]] == ["馬連", "ワイド", "単勝"])
    # C: self #2 had a top last-3F rank but finished 8th last time.
    hs4 = [horse(1, 2.5, 1), horse(2, 4.0, 2, runs=[
        {"date": "2026-11-20", "track": "東京", "surface": "芝",
         "distance": 1600, "finish": 8, "fieldSize": 14,
         "last3fRank": 1, "bodyWeight": 480}]), horse(3, 7.0, 3), horse(4, 9.0, 4)]
    d4 = detail("jra-x", "中央", "テスト", hs4)
    blk4 = {"horses": [
        {"horseNumber": 1, "abilityRank": 1, "probability": 0.30},
        {"horseNumber": 2, "abilityRank": 2, "probability": 0.28},
        {"horseNumber": 3, "abilityRank": 3, "probability": 0.15},
        {"horseNumber": 4, "abilityRank": 4, "probability": 0.10}]}
    v = S.evaluate_seisen(d4, blk4)
    check("C qualifies", v and v["category"] == "C"
          and [b["kind"] for b in v["plan"]] == ["単勝", "複勝", "馬連"])
    # Veto: jump race.
    d5 = detail("jra-x", "中央", "テスト", hs, surface="障害")
    check("jump veto", S.evaluate_seisen(d5, d5["fourPillar"]) is None)
    # Veto: self view and market agree completely.
    hs6 = [horse(1, 2.0, 1), horse(2, 5.0, 2), horse(3, 8.0, 3), horse(4, 12.0, 4)]
    d6 = detail("jra-x", "中央", "テスト", hs6)
    blk6 = {"horses": [
        {"horseNumber": 1, "abilityRank": 1, "probability": 0.50},
        {"horseNumber": 2, "abilityRank": 2, "probability": 0.20},
        {"horseNumber": 3, "abilityRank": 3, "probability": 0.10},
        {"horseNumber": 4, "abilityRank": 4, "probability": 0.05}]}
    check("agreement veto", S.evaluate_seisen(d6, blk6) is None)

    # ---- open race (混戦): the reason names the actual ◎ ----
    # 2026-12-19 中山11R shape: ability 1位 is #2 (prob .25, in the
    # 22-32% band) but the block's ◎ sits on #5 (prob .28).  The
    # verdict text and the fallback plan axis must follow the ◎,
    # with the ◎'s own probability — not the ability leader's.
    hs5 = [horse(n, 5.0, n) for n in range(1, 7)]
    d7 = detail("jra-x", "中央", "テスト", hs5)
    blk7 = {"oddsUsed": False, "horses": [
        {"horseNumber": 2, "abilityRank": 1, "mark": "○", "probability": 0.25},
        {"horseNumber": 5, "abilityRank": 2, "mark": "◎", "probability": 0.28},
        {"horseNumber": 1, "abilityRank": 3, "mark": "▲", "probability": 0.15},
        {"horseNumber": 3, "abilityRank": 4, "mark": "△", "probability": 0.10},
        {"horseNumber": 4, "abilityRank": 5, "mark": "△", "probability": 0.08},
        {"horseNumber": 6, "abilityRank": 6, "mark": "", "probability": 0.05}]}
    v = S.evaluate_open_race(d7, blk7)
    check("open race qualifies on ability leader band", v and v["category"] == "混戦")
    check("open race reason names the actual ◎ with its own probability",
          v and v["reason"].startswith("◎5番H5の勝率28%"), )
    check("open race plan axis is the ◎",
          v and all(5 in c for b in v["plan"] for c in b["combos"])
          and all(c[0] == 5 for b in v["plan"] for c in b["combos"]))

    # ---- classify_day: categories (triple has no carryover gate) ----
    with tempfile.TemporaryDirectory() as td:
        packs = Path(td) / "packs"
        (packs / "day").mkdir(parents=True)
        (packs / "race").mkdir()
        (packs / "win5").mkdir()
        (packs / "triple-umantan").mkdir()
        rows = [
            {"id": "jra-2026-12-07-東京-11", "circuit": "中央", "track": "東京",
             "raceNumber": 11, "title": "第1回 テストカップ（GⅠ）", "startTime": "15:40"},
            {"id": "jra-2026-12-07-東京-10", "circuit": "中央", "track": "東京",
             "raceNumber": 10, "title": "テスト特別", "startTime": "15:00"},
            {"id": "nar-2026-12-07-高知-12", "circuit": "地方", "track": "高知",
             "raceNumber": 12, "title": "ファイナルレースＣ３", "startTime": "20:30"},
            {"id": "nar-2026-12-07-船橋-12", "circuit": "地方", "track": "船橋",
             "raceNumber": 12, "title": "テスト賞Ｃ１", "startTime": "20:00"},
        ]
        (packs / "day" / "2026-12-07.json").write_text(json.dumps(
            {"date": "2026-12-07", "races": rows}, ensure_ascii=False))
        (packs / "win5" / "2026-12-07.json").write_text(json.dumps(
            {"races": [{"raceId": "jra-2026-12-07-東京-10"}]}))
        (packs / "triple-umantan" / "2026-12-07.json").write_text(json.dumps(
            {"races": [{"raceId": "nar-2026-12-07-船橋-12"}]}))
        for row in rows:
            (packs / "race" / f"{row['id']}.json").write_text(json.dumps(
                {"detail": detail(row["id"], row["circuit"], row["title"],
                                  [horse(1, 2.0, 1), horse(2, 5.0, 2),
                                   horse(3, 8.0, 4), horse(4, 6.0, 3)],
                                  block=False)}, ensure_ascii=False))
        cfg = Path(td) / "config.json"
        cfg.write_text(json.dumps({"tripleCarryoverDates": []}))
        scope = S.classify_day("2026-12-07", packs, None, cfg)
        r = scope["races"]
        check("graded in scope", r["jra-2026-12-07-東京-11"]["categories"] == ["graded"])
        check("win5 in scope", r["jra-2026-12-07-東京-10"]["categories"] == ["win5"])
        check("kochi final in scope", r["nar-2026-12-07-高知-12"]["categories"] == ["kochiFinal"])
        check("triple in scope (no carryover gate)",
              r["nar-2026-12-07-船橋-12"]["categories"] == ["triple"])
        cfg.write_text(json.dumps({"tripleCarryoverDates": ["2026-12-07"]}))
        scope2 = S.classify_day("2026-12-07", packs, None, cfg)
        check("withdrawn carryover flag changes nothing",
              scope2["races"]["nar-2026-12-07-船橋-12"]["categories"] == ["triple"])

    # ---- model standout (厳選 since 2026-12-21) ----
    def model_block(marks):
        # marks: list of (horseNumber, mark, grade, top3Probability)
        return {"version": "original-v2", "horses": [
            {"horseNumber": n, "mark": m, "grade": g, "top3Probability": t,
             "probability": 0.10, "abilityRank": i + 1}
            for i, (n, m, g, t) in enumerate(marks)]}
    hs7 = [horse(1, 2.0, 1), horse(2, 5.0, 2), horse(3, 8.0, 4), horse(4, 6.0, 3)]
    d8 = detail("nar-x", "地方", "テスト", hs7, block=False)
    blk8 = model_block([(1, "◎", "S", 0.80), (2, "○", "A", 0.55),
                        (3, "▲", "B", 0.35), (4, "△", "C", 0.20)])
    v = S.evaluate_original_model(d8, blk8)
    check("model standout qualifies", v and v["category"] == "堅い"
          and v["horseNumber"] == 1 and v["horseName"] == "H1"
          and v["plan"][0]["kind"] == "単勝" and v["plan"][1]["kind"] == "複勝"
          and abs(v["score"] - 0.25) < 1e-9)
    check("model standout: small gap fails",
          S.evaluate_original_model(d8, model_block(
              [(1, "◎", "S", 0.80), (2, "○", "A", 0.65),
               (3, "▲", "B", 0.35), (4, "△", "C", 0.20)])) is None)
    check("model standout: A grade fails",
          S.evaluate_original_model(d8, model_block(
              [(1, "◎", "A", 0.55), (2, "○", "B", 0.30),
               (3, "▲", "B", 0.35), (4, "△", "C", 0.20)])) is None)
    check("model standout: no model -> None",
          S.evaluate_original_model(d8, None) is None)
    check("model standout: ◎ follows the mark, not the top3 order",
          S.evaluate_original_model(d8, model_block(
              [(1, "○", "S", 0.85), (2, "◎", "S", 0.80),
               (3, "▲", "B", 0.35), (4, "△", "C", 0.20)])) is None)
    d9 = detail("nar-x", "地方", "テスト", hs7, block=False, surface="障害")
    check("model standout: jump veto",
          S.evaluate_original_model(d9, blk8) is None)

    # ---- classify_day: seisen from the model file ----
    with tempfile.TemporaryDirectory() as td:
        packs = Path(td) / "packs"
        (packs / "day").mkdir(parents=True)
        (packs / "race").mkdir()
        (packs / "win5").mkdir()
        (packs / "triple-umantan").mkdir()
        rows = [{"id": "nar-2026-12-07-船橋-11", "circuit": "地方", "track": "船橋",
                 "raceNumber": 11, "title": "テスト賞Ｃ１", "startTime": "20:00"}]
        (packs / "day" / "2026-12-07.json").write_text(json.dumps(
            {"date": "2026-12-07", "races": rows}, ensure_ascii=False))
        (packs / "race" / "nar-2026-12-07-船橋-11.json").write_text(json.dumps(
            {"detail": detail("nar-2026-12-07-船橋-11", "地方", "テスト賞Ｃ１",
                              hs7, block=False)}, ensure_ascii=False))
        mdir = Path(td) / "model"
        mdir.mkdir()
        (mdir / "2026-12-07.json").write_text(json.dumps(
            {"date": "2026-12-07",
             "races": {"nar-2026-12-07-船橋-11": blk8}}, ensure_ascii=False))
        scope3 = S.classify_day("2026-12-07", packs, None, None, mdir)
        e3 = scope3["races"]["nar-2026-12-07-船橋-11"]
        check("classify_day: model seisen lands with the pick",
              "seisen" in e3["categories"] and e3["inScope"]
              and e3["seisen"]["horseNumber"] == 1
              and e3["seisen"]["category"] == "堅い")
        scope4 = S.classify_day("2026-12-07", packs, None, None, None)
        check("classify_day: no model -> no seisen",
              "seisen" not in scope4["races"]["nar-2026-12-07-船橋-11"]["categories"])

    # ---- classify_day: seisen pinning (2026-12-26) ----
    # Once a race enters the 厳選, a later regeneration of the
    # same date never drops it and never rewrites its entry;
    # regeneration may only add new picks.
    with tempfile.TemporaryDirectory() as td:
        packs = Path(td) / "packs"
        (packs / "day").mkdir(parents=True)
        (packs / "race").mkdir()
        (packs / "win5").mkdir()
        (packs / "triple-umantan").mkdir()
        rows = [{"id": "nar-2026-12-07-船橋-11", "circuit": "地方", "track": "船橋",
                 "raceNumber": 11, "title": "テスト賞Ｃ１", "startTime": "20:00"}]
        (packs / "day" / "2026-12-07.json").write_text(json.dumps(
            {"date": "2026-12-07", "races": rows}, ensure_ascii=False))
        (packs / "race" / "nar-2026-12-07-船橋-11.json").write_text(json.dumps(
            {"detail": detail("nar-2026-12-07-船橋-11", "地方", "テスト賞Ｃ１",
                              hs7, block=False)}, ensure_ascii=False))
        mdir = Path(td) / "model"
        mdir.mkdir()
        (mdir / "2026-12-07.json").write_text(json.dumps(
            {"date": "2026-12-07",
             "races": {"nar-2026-12-07-船橋-11": blk8}}, ensure_ascii=False))
        first = S.classify_day("2026-12-07", packs, None, None, mdir)
        e_first = first["races"]["nar-2026-12-07-船橋-11"]
        check("pin: first generation selects the race",
              "seisen" in e_first["categories"])
        # The model is rebuilt and the race no longer qualifies.
        (mdir / "2026-12-07.json").write_text(json.dumps(
            {"date": "2026-12-07",
             "races": {"nar-2026-12-07-船橋-11": model_block(
                 [(1, "◎", "A", 0.55), (2, "○", "B", 0.30),
                  (3, "▲", "B", 0.35), (4, "△", "C", 0.20)])}},
            ensure_ascii=False))
        second = S.classify_day("2026-12-07", packs, None, None, mdir,
                                previous=first)
        e_second = second["races"]["nar-2026-12-07-船橋-11"]
        check("pin: once in, never out (entry kept verbatim)",
              "seisen" in e_second["categories"] and e_second["inScope"]
              and e_second["seisen"] == e_first["seisen"])
        third = S.classify_day("2026-12-07", packs, None, None, mdir)
        check("pin: no previous scope -> drops as before",
              "seisen" not in third["races"]["nar-2026-12-07-船橋-11"]["categories"])
        other = S.classify_day("2026-12-07", packs, None, None, mdir,
                               previous={**first, "date": "2026-12-06"})
        check("pin: another date's scope pins nothing",
              "seisen" not in other["races"]["nar-2026-12-07-船橋-11"]["categories"])

    # ---- materials: standard time + race quality (trial parity) ----
    with tempfile.TemporaryDirectory() as td:
        arch = Path(td) / "arch"
        arch.mkdir()
        # 6 prior races at 東京芝1600良, winners at 95.0s; horse A ran
        # one of them (2nd), then won its next start.
        races = {}
        for i in range(6):
            rid = f"jra-2026-11-0{i+1}-東京-01"
            races[rid] = {"track": "東京", "raceNumber": 1, "surface": "芝",
                          "distance": 1600, "condition": "良",
                          "finishers": [
                              {"finish": 1, "name": f"W{i}", "timeSeconds": 95.0,
                               "horseNumber": 1, "frameNumber": 1},
                              {"finish": 2, "name": "A", "timeSeconds": 95.5,
                               "horseNumber": 2, "frameNumber": 2}]}
        (arch / "2026-11-01.json").write_text(json.dumps(
            {"races": races}, ensure_ascii=False))
        races2 = {"jra-2026-11-10-東京-01": {
            "track": "東京", "raceNumber": 1, "surface": "芝",
            "distance": 1600, "condition": "良",
            "finishers": [{"finish": 1, "name": "A", "timeSeconds": 94.8,
                           "horseNumber": 1, "frameNumber": 1},
                          {"finish": 5, "name": "W0", "timeSeconds": 96.0,
                           "horseNumber": 2, "frameNumber": 2}]}}
        (arch / "2026-11-10.json").write_text(json.dumps(
            {"races": races2}, ensure_ascii=False))
        from datetime import date as _d
        A = M.Archive(arch, _d(2026, 12, 7))
        avg, n, kind = A.std_for("東京", "芝", 1600, "良")
        # 6 races at 95.0 plus A's own 94.8 win on 11-10.
        check("std winning time", n == 7 and round(avg, 2) == 94.97
              and kind == "同馬場状態")
        q = A.race_quality("W0", {"date": "2026-11-01", "track": "東京", "raceNumber": 1})
        check("race quality from next starts", q is not None and q["集計頭数"] >= 1)

    print("FAILED:", FAILED if FAILED else "none")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
