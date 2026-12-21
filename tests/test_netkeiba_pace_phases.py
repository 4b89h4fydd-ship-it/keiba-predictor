"""Pace-forecast phase coverage (2026-12-21 repair).

On 2026-12-21 the collected pace material carried the AI
diagram's start positions for 47 of 48 races but its 3rd /
4th corner positions for only one race (佐賀12R), leaving
the model's pace_c3 / pace_c4 features a constant.  Two
collector habits caused it:

  * parse_pace stopped at the first reader that produced
    anything, so a page whose static figure (start only)
    parsed never had its DevelopImg02/03 (the corner
    figures) read;
  * _ai_script_positions discarded every phase when one
    phase's diagram did not match the field.

parse_pace now fills missing phases from the later readers
in the chain's existing priority order (the label-based
chip heuristic stays the last resort, so the 実走#2/#3
misattribution does not come back), and the script reader
validates each phase against the field on its own.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import netkeiba_direct_collect as nk

ROSTER = {str(i): {"name": f"テスト{i}"} for i in (1, 2, 3)}

# The static figure (start only, inside AiTenkaiArea01) and
# a DevelopImg03 block on the same page.
STATIC_PLUS_C4_HTML = """
<div class="AiTenkaiArea01">
<div class="DevelopImg01">
<span class="HorseIcon" id="Horse1" style="top:0%;left:0%">
<span class="Waku">1</span></span>
<span class="HorseIcon" id="Horse2" style="top:0%;left:20%">
<span class="Waku">2</span></span>
<span class="HorseIcon" id="Horse3" style="top:30%;left:10%">
<span class="Waku">3</span></span>
</div>
<span class="Data Pace_S NoCheckData">S</span>
</div>
<div class="DevelopImg03">
<span class="HorseIcon" id="Horse3"><span class="Waku">3</span></span>
<span class="HorseIcon" id="Horse2"><span class="Waku">2</span></span>
<span class="HorseIcon" id="Horse1"><span class="Waku">1</span></span>
</div>
"""

# Corner02's diagram names a fourth horse that is not in
# the field; Corner01 / Corner03 match the field.
SCRIPT_ONE_BAD_PHASE_HTML = r"""
<script>
var update = "if (!c1 && !c2) { switch (corner) {\n"
+ "case \'Corner01\':\n"
+ "$(\"#Horse1\").css({ \'top\':\'0%\', \'left\':\'0%\' });"
+ "$(\"#Horse2\").css({ \'top\':\'0%\', \'left\':\'20%\' });"
+ "$(\"#Horse3\").css({ \'top\':\'30%\', \'left\':\'10%\' });"
+ "break;\n"
+ "case \'Corner02\':\n"
+ "$(\"#Horse1\").css({ \'top\':\'0%\', \'left\':\'0%\' });"
+ "$(\"#Horse2\").css({ \'top\':\'0%\', \'left\':\'20%\' });"
+ "$(\"#Horse3\").css({ \'top\':\'30%\', \'left\':\'10%\' });"
+ "$(\"#Horse4\").css({ \'top\':\'40%\', \'left\':\'0%\' });"
+ "break;\n"
+ "case \'Corner03\':\n"
+ "$(\"#Horse2\").css({ \'top\':\'0%\', \'left\':\'0%\' });"
+ "$(\"#Horse3\").css({ \'top\':\'0%\', \'left\':\'15%\' });"
+ "$(\"#Horse1\").css({ \'top\':\'40%\', \'left\':\'0%\' });"
+ "break; } }";
</script>
"""


class PacePhaseFillTests(TestCase):
    def test_static_start_filled_with_develop_c4(self):
        result = nk.parse_pace(STATIC_PLUS_C4_HTML, ROSTER, "jra")
        self.assertIsNotNone(result)
        groups = result["positions_groups"]
        self.assertEqual(groups["start"], [[2, 1], [3]])
        self.assertEqual(groups["c4"], [[3, 2, 1]])
        self.assertNotIn("c3", groups)

    def test_script_drops_only_the_mismatching_phase(self):
        result = nk.parse_pace(SCRIPT_ONE_BAD_PHASE_HTML,
                               ROSTER, "jra")
        self.assertIsNotNone(result)
        groups = result["positions_groups"]
        self.assertEqual(groups["start"], [[2, 1], [3]])
        self.assertEqual(groups["c4"], [[3, 2], [1]])
        self.assertNotIn("c3", groups)


if __name__ == "__main__":
    import unittest
    unittest.main()
