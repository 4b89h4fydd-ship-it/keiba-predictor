"""The method rule's own probabilities: researched diagnosis first.

2026-12-26 owner: the WIN5/triple method plan must run on the
researched (one-by-one) diagnosis winProbabilities -- fixed
before odds are looked at -- whenever they cover every leg, and
only fall back to the original model's probabilities (then to
the previous plans) when they do not.  No mixing of sources.
"""
import importlib.util
import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "arvexq_build_jushoshiki", _ROOT / "scripts" / "arvexq_build_jushoshiki.py")
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)


def _race(rid, odds):
    return {"raceId": rid,
            "candidates": [{"number": n, "name": f"h{n}", "winOdds": o}
                           for n, o in odds.items()]}


RACES = [_race(f"r{i}", {1: 2.0, 2: 4.0, 3: 8.0}) for i in range(5)]
ORIG = {f"r{i}": {1: 0.5, 2: 0.3, 3: 0.2} for i in range(5)}
RESEARCHED = {f"r{i}": {1: 0.2, 2: 0.3, 3: 0.5} for i in range(5)}


def test_researched_wins_when_all_legs_covered():
    legs, source = build._method_legs(RACES, ORIG, RESEARCHED)
    assert source == "researched"
    assert all(leg["own"][3] == 0.5 for leg in legs)


def test_partial_researched_falls_back_to_original_whole():
    partial = {k: v for k, v in RESEARCHED.items() if k != "r4"}
    legs, source = build._method_legs(RACES, ORIG, partial)
    assert source == "original"
    assert all(leg["own"][1] == 0.5 for leg in legs)


def test_no_source_no_method():
    legs, source = build._method_legs(RACES, {}, {})
    assert legs is None and source is None


def test_researched_reader_reads_method_file(tmp_path, monkeypatch):
    method_dir = tmp_path / "arvexq/ui/static/api-static/method"
    method_dir.mkdir(parents=True)
    (method_dir / "2026-12-27.json").write_text(json.dumps({"races": {
        "r0": {"marks": [{"mark": "◎", "number": 3}],
               "winProbabilities": [{"number": 1, "percent": 20.0},
                                    {"number": 2, "percent": 30.0},
                                    {"number": 3, "percent": 50.0}]},
        # odds were used: refused, never the owner's blind reading
        "r1": {"oddsUsed": True,
               "winProbabilities": [{"number": 1, "percent": 100.0}]},
        # does not sum to ~100: refused
        "r2": {"winProbabilities": [{"number": 1, "percent": 10.0},
                                    {"number": 2, "percent": 10.0}]},
    }}), encoding="utf-8")
    monkeypatch.setattr(build, "ROOT", tmp_path)
    probs, marks = build._researched_method("2026-12-27")
    assert probs == {"r0": {1: 0.2, 2: 0.3, 3: 0.5}}
    assert marks == {"r0": {3: "◎"}}
    assert build._researched_method("2026-12-28") == ({}, {})
