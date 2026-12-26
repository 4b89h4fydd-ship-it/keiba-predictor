"""Method-rule stage-1 candidates on the published race entries
(scripts/arvexq_build_jushoshiki._attach_method_candidates).

Owner, 2026-12-26 ("アプリの表示もちゃうやん。よる決めた通り
やれよ"): the WIN5 / triple screens show the candidates in the
form settled the night before — frame-coloured number, name,
the own win percentage, the win odds and the stage-1 role tag
（的中率／配当／市場／両方） — over the same figures the plan was
narrowed from.  Before this, the file's candidate pool carried
the model probabilities beside a researched method plan, so the
list and the plan rested on different bases.
"""
import importlib.util
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS = _ROOT / "scripts"
sys.path.insert(0, str(_SCRIPTS))

_spec = importlib.util.spec_from_file_location(
    "arvexq_build_jushoshiki", _SCRIPTS / "arvexq_build_jushoshiki.py")
builder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(builder)
planmod = builder.planmod


def _leg(own, odds):
    return {"own": own, "odds": odds}


def _race(race_id, probs, frames=None):
    cands = []
    for n, p in probs.items():
        c = {"number": n, "name": f"馬{n}", "winProbability": p}
        if frames and n in frames:
            c["frame"] = frames[n]
        cands.append(c)
    return {"raceId": race_id, "candidates": cands}


def _win5_method():
    legs_in = []
    races = []
    for i in range(5):
        own = {1: 0.30, 2: 0.25, 3: 0.20, 4: 0.15, 5: 0.10}
        odds = {1: 2.0, 2: 3.0, 3: 5.0, 4: 8.0, 5: 12.0}
        legs_in.append(_leg(own, odds))
        races.append(_race(f"jra-2026-12-26-場-{i+1:02d}", own,
                           frames={1: 1, 2: 2, 3: 3, 4: 4, 5: 5}))
    method = planmod.build_method_win5_plan(legs_in)
    assert method is not None
    return races, method


def test_candidates_carry_own_figures_and_roles():
    races, method = _win5_method()
    builder._attach_method_candidates(races, method)
    for race in races:
        rows = race["methodCandidates"]
        # Pool order is the own-probability order.
        assert [r["number"] for r in rows] == [1, 2, 3, 4, 5]
        top = rows[0]
        assert top["winProbability"] == 0.30
        assert top["name"] == "馬1"
        assert top["frame"] == 1
        assert top["rank"] == 1
        # Own top and the market's top at once.
        assert top["role"] == "両方"
        assert all(r["role"] in ("的中率", "配当", "市場", "両方") for r in rows)


def test_candidates_match_plan_pick_probabilities():
    races, method = _win5_method()
    builder._attach_method_candidates(races, method)
    for race, leg in zip(races, method["legs"]):
        by_number = {r["number"]: r for r in race["methodCandidates"]}
        for n, p in leg["own"].items():
            if n in by_number:
                assert by_number[n]["winProbability"] == round(p, 6)


def test_market_axis_role_for_favourite_outside_own_top():
    # The favourite is only 3rd on the own estimates: its role
    # is the market's axis, and it still joins the pool.
    own = {1: 0.30, 2: 0.25, 3: 0.10, 4: 0.15, 5: 0.20}
    odds = {1: 6.0, 2: 7.0, 3: 2.0, 4: 9.0, 5: 8.0}
    legs_in = [_leg(own, odds) for _ in range(5)]
    races = [_race(f"jra-2026-12-26-場-{i+1:02d}", own) for i in range(5)]
    method = planmod.build_method_win5_plan(legs_in)
    assert method is not None
    builder._attach_method_candidates(races, method)
    rows = {r["number"]: r for r in races[0]["methodCandidates"]}
    assert rows[3]["role"] == "市場"
    assert rows[3]["rank"] == 1
