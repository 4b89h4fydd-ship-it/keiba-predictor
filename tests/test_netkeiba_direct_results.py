#!/usr/bin/env python3
"""netkeiba_direct_results の単体テスト。

パーサは合成 HTML フィクスチャ（PC版・スマホ版・地方版の
実レイアウトを模したもの）で検証し、出力が発行パックの
detail.result ブロックと同形であることを確認する。状態判定
（settled / provisional / pending / failed の切り分け）も
対象に含む。

実行: ~/workspace/ranking-venv/bin/python3 -m unittest \
        test_netkeiba_direct_results -v
"""
import importlib.util
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
_script = HERE / "netkeiba_direct_results.py"
if not _script.is_file():
    _script = HERE.parent / "scripts" / "netkeiba_direct_results.py"
spec = importlib.util.spec_from_file_location(
    "netkeiba_direct_results", _script)
nk = importlib.util.module_from_spec(spec)
sys.modules["netkeiba_direct_results"] = nk
spec.loader.exec_module(nk)


# PC版（中央）: 専用列が全部ある結果表 + 払戻表
DESKTOP_HTML = """
<html><head><title>レース結果</title></head><body>
<table class="race_table_01">
<tr><th>着順</th><th>枠番</th><th>馬番</th><th>馬名</th><th>性齢</th>
<th>斤量</th><th>騎手</th><th>タイム</th><th>着差</th>
<th>コーナー通過順</th><th>人気</th><th>単勝オッズ</th><th>後3F</th>
<th>馬体重</th></tr>
<tr><td>1</td><td>8</td><td>12</td><td>バトルナイト</td><td>牡2</td>
<td>56.0</td><td>富田</td><td>1:54.1</td><td></td><td>2-2-2-1</td>
<td>4</td><td>7.1</td><td>37.7</td><td>518(-2)</td></tr>
<tr><td>2</td><td>6</td><td>8</td><td>ハイウェイワン</td><td>牡2</td>
<td>56.0</td><td>川田</td><td>1:55.3</td><td>7</td><td>3-3-3-3</td>
<td>1</td><td>2.0</td><td>38.4</td><td>504(-4)</td></tr>
<tr><td>3</td><td>2</td><td>2</td><td>アルギエバ</td><td>牡2</td>
<td>56.0</td><td>浜中</td><td>1:55.6</td><td>2</td><td>10-10-4-4</td>
<td>9</td><td>44.5</td><td>38.6</td><td>464(0)</td></tr>
</table>
<table class="Payout_Detail_Table">
<tr><th>単勝</th><td>12</td><td>710円</td><td>4番人気</td></tr>
<tr><th>複勝</th><td>12<br>8<br>2</td><td>280円<br>110円<br>880円</td>
<td>4番人気<br>1番人気<br>9番人気</td></tr>
<tr><th>枠連</th><td>6<br>8</td><td>760円</td><td>3番人気</td></tr>
<tr><th>馬連</th><td>8<br>12</td><td>910円</td><td>4番人気</td></tr>
<tr><th>ワイド</th><td>8<br>12<br>2<br>12<br>2<br>8</td>
<td>500円<br>3,680円<br>1,760円</td><td></td></tr>
<tr><th>馬単</th><td>12 - 8</td><td>2,070円</td><td>7番人気</td></tr>
<tr><th>3連複</th><td>2 - 8 - 12</td><td>7,940円</td><td>18番人気</td></tr>
<tr><th>3連単</th><td>12 - 8 - 2</td><td>39,360円</td><td>64番人気</td></tr>
</table>
</body></html>
"""

# スマホ版: 着差・人気・コーナー列なし。タイムセルに着差と
# 上がり3F、オッズセルに「倍 人気」が入る。コーナー通過順位表と
# ラップ表が別にある。
SMARTPHONE_HTML = """
<html><head><title>レース結果</title></head><body>
<table class="RaceTable01">
<tr><th>着順</th><th>枠</th><th>馬番</th><th>馬名</th><th>タイム</th>
<th>単勝オッズ</th><th>馬体重</th></tr>
<tr><td>1</td><td>1</td><td>1</td><td>イチバン</td>
<td>1:13.3 (36.7)</td><td>2.1倍 1人気</td><td>486(-4)</td></tr>
<tr><td>2</td><td>2</td><td>3</td><td>ニバン</td>
<td>1:13.4 1 (37.0)</td><td>8.2倍 4人気</td><td>470(+2)</td></tr>
<tr><td>3</td><td>3</td><td>5</td><td>サンバン</td>
<td>1:14.2 アタマ (37.5)</td><td>4.0倍 2人気</td><td>500(0)</td></tr>
</table>
<table class="Corner_Num">
<tr><td>1コーナー</td><td>1,3,5</td></tr>
<tr><td>2コーナー</td><td>1,3,5</td></tr>
<tr><td>3コーナー</td><td>1,3,5</td></tr>
<tr><td>4コーナー</td><td>1,3,5</td></tr>
</table>
<table class="RaceLapTime">
<tr><th>200m</th><th>400m</th><th>600m</th></tr>
<tr><td>12.4 12.4</td><td>24.1 11.7</td><td>37.2 13.1</td></tr>
</table>
<p>払戻が確定しました</p>
</body></html>
"""

# 速報: 結果表はあるが払戻が無く「確定」の文字も無い
PROVISIONAL_HTML = """
<html><body>
<table>
<tr><th>着順</th><th>枠番</th><th>馬番</th><th>馬名</th><th>タイム</th>
<th>人気</th><th>単勝オッズ</th></tr>
<tr><td>1</td><td>1</td><td>2</td><td>ハヤイホース</td><td>1:30.0</td>
<td>1</td><td>1.8</td></tr>
<tr><td>2</td><td>2</td><td>4</td><td>ツギノホース</td><td>1:30.4</td>
<td>3</td><td>5.6</td></tr>
<tr><td>3</td><td>3</td><td>6</td><td>サードホース</td><td>1:30.9</td>
<td>2</td><td>3.4</td></tr>
</table>
</body></html>
"""

# 未確定: 出馬表だけのページ（結果表がまだ無い）
PENDING_HTML = """
<html><body>
<table>
<tr><th>枠番</th><th>馬番</th><th>馬名</th><th>性齢</th><th>騎手</th></tr>
<tr><td>1</td><td>1</td><td>コレカラ</td><td>牡3</td><td>誰か</td></tr>
<tr><td>2</td><td>2</td><td>マダダヨ</td><td>牝3</td><td>誰か</td></tr>
</table>
</body></html>
"""

# 結果表はあるが2頭しか読めない（壊れたページ）
BROKEN_HTML = """
<html><body>
<table>
<tr><th>着順</th><th>馬番</th><th>馬名</th></tr>
<tr><td>1</td><td>1</td><td>イチバン</td></tr>
<tr><td>2</td><td>2</td><td>ニバン</td></tr>
</table>
</body></html>
"""

# 枠連単が馬連の直後にある払戻表（幻の馬連を作らないこと）
WAKU_EXACTA_HTML = """
<html><body>
<table>
<tr><th>着順</th><th>馬番</th><th>馬名</th></tr>
<tr><td>1</td><td>7</td><td>ナナバン</td></tr>
<tr><td>2</td><td>14</td><td>ジュウヨン</td></tr>
<tr><td>3</td><td>3</td><td>サンバン</td></tr>
</table>
<table class="Payout_Detail_Table">
<tr><th>馬連</th><td>7 - 14</td><td>910円</td></tr>
<tr><th>枠連単</th><td>4 - 7</td><td>1,500円</td></tr>
</table>
</body></html>
"""


class TestDesktopParse(unittest.TestCase):
    def test_finishers(self):
        result = nk.parse_result_html(DESKTOP_HTML)
        self.assertIsNotNone(result)
        self.assertEqual(result["status"], "確定")
        self.assertEqual(result["source"], "netkeiba結果")
        fins = result["finishers"]
        self.assertEqual([f["horseNumber"] for f in fins], [12, 8, 2])
        top = fins[0]
        self.assertEqual(top["finish"], 1)
        self.assertEqual(top["finishLabel"], "1着")
        self.assertEqual(top["frameNumber"], 8)
        self.assertEqual(top["name"], "バトルナイト")
        self.assertEqual(top["timeSeconds"], 114.1)
        self.assertEqual(top["marginText"], "")
        self.assertEqual(top["cornerPositions"], [2, 2, 2, 1])
        self.assertEqual(top["winOdds"], 7.1)
        self.assertEqual(top["popularity"], 4)
        self.assertEqual(top["bodyWeight"], 518)
        self.assertEqual(top["bodyWeightChange"], -2)
        self.assertEqual(top["last3fSeconds"], 37.7)
        self.assertEqual(top["last3FSeconds"], 37.7)

    def test_payouts(self):
        result = nk.parse_result_html(DESKTOP_HTML)
        by_type = {}
        for p in result["payouts"]:
            by_type.setdefault(p["type"], []).append(
                (p["combination"], p["amount"]))
        self.assertEqual(by_type["単勝"], [("12", 710)])
        self.assertEqual(by_type["複勝"],
                         [("12", 280), ("8", 110), ("2", 880)])
        self.assertEqual(by_type["枠連"], [("6-8", 760)])
        self.assertEqual(by_type["馬連"], [("8-12", 910)])
        self.assertEqual(by_type["ワイド"],
                         [("8-12", 500), ("2-12", 3680), ("2-8", 1760)])
        self.assertEqual(by_type["馬単"], [("12-8", 2070)])
        self.assertEqual(by_type["3連複"], [("2-8-12", 7940)])
        self.assertEqual(by_type["3連単"], [("12-8-2", 39360)])

    def test_classify_settled(self):
        state, result, error = nk.classify_page(DESKTOP_HTML)
        self.assertEqual(state, "settled")
        self.assertIsNotNone(result)
        self.assertIsNone(error)


class TestSmartphoneParse(unittest.TestCase):
    def test_embedded_facts(self):
        result = nk.parse_result_html(SMARTPHONE_HTML)
        self.assertIsNotNone(result)
        fins = {f["horseNumber"]: f for f in result["finishers"]}
        self.assertEqual(fins[1]["marginText"], "")
        self.assertEqual(fins[3]["marginText"], "1")
        self.assertEqual(fins[5]["marginText"], "アタマ")
        self.assertEqual(fins[1]["last3fSeconds"], 36.7)
        self.assertEqual(fins[3]["winOdds"], 8.2)
        self.assertEqual(fins[3]["popularity"], 4)
        self.assertEqual(fins[1]["bodyWeightChange"], -4)

    def test_corner_table_fill(self):
        result = nk.parse_result_html(SMARTPHONE_HTML)
        fins = {f["horseNumber"]: f for f in result["finishers"]}
        self.assertEqual(fins[1]["cornerPositions"], [1, 1, 1, 1])
        self.assertEqual(fins[5]["cornerPositions"], [3, 3, 3, 3])

    def test_lap_times(self):
        result = nk.parse_result_html(SMARTPHONE_HTML)
        self.assertEqual(result["raceLapTimes"], [12.4, 11.7, 13.1])


class TestClassification(unittest.TestCase):
    def test_provisional(self):
        state, result, _ = nk.classify_page(PROVISIONAL_HTML)
        self.assertEqual(state, "provisional")
        self.assertEqual(result["status"], "速報")
        self.assertEqual(result["payouts"], [])

    def test_pending(self):
        self.assertFalse(nk.has_result_table(PENDING_HTML))
        state, result, error = nk.classify_page(PENDING_HTML)
        self.assertEqual(state, "pending")
        self.assertIsNone(result)
        self.assertEqual(error, "result-not-published")

    def test_broken_is_failed_not_pending(self):
        self.assertTrue(nk.has_result_table(BROKEN_HTML))
        state, result, error = nk.classify_page(BROKEN_HTML)
        self.assertEqual(state, "failed")
        self.assertIsNone(result)
        self.assertIn("parse-empty", error)

    def test_waku_exacta_not_phantom_umaren(self):
        result = nk.parse_result_html(WAKU_EXACTA_HTML)
        umaren = [p for p in result["payouts"] if p["type"] == "馬連"]
        wakutan = [p for p in result["payouts"] if p["type"] == "枠連単"]
        self.assertEqual(umaren, [{"type": "馬連", "combination": "7-14",
                                   "amount": 910}])
        self.assertEqual(wakutan, [{"type": "枠連単",
                                    "combination": "4-7", "amount": 1500}])


class TestPackShape(unittest.TestCase):
    """発行パックの detail.result と同形であることの照合。
    実パックのキー集合（official-2026-11-29 の netkeiba 由来
    ブロックで確認した範囲）に収まることを確認する。"""

    RESULT_KEYS = {"status", "finishers", "source", "payouts",
                   "raceLapTimes"}
    FINISHER_KEYS = {"finish", "finishLabel", "horseNumber",
                     "frameNumber", "name", "timeSeconds", "marginText",
                     "cornerPositions", "winOdds", "popularity",
                     "bodyWeight", "bodyWeightChange",
                     "last3fSeconds", "last3FSeconds"}
    PAYOUT_KEYS = {"type", "combination", "amount"}

    def test_shape(self):
        result = nk.parse_result_html(DESKTOP_HTML)
        self.assertLessEqual(set(result.keys()), self.RESULT_KEYS)
        for f in result["finishers"]:
            self.assertLessEqual(set(f.keys()), self.FINISHER_KEYS)
        for p in result["payouts"]:
            self.assertEqual(set(p.keys()), self.PAYOUT_KEYS)


class TestRaceIdentity(unittest.TestCase):
    def test_jra(self):
        self.assertEqual(nk.circuit_of_race_id("202605050901"), "jra")
        pack_id, venue = nk.pack_race_id("2026-11-29", "202605050901",
                                         "jra")
        self.assertEqual(pack_id, "jra-2026-11-29-東京-01")
        self.assertEqual(venue, "東京")

    def test_nar(self):
        self.assertEqual(nk.circuit_of_race_id("202646112901"), "nar")
        pack_id, venue = nk.pack_race_id("2026-11-29", "202646112901",
                                         "nar")
        self.assertEqual(pack_id, "nar-2026-11-29-金沢-01")
        self.assertEqual(venue, "金沢")
        pack_id, venue = nk.pack_race_id("2026-11-29", "202655113012",
                                         "nar")
        self.assertEqual(pack_id, "nar-2026-11-29-佐賀-12")

    def test_result_urls(self):
        self.assertEqual(
            nk.result_urls("202605050901", "jra"),
            ["https://race.netkeiba.com/race/result.html"
             "?race_id=202605050901"])
        nar_urls = nk.result_urls("202646112901", "nar")
        self.assertTrue(nar_urls[0].startswith("https://nar.netkeiba.com/"))
        self.assertTrue(nar_urls[1].startswith("https://nar.sp.netkeiba.com/"))


# レース見出し + RaceData01（タイトル抽出用）
META_HTML = """
<html><head><title>テスト賞 結果・払戻 | 2026年11月29日 東京1R
レース情報(JRA) - netkeiba</title></head><body>
<div class="RaceList_NameBox"><h1 class="Race_Name">テスト賞</h1></div>
<div class="RaceData01">15:40発走 / ダ1600m (右) / 天候:曇 / 馬場:稍重</div>
</body></html>
"""

# 見出し要素が無く、タイトルは document title のみ（地方の実形式）
META_TITLE_ONLY_HTML = """
<html><head><title>C2 結果・払戻 | 2026年11月16日 水沢1R
地方競馬レース情報 - netkeiba</title></head><body>
<div class="RaceData01">ダ1300m / 天候:晴 / 馬場:良</div>
</body></html>
"""


class TestPersonsAndMeta(unittest.TestCase):
    """persons（騎手・調教師・斤量）と raceMeta（タイトル含む）の
    サイドチャネル。research/results への学習データ基盤として、
    結果表にしか出ない斤量とレースタイトルを落とさないこと。"""

    def test_persons_carry_jockey_and_weight(self):
        persons = nk.parse_persons(DESKTOP_HTML)
        self.assertEqual(persons["12"]["jockey"], "富田")
        self.assertEqual(persons["12"]["carriedWeight"], 56.0)
        self.assertEqual(persons["8"]["jockey"], "川田")
        self.assertEqual(persons["8"]["carriedWeight"], 56.0)
        self.assertEqual(persons["2"]["carriedWeight"], 56.0)

    def test_meta_title_from_name_box(self):
        meta = nk.parse_race_meta(META_HTML)
        self.assertEqual(meta["title"], "テスト賞")
        self.assertEqual(meta["surface"], "ダート")
        self.assertEqual(meta["distance"], 1600)
        self.assertEqual(meta["weather"], "曇")
        self.assertEqual(meta["condition"], "稍重")

    def test_meta_title_from_document_title(self):
        meta = nk.parse_race_meta(META_TITLE_ONLY_HTML)
        self.assertEqual(meta["title"], "C2")
        self.assertEqual(meta["distance"], 1300)

    def test_meta_generic_title_is_not_a_race_title(self):
        # 「レース結果」のような汎用タイトルをレース名として
        # 拾わない（DESKTOP_HTML の <title> はその形式）。
        meta = nk.parse_race_meta(DESKTOP_HTML)
        self.assertNotIn("title", meta)


if __name__ == "__main__":
    unittest.main()
