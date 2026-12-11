"""Detection rules for scripts/arvexq_triple_scratch_watch.py.

The watch exists because of the 2026-12-11 船橋 accident: 10R
7番 ジーティーアムール was 競走除外 during the day, the official
odds feed expressed it by dropping the horse from its list, and
the published triple plan — built before the exclusion — kept
the horse in its pairs all the way into the formal post.  These
tests pin the feed's rule (a runner missing from a newer feed is
out), the trigger's scope (horses the plans actually bet on),
and the freeze rule (a detection after the formal post is due
is reported, never rebuilt over).
"""
import importlib.util
import json
from pathlib import Path

_MODULE_PATH = (Path(__file__).resolve().parents[1] / "scripts"
                / "arvexq_triple_scratch_watch.py")
_spec = importlib.util.spec_from_file_location("arvexq_triple_scratch_watch",
                                              _MODULE_PATH)
watch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(watch)

RACE = "nar-2026-12-11-船橋-10"
DATE = "2026-12-11"


def _pack(numbers=(1, 2, 3, 7), stamp="15:01:36"):
    return {
        "id": RACE,
        "date": DATE,
        "oddsUpdatedAt": stamp,
        "horses": [{"horseNumber": n, "name": f"馬{n}"} for n in numbers],
    }


def _live(rows, at="2026-12-11T06:37:46Z", ok=True, race_id=RACE):
    return {"ok": ok, "race_id": race_id, "oddsUpdatedAt": at, "odds": rows}


def _row(n, scratched=False):
    return {"horse_no": n, "win_odds": 3.0, "scratched": scratched}


def _plan(pairs_by_plan=None):
    if pairs_by_plan is None:
        pairs_by_plan = {
            "honsen": [{"firstNumber": 1, "secondNumber": 7},
                       {"firstNumber": 7, "secondNumber": 1}],
        }
    plans = {}
    for name, pairs in pairs_by_plan.items():
        plans[name] = {"legs": [{"raceId": RACE, "pairs": pairs}]}
    return {"date": DATE, "venue": "船橋", "plans": plans}


# --- plan_numbers: the trigger's scope -------------------------------

def test_plan_numbers_collects_pairs_from_every_plan():
    plan = _plan({
        "honsen": [{"firstNumber": 1, "secondNumber": 7}],
        "highPayout": [{"firstNumber": 2, "secondNumber": 3}],
    })
    assert watch.plan_numbers(plan) == {RACE: {1, 2, 3, 7}}


def test_plan_numbers_ignores_malformed_entries():
    plan = {"plans": {"honsen": {"legs": [
        {"raceId": RACE, "pairs": [{"firstNumber": "x"}, None,
                                   {"firstNumber": 5, "secondNumber": 6}]},
        {"pairs": []},
    ]}}}
    assert watch.plan_numbers(plan) == {RACE: {5, 6}}


# --- out_numbers: the feed's rule ------------------------------------

def test_out_numbers_missing_runner_is_out():
    # The accident itself: the feed simply has no row for 7.
    live = _live([_row(1), _row(2), _row(3)])
    assert watch.out_numbers(live, RACE, _pack()) == {7}


def test_out_numbers_flagged_row_is_out():
    live = _live([_row(1), _row(2), _row(3), _row(7, scratched=True)])
    assert watch.out_numbers(live, RACE, _pack()) == {7}


def test_out_numbers_full_field_is_clear():
    live = _live([_row(1), _row(2), _row(3), _row(7)])
    assert watch.out_numbers(live, RACE, _pack()) == set()


def test_out_numbers_unusable_feeds_judge_nothing():
    full = [_row(1), _row(2), _row(3), _row(7)]
    assert watch.out_numbers(None, RACE, _pack()) is None
    assert watch.out_numbers(_live(full, ok=False), RACE, _pack()) is None
    assert watch.out_numbers(_live(full, race_id="nar-2026-12-11-船橋-11"),
                             RACE, _pack()) is None
    assert watch.out_numbers(_live([]), RACE, _pack()) is None
    assert watch.out_numbers(_live(full, at="not-a-date"),
                             RACE, _pack()) is None


def test_out_numbers_stale_feed_judges_nothing():
    # The feed is older than the pack's odds stamp: the pack
    # already reflects newer information, so a horse missing
    # from the stale feed is not evidence of a scratch.
    live = _live([_row(1), _row(2), _row(3)], at="2026-12-11T05:00:00Z")
    assert watch.out_numbers(live, RACE, _pack(stamp="15:01:36")) is None


# --- detect: end to end over a fixture tree --------------------------

def _write_tree(tmp_path, plan, pack, live):
    api = tmp_path / "api-static"
    (api / "triple-umantan").mkdir(parents=True)
    (api / "race").mkdir()
    (api / "live-odds").mkdir()
    (api / "triple-umantan" / f"{DATE}.json").write_text(
        json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    (api / "race" / f"{RACE}.json").write_text(
        json.dumps({"detail": pack}, ensure_ascii=False), encoding="utf-8")
    (api / "live-odds" / f"{RACE}.json").write_text(
        json.dumps(live, ensure_ascii=False), encoding="utf-8")
    return str(api)


def test_detect_flags_planned_horse_dropped_by_feed(tmp_path):
    api = _write_tree(tmp_path, _plan(), _pack(),
                      _live([_row(1), _row(2), _row(3)]))
    assert watch.detect(DATE, api) == {RACE: [7]}


def test_detect_ignores_unplanned_horse_dropped_by_feed(tmp_path):
    # 3番 left the field but no plan bets on it: the printed
    # pairs are unaffected, so no rebuild is triggered.
    plan = _plan({"honsen": [{"firstNumber": 1, "secondNumber": 2}]})
    api = _write_tree(tmp_path, plan, _pack(),
                      _live([_row(1), _row(2), _row(7)]))
    assert watch.detect(DATE, api) == {}


def test_detect_no_plan_no_hits(tmp_path):
    assert watch.detect(DATE, str(tmp_path)) == {}


# --- decide: the freeze rule outranks a rebuild ----------------------

def test_decide():
    assert watch.decide({}, None, False) == "clear"
    assert watch.decide({RACE: [7]}, None, False) == "rebuild"
    assert watch.decide({RACE: [7]}, "formal post was due", False) \
        == "report-only"
    assert watch.decide({RACE: [7]}, None, True) == "report-only"
