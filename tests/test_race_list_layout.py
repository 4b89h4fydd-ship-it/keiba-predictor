"""Race list rows: the race name must never be squeezed vertical.

2026-12-22 owner report (Nagoya venue list, photo): races
carrying many chips — 見送り plus several 期待値 badges —
showed the race name one character per line (「冬至特別A6」
printed vertically), while chip-light races (7R/8R/12R)
rendered normally.

Cause: a pick-list row is a flex anchor; the .pick-sub side
(post time + chips) is white-space:nowrap, so a chip-heavy
sub claimed nearly the whole row.  .pick-main had no floor
width, and CJK text wraps between any two characters, so the
flex layout crushed the title to a one-character column.

These tests pin the fixed shape of arvexq/ui/static/styles.css:
- the row anchor wraps (chips can drop to a second line);
- the title keeps a floor width and grows to fill its line;
- inside a pick-list row the sub may wrap among its chips
  instead of running off the screen.
"""
from pathlib import Path
import re
import unittest

CSS = Path(__file__).resolve().parents[1] / "arvexq/ui/static/styles.css"


def rule_body(source, selector):
    m = re.search(re.escape(selector) + r"\{([^}]*)\}", source)
    return m.group(1) if m else ""


class RaceListLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = CSS.read_text(encoding="utf-8")

    def test_row_anchor_wraps(self):
        self.assertIn("flex-wrap:wrap", rule_body(self.source, "ul.pick-list a"))

    def test_title_keeps_a_floor_width(self):
        body = rule_body(self.source, "ul.pick-list a>.pick-main")
        self.assertIn("flex:1 1 auto", body)
        self.assertIn("min-width:7em", body)

    def test_chips_may_wrap_inside_the_row(self):
        body = rule_body(self.source, "ul.pick-list a>.pick-sub")
        self.assertIn("white-space:normal", body)


if __name__ == "__main__":
    unittest.main()
