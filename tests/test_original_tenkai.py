"""展開 (tenkai): the own pace projection cross-checked with
netkeiba's (owner 2026-12-21, "データを元に展開出して
照らし合わせて").

Until this change the original's pace inputs were netkeiba's
forecast percentiles (features the reasons never cite) and the
procedure's own scenario, whose points the 2026-12-20 design
zeroed — so a race's development could not be seen anywhere in
the dealing, and on 2026-12-21 名古屋12R the ◎ was dealt with
the pace reading contributing nothing at all.  These tests pin
the overlay in arvexq_netkeiba_original.py:

  * the projection is read off the horses' own last five runs
    (corner positions): projected start order, front count,
    pace call, contest flag; a horse with fewer than two
    recorded runs is not projected at all;
  * the points follow the procedure's pace rules — a lone
    front-runner gains, contested front-runners lose, back
    runners gain in a high pace and lose in a slow one, an
    average pace moves nobody;
  * netkeiba's diagram moderates: a pace call the two readings
    disagree on halves every point, a style-class contradiction
    halves that horse again, and both partings are named in the
    block's mismatches.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import arvexq_netkeiba_original as orig


def run(date, first, last=None, field=10):
    return {"date": date, "fieldSize": field,
            "cornerPositions": [first, first if last is None else last]}


def horse(number, runs):
    return {"horseNumber": number, "recentRaces": runs}


def detail(*horses):
    return {"horses": list(horses)}


# #1 lone front-runner (leads or sits 1st-2nd), #2 mid, #3 back.
LONE = detail(
    horse(1, [run("2026-12-01", 1), run("2026-11-20", 2),
              run("2026-11-05", 1)]),
    horse(2, [run("2026-12-01", 5), run("2026-11-20", 6),
              run("2026-11-05", 5)]),
    horse(3, [run("2026-12-01", 9), run("2026-11-20", 8),
              run("2026-11-05", 9)]),
)
# Four front horses, two of them regular leaders; one closer.
HOT = detail(
    horse(1, [run("2026-12-01", 1), run("2026-11-20", 1),
              run("2026-11-05", 2)]),
    horse(2, [run("2026-12-01", 2), run("2026-11-20", 1),
              run("2026-11-05", 1)]),
    horse(3, [run("2026-12-01", 3), run("2026-11-20", 2),
              run("2026-11-05", 3)]),
    horse(4, [run("2026-12-01", 2), run("2026-11-20", 3),
              run("2026-11-05", 2)]),
    horse(5, [run("2026-12-01", 9), run("2026-11-20", 9),
              run("2026-11-05", 8)]),
)


def mat(label=None, cells=None):
    return {"paceLabel": label, "horses": cells or {}}


def cell(rank=None, pct=None, style=None):
    out = {}
    if rank is not None:
        out["pace"] = {"start": {"rank": rank, "pct": pct}}
    if style is not None:
        out["styleClass"] = style
    return out


class TestProjection(TestCase):
    def test_lone_front_makes_a_slow_call(self):
        proj = orig._own_pace_projection(LONE, [1, 2, 3])
        self.assertEqual(proj["pace"], "スロー")
        self.assertEqual(proj["frontCount"], 1)
        self.assertFalse(proj["contest"])
        self.assertEqual(proj["order"], [1, 2, 3])
        self.assertEqual(proj["horses"][1]["group"], "front")
        self.assertEqual(proj["horses"][3]["group"], "back")

    def test_four_fronts_and_two_leaders_make_a_contest(self):
        proj = orig._own_pace_projection(HOT, [1, 2, 3, 4, 5])
        self.assertEqual(proj["pace"], "ハイ")
        self.assertEqual(proj["frontCount"], 4)
        self.assertTrue(proj["contest"])

    def test_one_recorded_run_is_not_projected(self):
        det = detail(horse(1, [run("2026-12-01", 1)]),
                     horse(2, [run("2026-12-01", 5),
                               run("2026-11-20", 6)]))
        proj = orig._own_pace_projection(det, [1, 2])
        self.assertNotIn(1, proj["horses"])
        self.assertIn(2, proj["horses"])

    def test_no_corner_data_no_call(self):
        det = detail(horse(1, [{"date": "2026-12-01", "fieldSize": 10}]),
                     horse(2, [{"date": "2026-12-01", "fieldSize": 10}]))
        proj = orig._own_pace_projection(det, [1, 2])
        self.assertIsNone(proj["pace"])
        self.assertEqual(proj["order"], [])


class TestOverlayPoints(TestCase):
    def test_agreed_slow_pace_credits_the_lone_front(self):
        pts, reasons, block = orig._tenkai_overlay(
            LONE, mat("S"), [1, 2, 3])
        self.assertEqual(pts[1], 1.0)
        self.assertEqual(pts[3], -1.0)
        self.assertNotIn(2, pts)
        self.assertTrue(block["paceAgreement"])
        self.assertEqual(reasons[1][0]["step"], "tenkai")

    def test_disagreed_pace_halves_every_point(self):
        pts, reasons, _ = orig._tenkai_overlay(
            LONE, mat("H"), [1, 2, 3])
        self.assertEqual(pts[1], 0.5)
        self.assertEqual(pts[3], -0.5)
        self.assertIn("割引", reasons[1][0]["label"])

    def test_contested_high_pace(self):
        pts, _, block = orig._tenkai_overlay(HOT, mat("H"),
                                             [1, 2, 3, 4, 5])
        self.assertTrue(block["paceAgreement"])
        for n in (1, 2, 3, 4):
            self.assertEqual(pts[n], -1.0)
        self.assertEqual(pts[5], 1.0)

    def test_average_pace_moves_nobody(self):
        det = detail(
            horse(1, [run("2026-12-01", 2), run("2026-11-20", 3)]),
            horse(2, [run("2026-12-01", 3), run("2026-11-20", 2)]),
            horse(3, [run("2026-12-01", 9), run("2026-11-20", 9)]))
        pts, _, block = orig._tenkai_overlay(det, mat("M"), [1, 2, 3])
        self.assertEqual(block["own"]["pace"], "平均")
        self.assertEqual(pts, {})

    def test_style_contradiction_halves_and_is_named(self):
        cells = {"1": cell(style="差し")}
        pts, _, block = orig._tenkai_overlay(
            LONE, mat("S", cells), [1, 2, 3])
        self.assertEqual(pts[1], 0.5)
        kinds = {(m["horseNumber"], m["kind"])
                 for m in block["mismatches"]}
        self.assertIn((1, "style"), kinds)

    def test_position_parting_is_named(self):
        # netkeiba's diagram puts the back horse #3 at the
        # front of the start (pct 0.1 against its own 0.9).
        cells = {"3": cell(rank=1, pct=0.1)}
        _, _, block = orig._tenkai_overlay(
            LONE, mat("S", cells), [1, 2, 3])
        kinds = {(m["horseNumber"], m["kind"])
                 for m in block["mismatches"]}
        self.assertIn((3, "position"), kinds)

    def test_no_netkeiba_data_still_reads_own(self):
        pts, _, block = orig._tenkai_overlay(LONE, mat(), [1, 2, 3])
        self.assertEqual(pts[1], 1.0)
        self.assertIsNone(block["paceAgreement"])
        self.assertIsNone(block["netkeiba"]["pace"])


class TestWeight(TestCase):
    def test_default_weight(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(orig.tenkai_weight(), 0.25)

    def test_env_override_and_kill_switch(self):
        with patch.dict(os.environ,
                        {"ARVEXQ_ORIGINAL_TENKAI_WEIGHT": "0"}):
            self.assertEqual(orig.tenkai_weight(), 0.0)
        with patch.dict(os.environ,
                        {"ARVEXQ_ORIGINAL_TENKAI_WEIGHT": "0.3"}):
            self.assertEqual(orig.tenkai_weight(), 0.3)
        with patch.dict(os.environ,
                        {"ARVEXQ_ORIGINAL_TENKAI_WEIGHT": "x"}):
            self.assertEqual(orig.tenkai_weight(), 0.25)
