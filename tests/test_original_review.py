"""Tests for the nightly original-view review (procedure step 8).

Pins the classification of a missed race into 展開 / バイアス /
買い方 / 能力 / その他, the ticket-plan scoring per ticket type,
and the pending handling for races whose result has not settled.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import arvexq_original_review as rev


def _fp_horse(no, rank, mark="", prob=0.1):
    return {"horseNumber": no, "abilityRank": rank,
            "abilityScore": 0.0, "positionPoints": 0.0,
            "finePoints": 0.0, "score": 0.0, "probability": prob,
            "mark": mark, "reasons": []}


def _fin(finish, no, cp1=None):
    return {"finish": finish, "horseNumber": no,
            "cornerPositions": [cp1] if cp1 is not None else []}


def _detail(fp_horses, scenario, bias, plan, fins, marks=None,
            result=True):
    det = {
        "id": "jra-2026-01-01-中山-01", "date": "2026-01-01",
        "circuit": "中央", "track": "中山", "raceNumber": 1,
        "title": "テスト",
        "horses": [{"horseNumber": h["horseNumber"], "winOdds": 5.0}
                   for h in fp_horses],
        "predictionMarks": marks or [],
        "fourPillar": {"version": "original-v1", "scenario": scenario,
                       "bias": bias, "horses": fp_horses,
                       "ticketPlan": plan},
    }
    if result:
        det["result"] = {"status": "確定", "finishers": fins}
    return det


def _field(marks, ranks=None):
    """8 runners; marks maps horseNumber -> mark."""
    ranks = ranks or {}
    return [_fp_horse(no, ranks.get(no, no), marks.get(no, ""))
            for no in range(1, 9)]


NEUTRAL = {"frontBack": "neutral", "innerOuter": "neutral"}
NO_BET = {"type": "見送り", "axis": [], "partners": [], "combos": []}


class ClassifyTests(unittest.TestCase):
    def test_honmei_hit_is_not_classified(self):
        horses = _field({1: "◎", 2: "○", 3: "▲"})
        plan = {"type": "馬連", "axis": [1, 2], "partners": [],
                "combos": [[1, 2]]}
        det = _detail(horses, {"pace": "平均", "leadHorses": [1]},
                      NEUTRAL, plan,
                      [_fin(1, 1, 1), _fin(2, 2, 2), _fin(3, 3, 4)])
        row, pending = rev.review_race(det)
        self.assertFalse(pending)
        self.assertFalse(row["missed"])
        self.assertIsNone(row["category"])
        self.assertTrue(row["original"]["honmeiHit"])

    def test_pace_miss(self):
        # Called ハイ with three lead horses; only one of them went
        # forward and the front decided the race anyway.
        horses = _field({2: "◎", 4: "○", 1: "▲"},
                        ranks={4: 1, 2: 2, 1: 3})
        det = _detail(horses,
                      {"pace": "ハイ", "leadHorses": [1, 2, 3]},
                      NEUTRAL, NO_BET,
                      [_fin(1, 4, 1), _fin(2, 1, 2), _fin(3, 6, 5),
                       _fin(4, 3, 8), _fin(5, 5, 6), _fin(6, 2, 7),
                       _fin(7, 7, 3), _fin(8, 8, 4)])
        row, _ = rev.review_race(det)
        self.assertTrue(row["missed"])
        self.assertEqual(row["category"], "展開")
        self.assertIn("展開", row["flags"])

    def test_bias_miss(self):
        # Called a front bias; the closers swept the podium.
        horses = _field({2: "◎", 1: "○", 3: "▲"}, ranks={7: 3})
        det = _detail(horses, {"pace": "平均", "leadHorses": [2]},
                      {"frontBack": "front", "innerOuter": "neutral"},
                      NO_BET,
                      [_fin(1, 7, 8), _fin(2, 6, 7), _fin(3, 2, 2),
                       _fin(4, 1, 1), _fin(5, 3, 3), _fin(6, 4, 4),
                       _fin(7, 5, 5), _fin(8, 8, 6)])
        row, _ = rev.review_race(det)
        self.assertEqual(row["category"], "バイアス")

    def test_betting_miss_marks_had_it(self):
        # Marks had the winner and two of the top 3, but the wheel
        # never included the third finisher.
        horses = _field({1: "◎", 2: "○", 3: "▲", 4: "△", 5: "☆"},
                        ranks={2: 1, 1: 2})
        plan = {"type": "3連複流し", "axis": [2],
                "partners": [1, 3, 4, 5, 7, 8],
                "combos": [[2, 1, 3], [2, 1, 4], [2, 1, 5]]}
        det = _detail(horses, {"pace": "平均", "leadHorses": []},
                      NEUTRAL, plan,
                      [_fin(1, 2, 3), _fin(2, 1, 1), _fin(3, 6, 6),
                       _fin(4, 3, 2), _fin(5, 4, 4), _fin(6, 5, 5),
                       _fin(7, 7, 7), _fin(8, 8, 8)])
        row, _ = rev.review_race(det)
        self.assertEqual(row["ticket"]["hit"], False)
        self.assertEqual(row["category"], "買い方")

    def test_passed_winner_is_betting(self):
        horses = _field({1: "◎", 2: "○", 3: "▲"})
        det = _detail(horses, {"pace": "平均", "leadHorses": [1]},
                      NEUTRAL, NO_BET,
                      [_fin(1, 1, 1), _fin(2, 2, 3), _fin(3, 3, 5)])
        row, _ = rev.review_race(det)
        self.assertTrue(row["missed"])
        self.assertEqual(row["category"], "買い方")

    def test_ability_miss(self):
        # The winner sat in the bottom half of the ability ranking
        # and nothing else explains the miss.
        horses = _field({1: "◎", 2: "○", 3: "▲", 4: "△", 5: "☆"},
                        ranks={8: 7})
        det = _detail(horses, {"pace": "平均", "leadHorses": []},
                      NEUTRAL, NO_BET,
                      [_fin(1, 8, 4), _fin(2, 2, 2), _fin(3, 3, 6),
                       _fin(4, 1, 1), _fin(5, 4, 3), _fin(6, 5, 5),
                       _fin(7, 6, 7), _fin(8, 7, 8)])
        row, _ = rev.review_race(det)
        self.assertEqual(row["category"], "能力")

    def test_unclassifiable_miss_stays_other(self):
        horses = _field({1: "◎", 2: "○", 3: "▲", 4: "△", 5: "☆"},
                        ranks={3: 3})
        plan = {"type": "3連複ボックス", "axis": [],
                "partners": [1, 2, 3, 4, 5],
                "combos": [[1, 2, 3], [1, 3, 4]]}
        det = _detail(horses, {"pace": "平均", "leadHorses": []},
                      NEUTRAL, plan,
                      [_fin(1, 3, 4), _fin(2, 1, 2), _fin(3, 4, 5),
                       _fin(4, 2, 1), _fin(5, 5, 3), _fin(6, 6, 6),
                       _fin(7, 7, 7), _fin(8, 8, 8)])
        row, _ = rev.review_race(det)
        self.assertTrue(row["missed"])
        self.assertEqual(row["category"], "その他")
        self.assertEqual(row["flags"], [])

    def test_pending_and_absent(self):
        horses = _field({1: "◎"})
        det = _detail(horses, {"pace": "平均", "leadHorses": []},
                      NEUTRAL, NO_BET, [], result=False)
        row, pending = rev.review_race(det)
        self.assertIsNone(row)
        self.assertTrue(pending)
        row, pending = rev.review_race({"id": "x", "horses": []})
        self.assertIsNone(row)
        self.assertFalse(pending)


class ResearchedMarksTests(unittest.TestCase):
    """The researched original (PR #675) stamps △ on several
    horses and adds 注 / 押さえ.  Every △ must count toward
    the top-5 rates; 注 / 押さえ count only as marked."""

    def _researched_field(self):
        return _field({1: "◎", 2: "○", 3: "▲", 4: "△", 5: "△",
                       6: "△", 7: "☆", 8: "注"})

    def _fins(self, order):
        return [_fin(i + 1, no, i + 1) for i, no in enumerate(order)]

    def test_second_and_third_delta_count_in_top5(self):
        # Under the old single-horse-per-mark map only the last
        # △ survived; the 2nd △ winner would have been lost.
        for winner in (5, 6):
            horses = self._researched_field()
            order = [winner] + [n for n in (1, 2, 3, 4, 6, 7, 8)
                                if n != winner]
            det = _detail(horses, {"pace": "平均", "leadHorses": []},
                          NEUTRAL, NO_BET, self._fins(order),
                          marks=[])
            row, _ = rev.review_race(det)
            self.assertTrue(row["original"]["winnerInTop5"],
                            f"△ winner {winner} must be in top 5")
            self.assertTrue(row["original"]["winnerMarked"])

    def test_chu_and_osae_are_marked_not_top5(self):
        for mark in ("注", "押", "押さえ"):
            horses = _field({1: "◎", 2: "○", 3: "▲", 4: "△",
                             5: "△", 6: "△", 7: "☆", 8: mark},
                            ranks={8: 1})
            order = [8, 1, 2, 3, 4, 5, 6, 7]
            det = _detail(horses, {"pace": "平均", "leadHorses": []},
                          NEUTRAL, NO_BET, self._fins(order),
                          marks=[])
            row, _ = rev.review_race(det)
            self.assertFalse(row["original"]["winnerInTop5"],
                             f"{mark} must not take a top-5 slot")
            self.assertTrue(row["original"]["winnerMarked"],
                            f"{mark} must count as marked")

    def test_betting_miss_with_multiple_delta(self):
        # Winner is the 2nd △; the marks had the winner and two
        # of the top 3, but the wheel missed the 3rd finisher.
        horses = self._researched_field()
        plan = {"type": "3連複流し", "axis": [1],
                "partners": [2, 3, 4, 6], "combos": []}
        det = _detail(horses, {"pace": "平均", "leadHorses": []},
                      NEUTRAL, plan,
                      self._fins([5, 1, 7, 2, 3, 4, 6, 8]),
                      marks=[])
        row, _ = rev.review_race(det)
        self.assertTrue(row["original"]["winnerInTop5"])
        self.assertEqual(row["ticket"]["hit"], False)
        self.assertEqual(row["category"], "買い方")


class TicketTests(unittest.TestCase):
    def _act(self, top3, first2):
        by_no = {no: {"finish": i + 1, "relFirst": None}
                 for i, no in enumerate(top3)}
        return {"top3": top3, "byNo": by_no}

    def test_umaren(self):
        act = self._act([5, 2, 7], [5, 2])
        plan = {"type": "馬連", "combos": [[2, 5]]}
        self.assertTrue(rev._ticket_hit(plan, act))
        plan = {"type": "馬連", "combos": [[2, 7]]}
        self.assertFalse(rev._ticket_hit(plan, act))

    def test_wide(self):
        act = self._act([5, 2, 7], [5, 2])
        plan = {"type": "ワイド", "combos": [[2, 7]]}
        self.assertTrue(rev._ticket_hit(plan, act))
        plan = {"type": "ワイド", "combos": [[2, 9]]}
        self.assertFalse(rev._ticket_hit(plan, act))

    def test_box_and_pass(self):
        act = self._act([5, 2, 7], [5, 2])
        plan = {"type": "3連複ボックス", "partners": [2, 5, 7, 9],
                "combos": [[2, 5, 7]]}
        self.assertTrue(rev._ticket_hit(plan, act))
        self.assertIsNone(rev._ticket_hit({"type": "見送り"}, act))


class BuildTests(unittest.TestCase):
    def test_build_over_temp_packs(self):
        with tempfile.TemporaryDirectory() as td:
            api = Path(td) / "api-static"
            (api / "day").mkdir(parents=True)
            (api / "race").mkdir(parents=True)
            horses = _field({1: "◎", 2: "○", 3: "▲"})
            det = _detail(horses, {"pace": "平均", "leadHorses": [1]},
                          NEUTRAL, NO_BET,
                          [_fin(1, 1, 1), _fin(2, 2, 2), _fin(3, 3, 4)],
                          marks=[{"horseNumber": 2, "mark": "◎"},
                                 {"horseNumber": 1, "mark": "○"}])
            (api / "day" / "2026-01-01.json").write_text(json.dumps(
                {"date": "2026-01-01",
                 "races": [{"id": det["id"]},
                           {"id": "jra-2026-01-01-中山-02"}]},
                ensure_ascii=False))
            (api / "race" / f"{det['id']}.json").write_text(json.dumps(
                {"detail": det}, ensure_ascii=False))
            # A second reviewed race with NO market marks: it must
            # not dilute the market rates' denominator.
            det2 = _detail(horses, {"pace": "平均", "leadHorses": [1]},
                           NEUTRAL, NO_BET,
                           [_fin(1, 2, 2), _fin(2, 1, 1), _fin(3, 3, 4)])
            det2["id"] = "jra-2026-01-01-中山-02"
            det2["raceNumber"] = 2
            (api / "race" / "jra-2026-01-01-中山-02.json").write_text(
                json.dumps({"detail": det2}, ensure_ascii=False))
            rows, summary = rev.build(api)
            self.assertEqual(len(rows), 2)
            self.assertEqual(summary["total"]["races"], 2)
            self.assertEqual(
                summary["total"]["original"]["honmeiRate"], 0.5)
            self.assertEqual(summary["total"]["market"]["races"], 1)
            self.assertEqual(
                summary["total"]["market"]["honmeiRate"], 0.0)
            self.assertEqual(summary["pendingRaces"], [])


if __name__ == "__main__":
    unittest.main()


class MarkYardstickTests(unittest.TestCase):
    """印の処置 (2026-12-13): ◎ top-3 and marked-horse board
    rates, inserts vs the dropped base horses."""

    def test_row_and_summary_carry_the_yardsticks(self):
        horses = _field({1: "◎", 2: "○", 3: "▲", 4: "△", 5: "△"})
        horses[3]["materialInsert"] = True  # horse 4 is an insert
        det = _detail(horses, {"pace": "平均", "leadHorses": []},
                      NEUTRAL, NO_BET,
                      [_fin(1, 2), _fin(2, 1), _fin(3, 6), _fin(4, 3),
                       _fin(5, 5), _fin(6, 4), _fin(7, 7), _fin(8, 8)])
        det["fourPillar"]["materialInsertCap"] = {
            "maxInserts": 2, "baseSize": 5, "keptInserts": [4],
            "demoted": [], "droppedBase": [6, 7]}
        row, pending = rev.review_race(det)
        self.assertFalse(pending)
        o = row["original"]
        self.assertTrue(o["honmeiTop3Hit"])       # ◎ ran 2nd
        self.assertFalse(o["honmeiHit"])
        self.assertEqual(o["markedCount"], 5)
        self.assertEqual(o["markedInTop5"], 4)    # 1,2,3,5 boarded
        self.assertEqual(o["insertHorses"], [4])
        self.assertEqual(o["insertInTop5"], 0)    # insert ran 6th
        self.assertEqual(o["droppedBaseHorses"], [6, 7])
        self.assertEqual(o["droppedBaseInTop5"], 1)  # 6 ran 3rd
        agg = rev._new_agg()
        rev._fold(agg, row)
        total = rev._finish_agg(agg)["original"]
        self.assertEqual(total["honmeiTop3Rate"], 1.0)
        self.assertEqual(total["markedTop5Rate"], 0.8)
        self.assertEqual(total["insertTop5Rate"], 0.0)
        self.assertEqual(total["droppedBaseTop5Rate"], 0.5)
