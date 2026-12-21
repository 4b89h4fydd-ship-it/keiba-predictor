"""信号馬 (arvexq_signals_build) の検出テスト.

条件はデータだけ (2026-12-21 本人指示でオッズ帯を廃止):
S1=前走1角先頭が自馬だけ (役割 win), S2=当日の序盤実測の
前有利が直近10開催日平均より +0.20 以上強い日の先行型
(役割 winPlace)。オッズは条件に入らない。両方に当たる馬は
1件で winPlace。一度出た馬はその日のうちは消えない
(previous とのマージで役割は広がるだけ)。
"""
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "arvexq_signals_build", os.path.join(ROOT, "scripts", "arvexq_signals_build.py"))
sig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sig)

DATE = "2026-12-15"
TRACK = "笠松"


def _runner(name, finish, c1, field=8):
    return {"name": name, "finish": finish, "c1": c1, "field": field}


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False)


def _pack(packs, rid, track, rn, horses, finishers=None):
    det = {"date": DATE, "track": track, "raceNumber": rn,
           "horses": horses, "result": None}
    if finishers is not None:
        det["result"] = {"finishers": finishers}
    _write(os.path.join(packs, "race", rid + ".json"), {"detail": det})


def _fin(name, finish, c1, num=1):
    return {"name": name, "finish": finish, "horseNumber": num,
            "cornerPositions": [c1, c1, c1, c1]}


def _world(tmp):
    """履歴: 対象馬は前走1角先頭。場の直近開催日は前有利が弱い。"""
    packs = os.path.join(tmp, "packs")
    hist = os.path.join(tmp, "history")
    store = {}
    # 直近6開催日 (前有利は弱め: c1 と着順はほぼ無相関)
    for i, d in enumerate(["2026-11-20", "2026-11-24", "2026-11-27",
                           "2026-12-01", "2026-12-04", "2026-12-08"]):
        for rn in range(1, 7):
            runners = [_runner(f"H{d}-{rn}-{k}", (k % 8) + 1,
                               ((k * 3 + rn) % 8) + 1) for k in range(8)]
            store[f"{d}|{TRACK}|{rn}"] = runners
    # 対象馬たちの前走 (2026-12-11): ターゲットは1角先頭、
    # シェアは先頭を取ったが同レースにもう1頭先頭がいる想定用に別レース
    store[f"2026-12-11|{TRACK}|1"] = [
        _runner("ターゲット", 3, 1), _runner("他A", 1, 2),
        _runner("他B", 2, 3), _runner("他C", 4, 4),
        _runner("他D", 5, 5), _runner("他E", 6, 6),
        _runner("他F", 7, 7), _runner("他G", 8, 8)]
    store[f"2026-12-11|{TRACK}|2"] = [
        _runner("シェア甲", 2, 1), _runner("シェア乙", 4, 1),
        _runner("他H", 1, 3), _runner("他I", 3, 2),
        _runner("他J", 5, 5), _runner("他K", 6, 6),
        _runner("他L", 7, 7), _runner("他M", 8, 8)]
    # 先行型の履歴 (3走とも c1/頭数 <= 0.30)
    for d, rn in [("2026-11-27", 3), ("2026-12-04", 4), ("2026-12-11", 5)]:
        key = f"{d}|{TRACK}|{rn}"
        base = store.get(key) or [_runner(f"X{d}-{k}", k + 1, k + 1)
                                  for k in range(8)]
        base[0] = _runner("センタロウ", 2, 1)
        store[key] = base
    # ターゲットも先行型にしておく (S2 の日に winPlace になる確認用)
    store[f"2026-11-27|{TRACK}|7"] = [
        _runner("ターゲット", 4, 2)] + [
        _runner(f"Y1-{k}", k + 1, k + 1) for k in range(1, 8)]
    store[f"2026-12-04|{TRACK}|7"] = [
        _runner("ターゲット", 2, 1)] + [
        _runner(f"Y2-{k}", k + 1, k + 1) for k in range(1, 8)]
    _write(os.path.join(hist, "2026-11.json"),
           {"races": {k: v for k, v in store.items() if k[5:7] == "11"}})
    _write(os.path.join(hist, "2026-12.json"),
           {"races": {k: v for k, v in store.items() if k[5:7] == "12"}})
    return packs, hist


def _card(packs, entries):
    races = []
    for rid, rn, horses, finishers in entries:
        races.append({"id": rid})
        _pack(packs, rid, TRACK, rn, horses, finishers)
    _write(os.path.join(packs, "day", DATE + ".json"), {"races": races})


def _horse(num, name, odds):
    return {"horseNumber": num, "name": name, "winOdds": odds,
            "scratched": False}


def test_stats_helpers():
    assert sig.wider_role("win", "winPlace") == "winPlace"
    assert sig.wider_role("winPlace", "win") == "winPlace"
    assert sig.wider_role("win", "win") == "win"
    assert sig.pearson([1, 2, 3, 4, 5, 6, 7, 8],
                       [1, 2, 3, 4, 5, 6, 7, 8]) == 1.0
    assert sig.spearman([(1, 1), (2, 2), (3, 3), (4, 4)]) == 1.0


def test_s1_lone_front_role_odds_free(tmp_path):
    packs, hist = _world(str(tmp_path))
    _card(packs, [
        (f"nar-{DATE}-{TRACK}-05", 5, [
            _horse(1, "ターゲット", 25.0),   # 前走先頭・単独 -> win (旧帯外でも出す)
            _horse(2, "他A", 25.0),          # 前走先頭ではない
            _horse(3, "他B", 11.0),          # 前走先頭ではない
        ], None),
        (f"nar-{DATE}-{TRACK}-06", 6, [
            _horse(1, "シェア甲", 11.0),     # 前走先頭だが乙も先頭 -> 出ない
            _horse(2, "シェア乙", 13.0),     # 同上 -> 出ない
            _horse(3, "他A", 12.0),
        ], None),
    ])
    body = sig.detect(DATE, packs, hist)
    hits = body["races"].get(f"nar-{DATE}-{TRACK}-05") or []
    assert [h["name"] for h in hits] == ["ターゲット"]
    assert hits[0]["role"] == "win"
    assert f"nar-{DATE}-{TRACK}-06" not in body["races"]


def test_s2_bias_shift_role_and_dedupe(tmp_path):
    packs, hist = _world(str(tmp_path))
    # 当日の 1〜3R は先行馬がそのまま勝ち切る (前有利が強く出る)
    early = []
    for rn in (1, 2, 3):
        fins = [_fin(f"E{rn}-{k}", k + 1, k + 1, num=k + 1)
                for k in range(8)]
        early.append((f"nar-{DATE}-{TRACK}-0{rn}", rn,
                      [_horse(k + 1, f"E{rn}-{k}", 5.0) for k in range(8)],
                      fins))
    _card(packs, early + [
        (f"nar-{DATE}-{TRACK}-04", 4, [
            _horse(1, "センタロウ", 30.0),   # 先行型 -> winPlace (オッズは無関係)
            _horse(2, "ターゲット", 12.0),   # S1 でもあるが S2 日は winPlace
            _horse(3, "他A", 3.0),           # 先行型ではない
        ], None),
    ])
    body = sig.detect(DATE, packs, hist)
    hits = {h["name"]: h for h in body["races"].get(f"nar-{DATE}-{TRACK}-04") or []}
    assert hits["センタロウ"]["role"] == "winPlace"
    assert hits["ターゲット"]["role"] == "winPlace"
    assert "他A" not in hits


def test_no_s2_before_early_results(tmp_path):
    packs, hist = _world(str(tmp_path))
    _card(packs, [
        (f"nar-{DATE}-{TRACK}-04", 4, [
            _horse(1, "センタロウ", 15.0),
            _horse(2, "他A", 12.0),
        ], None),
    ])
    body = sig.detect(DATE, packs, hist)
    hits = body["races"].get(f"nar-{DATE}-{TRACK}-04") or []
    # 序盤結果が無いので S2 は立たない。センタロウは単独逃げ (S1) として
    # win の役割でだけ出る (winPlace にはならない)。
    assert [h["name"] for h in hits] == ["センタロウ"]
    assert hits[0]["role"] == "win"


def test_previous_signals_stick_for_the_day(tmp_path):
    packs, hist = _world(str(tmp_path))
    rid4 = f"nar-{DATE}-{TRACK}-04"
    _card(packs, [
        (rid4, 4, [
            _horse(1, "センタロウ", 8.0),    # 今日は S1 の win だけ
            _horse(2, "他A", 12.0),
        ], None),
    ])
    previous = {"date": DATE, "races": {
        # 朝に S2 で出た馬は、後で S2 が立たなくなっても消えない
        rid4: [{"number": 1, "name": "センタロウ", "winOdds": 15.0,
                "role": "winPlace"},
               # カードに無い馬 (取消など) は残さない
               {"number": 9, "name": "ゴースト", "winOdds": 11.0,
                "role": "win"}],
        # 今日のカードに無いレースは残さない
        f"nar-{DATE}-{TRACK}-09": [{"number": 1, "name": "センタロウ",
                                    "winOdds": 15.0, "role": "win"}],
    }}
    body = sig.detect(DATE, packs, hist, previous=previous)
    hits = body["races"].get(rid4) or []
    assert [h["name"] for h in hits] == ["センタロウ"]
    assert hits[0]["role"] == "winPlace"
    assert f"nar-{DATE}-{TRACK}-09" not in body["races"]
