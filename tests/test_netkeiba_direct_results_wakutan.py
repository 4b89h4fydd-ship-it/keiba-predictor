#!/usr/bin/env python3
"""枠単（netkeiba 表記の枠連単）の回帰テスト。

netkeiba の結果ページは枠連単を「枠単」と表記する（行クラスも
Wakutan）。別名表に「枠単」が無い間、この行はラベル不一致で
丸ごと落ち、2026-11-29 金沢の8レースで枠連単だけが直接取得側
から欠けた（パック＝公式側には存在）。フィクスチャは金沢1Rの
実ページの払戻表そのまま（値も実値）。

実行: ~/workspace/ranking-venv/bin/python3 -m unittest \
        test_netkeiba_direct_results_wakutan -v
"""
import importlib.util
import sys
import unittest
from pathlib import Path

from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent


def _load(name: str, *candidates: Path):
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location(name, path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod
            spec.loader.exec_module(mod)
            return mod
    return None


nk = _load("netkeiba_direct_results",
           HERE / "netkeiba_direct_results.py",
           HERE.parent / "scripts" / "netkeiba_direct_results.py")
pp = _load("payout_parser",
           HERE / "payout_parser.py",
           HERE.parent / "arvexq" / "ingest" / "payout_parser.py")

# 金沢1R（2026-11-29）の実払戻表。枠単の行がワイドと馬単の間に
# ある実レイアウトをそのまま再現している。
KANAZAWA_1R_PAYOUT_HTML = """
<html><body>
<table summary="払戻し" class="Payout_Detail_Table">
<tr class="Tansho">
<th>単勝</th>
<td  class="Result">
<div><span>2</span></div>
<div><span></span></div>
<div><span></span></div>
</td>
<td class="Payout"><span>170円</span></td>
<td class="Ninki"><span>1人気</span></td>
</tr>
<tr class="Fukusho">
<th>複勝</th>
<td  class="Result">
<div><span>2</span></div>
<div><span></span></div>
<div><span></span></div><div><span>8</span></div>
<div><span></span></div>
<div><span></span></div><div><span>3</span></div>
<div><span></span></div>
<div><span></span></div>
</td>
<td class="Payout"><span>100円<br />220円<br />160円</span></td>
<td class="Ninki"><span>1人気<br />5人気<br />3人気</span></td>
</tr>
<tr class="Wakuren">
<th>枠連</th>
<td  class="Result">
<ul>
<li><span>2</span></li>
<li><span>8</span></li>
<li></li>
</ul>
</td>
<td class="Payout"><span>570円</span></td>
<td class="Ninki"><span>2人気</span></td>
</tr>
<tr class="Umaren">
<th>馬連</th>
<td  class="Result">
<ul>
<li><span>2</span></li>
<li><span>8</span></li>
<li></li>
</ul>
</td>
<td class="Payout"><span>1,020円</span></td>
<td class="Ninki"><span>4人気</span></td>
</tr>
</table>
<table summary="払戻し" class="Payout_Detail_Table">
<tr class="Wide">
<th>ワイド</th>
<td  class="Result">
<ul>
<li><span>2</span></li>
<li><span>8</span></li>
<li></li>
</ul><ul>
<li><span>2</span></li>
<li><span>3</span></li>
<li></li>
</ul><ul>
<li><span>3</span></li>
<li><span>8</span></li>
<li></li>
</ul>
</td>
<td class="Payout"><span>420円<br />250円<br />1,410円</span></td>
<td class="Ninki"><span>4人気<br />3人気<br />12人気</span></td>
</tr>
<tr class="Wakutan">
<th>枠単</th>
<td  class="Result">
<ul>
<li><span>2</span></li>
<li><span>8</span></li>
<li></li>
</ul>
</td>
<td class="Payout"><span>860円</span></td>
<td class="Ninki"><span>3人気</span></td>
</tr>
<tr class="Umatan">
<th>馬単</th>
<td  class="Result">
<ul>
<li><span>2</span></li>
<li><span>8</span></li>
<li></li>
</ul>
</td>
<td class="Payout"><span>900円</span></td>
<td class="Ninki"><span>3人気</span></td>
</tr>
<tr class="Fuku3">
<th>3連複</th>
<td  class="Result">
<ul>
<li><span>2</span></li>
<li><span>3</span></li>
<li><span>8</span></li>
</ul>
</td>
<td class="Payout"><span>2,310円</span></td>
<td class="Ninki"><span>8人気</span></td>
</tr>
<tr class="Tan3">
<th>3連単</th>
<td  class="Result">
<ul>
<li><span>2</span></li>
<li><span>8</span></li>
<li><span>3</span></li>
</ul>
</td>
<td class="Payout"><span>4,240円</span></td>
<td class="Ninki"><span>13人気</span></td>
</tr>
</table>
</body></html>
"""

# 金沢4Rの実値：1着の枠（8）が2着の枠（7）より大きい。組合せは
# ソートせず着順どおりに保持されなければならない。
WAKUTAN_ORDER_HTML = """
<html><body>
<table class="Payout_Detail_Table">
<tr class="Wakutan"><th>枠単</th>
<td class="Result"><ul><li><span>8</span></li><li><span>7</span></li><li></li></ul></td>
<td class="Payout"><span>810円</span></td>
<td class="Ninki"><span>2人気</span></td></tr>
</table>
</body></html>
"""

EXPECTED_KANAZAWA_1R = {
    ("単勝", "2"): 170,
    ("複勝", "2"): 100, ("複勝", "8"): 220, ("複勝", "3"): 160,
    ("枠連", "2-8"): 570,
    ("馬連", "2-8"): 1020,
    ("ワイド", "2-8"): 420, ("ワイド", "2-3"): 250,
    ("ワイド", "3-8"): 1410,
    ("枠連単", "2-8"): 860,
    ("馬単", "2-8"): 900,
    ("3連複", "2-3-8"): 2310,
    ("3連単", "2-8-3"): 4240,
}


def _payout_map(payouts):
    return {(p["type"], p["combination"]): p["amount"] for p in payouts}


@unittest.skipIf(nk is None, "netkeiba_direct_results not found")
class TestWakutanDirect(unittest.TestCase):
    def test_kanazawa_1r_full_payouts(self):
        soup = BeautifulSoup(KANAZAWA_1R_PAYOUT_HTML, "html.parser")
        got = _payout_map(nk.parse_payouts(soup))
        self.assertEqual(got, EXPECTED_KANAZAWA_1R)

    def test_wakutan_is_not_umatan_or_wakuren(self):
        soup = BeautifulSoup(KANAZAWA_1R_PAYOUT_HTML, "html.parser")
        got = _payout_map(nk.parse_payouts(soup))
        self.assertEqual(got[("枠連単", "2-8")], 860)
        self.assertEqual(got[("馬単", "2-8")], 900)
        self.assertEqual(got[("枠連", "2-8")], 570)

    def test_wakutan_combination_keeps_finish_order(self):
        soup = BeautifulSoup(WAKUTAN_ORDER_HTML, "html.parser")
        got = _payout_map(nk.parse_payouts(soup))
        self.assertEqual(got, {("枠連単", "8-7"): 810})


@unittest.skipIf(pp is None, "payout_parser not found")
class TestWakutanProductionParser(unittest.TestCase):
    def test_kanazawa_1r_full_payouts(self):
        soup = BeautifulSoup(KANAZAWA_1R_PAYOUT_HTML, "html.parser")
        got = _payout_map(pp.parse_payouts(soup))
        self.assertEqual(got, EXPECTED_KANAZAWA_1R)


if __name__ == "__main__":
    unittest.main()
