import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arvexq_rewrite_publish as rp
from rewrite.analysis.forecast import RaceForecast, RunnerForecast


def _fc(marks):
    rs = tuple(RunnerForecast(number=n, name=f"h{n}", ability_score=0.0, strength=0.1,
                              pace_adjustment=1.0, pace_reasons=(), p_win=0.1, p_top2=0.2,
                              p_top3=0.3, mark=marks.get(n, ""), status="ok") for n in range(1, 9))
    return RaceForecast("r", 1.0, "ok", rs, "ok")


class T(unittest.TestCase):
    def test_nar_keeps_honmei_rest_by_odds(self):
        fc = _fc({5: "◎", 1: "○", 2: "▲", 3: "△", 4: "☆"})
        odds = {1: 9.0, 2: 3.0, 3: 20.0, 4: 30.0, 5: 4.0, 6: 2.5, 7: 6.0, 8: 50.0}
        out = rp._nar_marks_by_morning_odds(fc, odds, {"circuit": "nar"})
        m = {r.number: r.mark for r in out.runners if r.mark}
        self.assertEqual(m, {5: "◎", 6: "○", 2: "▲", 7: "△", 1: "☆"})

    def test_jra_and_off_untouched(self):
        fc = _fc({5: "◎", 1: "○"})
        odds = {n: float(n + 1) for n in range(1, 9)}
        self.assertIs(rp._nar_marks_by_morning_odds(fc, odds, {"circuit": "jra"}), fc)
        os.environ["ARVEXQ_NAR_MARKS_BY_ODDS"] = "off"
        try:
            self.assertIs(rp._nar_marks_by_morning_odds(fc, odds, {"circuit": "nar"}), fc)
        finally:
            del os.environ["ARVEXQ_NAR_MARKS_BY_ODDS"]

    def test_too_few_odds(self):
        fc = _fc({5: "◎"})
        self.assertIs(rp._nar_marks_by_morning_odds(fc, {1: 2.0}, {"circuit": "nar"}), fc)


if __name__ == "__main__":
    unittest.main()
