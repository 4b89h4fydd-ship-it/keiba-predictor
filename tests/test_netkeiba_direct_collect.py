#!/usr/bin/env python3
"""netkeiba_direct_collect の単体テスト。

パーサは合成 HTML フィクスチャで、出力形式は実保存データ
（2026-11-29 の netkeiba-forward）があればそのスキーマと照合
する（無ければスキップ）。

実行: ~/workspace/ranking-venv/bin/python3 -m unittest \
        test_netkeiba_direct_collect -v
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
_script = HERE.parent / "scripts" / "netkeiba_direct_collect.py"
if not _script.exists():
    _script = HERE / "netkeiba_direct_collect.py"
spec = importlib.util.spec_from_file_location(
    "netkeiba_direct_collect", _script)
nk = importlib.util.module_from_spec(spec)
sys.modules["netkeiba_direct_collect"] = nk
spec.loader.exec_module(nk)

REF_BOX = Path(
    "~/workspace/goals/arvexq-repair-and-accuracy-improvement/"
    "hidden_files/netkeiba-forward/2026-11-29").expanduser()

SHUTUBA_HTML = """
<html><head><title>出馬表 東京 1R ダート1600m</title></head><body>
<h1>東京1R サラ系3歳未勝利</h1>
<div class="Race_Title">東京 ダ1600m</div>
<table>
<tr><th>枠</th><th>馬番</th><th>馬名</th><th>性齢</th><th>斤量</th>
<th>騎手</th><th>調教師</th><th>予想オッズ</th></tr>
<tr><td>1</td><td>1</td><td><a href="/horse/1">テストウマ</a></td>
<td>牡3</td><td>57.0</td><td><a>山田太郎</a></td><td><a>佐藤厩舎</a></td>
<td>3.5</td></tr>
<tr><td>1</td><td>2</td><td><a href="/horse/2">サンプルホース</a></td>
<td>牝3</td><td>55.0</td><td><a>鈴木次郎</a></td><td><a>佐藤厩舎</a></td>
<td>7.2</td></tr>
<tr><td>2</td><td>3</td><td><a href="/horse/3">ミホノテスト</a></td>
<td>牡3</td><td>57.0</td><td><a>高橋三郎</a></td><td><a>田中厩舎</a></td>
<td>-</td></tr>
</table></body></html>
"""

SPEED_HTML = """
<table>
<tr><th>馬番</th><th>馬名</th><th>最高</th><th>5走平均</th><th>距離</th>
<th>コース</th><th>3走前</th><th>2走前</th><th>前走</th></tr>
<tr><td>1</td><td>テストウマ</td><td>70</td><td>65</td><td>60</td>
<td>62</td><td>57</td><td>34</td><td>28</td></tr>
<tr><td>2</td><td>サンプルホース</td><td>-</td><td>51</td><td>-</td>
<td>-</td><td>-</td><td>29</td><td>51</td></tr>
<tr><td>3</td><td>ミホノテスト</td><td>5</td><td>-6</td><td>-4</td>
<td>-4</td><td>-4</td><td>-12</td><td>-4</td></tr>
</table>
"""

SPEED5_HTML = """
<table>
<tr><th>馬番</th><th>馬名</th><th>5走前</th><th>4走前</th><th>3走前</th>
<th>2走前</th><th>前走</th></tr>
<tr><td>1</td><td>テストウマ</td><td>53</td><td>59</td><td>57</td>
<td>34</td><td>28</td></tr>
<tr><td>2</td><td>サンプルホース</td><td>-</td><td>-</td><td>-</td>
<td>29</td><td>51</td></tr>
</table>
"""

NEWSPAPER_HTML = """
<table>
<tr><th>馬番</th><th>馬名</th><th>本紙</th><th>CP予想</th><th>古澤</th>
<th>調教短評</th><th>レーティング</th></tr>
<tr><td>1</td><td>テストウマ</td><td>◎</td><td>○</td><td>△</td>
<td>まずまずC</td><td>85.5</td></tr>
<tr><td>2</td><td>サンプルホース</td><td>▲</td><td>◎</td><td></td>
<td>実戦向きB</td><td></td></tr>
<tr><td>3</td><td>ミホノテスト</td><td></td><td>△</td><td>☆</td>
<td></td><td>70.0</td></tr>
</table>
"""

PRO_HTML = """
<html><body><div class="Opinion">
<p>1番 テストウマ：63.37</p>
<p>2番 サンプルホース：41.42</p>
<p>3番 ミホノテスト：55.01</p>
</div></body></html>
"""

COURSE_HTML = """
<html><body><p>集計期間：過去3年間</p>
<table>
<tr><th>枠</th><th>1着</th><th>2着</th><th>3着</th><th>着外</th>
<th>出走</th><th>勝率</th><th>連対率</th><th>複勝率</th><th>単勝回収率</th>
<th>複勝回収率</th></tr>
<tr><td>1枠</td><td>30</td><td>32</td><td>35</td><td>441</td>
<td>538</td><td>5%</td><td>11%</td><td>18%</td><td>73%</td>
<td>70%</td></tr>
<tr><td>2枠</td><td>28</td><td>38</td><td>31</td><td>475</td>
<td>572</td><td>4%</td><td>11%</td><td>16%</td><td>57%</td>
<td>56%</td></tr>
</table></body></html>
"""

BAROMETER_HTML = """
<table>
<tr><th>馬番</th><th>馬名</th><th>今回偏差値</th></tr>
<tr><td>1</td><td>テストウマ</td><td>59 (5位)</td></tr>
<tr><td>2</td><td>サンプルホース</td><td>50</td></tr>
<tr><td>3</td><td>ミホノテスト</td><td>61 (2位)</td></tr>
</table>
"""

COMMENTS_HTML = """
<table class="Stable_Comment">
<tr><td>1</td><td>テストウマ（佐藤厩舎）</td></tr>
<tr><td colspan="2">状態は上向き。初戦からやれる。</td></tr>
<tr><td>2</td><td>サンプルホース（田中厩舎）</td></tr>
<tr><td colspan="2">使って良化するタイプ。</td></tr>
</table>
"""

NAR_ODDS_HTML = """
<table>
<tr><th>馬番</th><th>馬名</th><th>単勝</th><th>複勝</th></tr>
<tr><td>1</td><td>テストウマ</td><td>2.5</td><td>1.2 - 1.8</td></tr>
<tr><td>2</td><td>サンプルホース</td><td>5.1</td><td>1.6 - 2.9</td></tr>
<tr><td>3</td><td>ミホノテスト</td><td>0.0</td><td></td></tr>
</table>
"""

PACE_HTML = """
<html><body>
<div>ペース予測：ハイ</div>
<div>スタート</div>
<div class="Pos"><span>3</span><span>1</span><span>2</span></div>
<div>3コーナー</div>
<div class="Pos"><span>1</span><span>3</span><span>2</span></div>
<div>4コーナー</div>
<div class="Pos"><span>1</span><span>2</span><span>3</span></div>
<table>
<tr><th>馬番</th><th>馬名</th><th>脚質</th></tr>
<tr><td>1</td><td>テストウマ</td><td>先行</td></tr>
<tr><td>2</td><td>サンプルホース</td><td>差し</td></tr>
<tr><td>3</td><td>ミホノテスト</td><td>追込</td></tr>
</table>
</body></html>
"""

ROSTER = {
    "1": {"name": "テストウマ", "jockey": "山田太郎",
          "trainer": "佐藤厩舎"},
    "2": {"name": "サンプルホース", "jockey": "鈴木次郎",
          "trainer": "佐藤厩舎"},
    "3": {"name": "ミホノテスト", "jockey": "高橋三郎",
          "trainer": "田中厩舎"},
}


class ParserTests(unittest.TestCase):
    def test_shutuba(self):
        result = nk.parse_shutuba(SHUTUBA_HTML)
        self.assertIsNotNone(result)
        horses = result["horses"]
        self.assertEqual(horses["1"]["name"], "テストウマ")
        self.assertEqual(horses["2"]["jockey"], "鈴木次郎")
        self.assertEqual(horses["3"]["trainer"], "田中厩舎")
        self.assertEqual(result["meta"]["track"], "東京")
        self.assertEqual(result["meta"]["surface"], "ダート")
        self.assertEqual(result["meta"]["distance"], 1600)

    def test_shutuba_keeps_obstacle_races_in_scope(self):
        html = (SHUTUBA_HTML.replace("東京", "中山")
                .replace("ダート1600m", "障害2880m"))
        result = nk.parse_shutuba(html)
        self.assertEqual(result["meta"]["surface"], "障害")
        self.assertEqual(result["meta"]["distance"], 2880)

    def test_shutuba_reads_surface_and_distance_from_race_data(self):
        html = (SHUTUBA_HTML
                .replace("出馬表 東京 1R ダート1600m",
                         "出馬表 東京 1R")
                .replace('<div class="Race_Title">東京 ダ1600m</div>', "")
                .replace("</body>",
                         '<div class="RaceData01">12:40発走 / '
                         'ダ1400m (右) / 馬場:良</div></body>'))
        result = nk.parse_shutuba(html)
        self.assertEqual(result["meta"]["surface"], "ダート")
        self.assertEqual(result["meta"]["distance"], 1400)

    def test_banei_race_is_excluded_before_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            collector = nk.DayCollector(
                None, "2026-11-30", Path(tmp), 0.0, nk.ALL_MATERIALS)
            collector.get = lambda _url, **_kw: SHUTUBA_HTML.replace(
                "東京", "帯広")
            collector.collect_race("202646113001", "nar")
            self.assertEqual(collector.targets, [])
            self.assertEqual(collector.store["nar"]["entries"], {})
            self.assertFalse((Path(tmp) / "2026-11-30").exists())

    def test_banei_history_is_excluded_from_horse_materials(self):
        summary_cells = [
            "2026/10/20", "帯広ば", "1", "", "ばんえい記念",
            "", "", "", "", "", "", "1", "1000000"]
        summary_html = (
            '<table class="db_h_race_results"><tr><th>header</th></tr>'
            "<tr>" + "".join(
                f"<td>{value}</td>" for value in summary_cells)
            + "</tr></table>")
        self.assertEqual(
            nk.parse_db_results_summary(summary_html)["races"], [])

        runs_html = """
          <table class="db_h_race_results">
          <tr><th>日付</th><th>開催</th><th>R</th><th>レース名</th>
          <th>着順</th><th>距離</th><th>馬場</th><th>タイム</th></tr>
          <tr><td>2026/10/20</td><td>帯広ばんえい</td><td>1</td>
          <td>ばんえい記念</td><td>1</td><td>直200m</td>
          <td>不明</td><td>2:00.0</td></tr>
          </table>
        """
        self.assertEqual(nk.parse_db_result_runs(runs_html), [])

    def test_shutuba_odds_forecast(self):
        cells = nk.parse_shutuba_odds(SHUTUBA_HTML)
        self.assertEqual(cells["1"], {"forecastWin": 3.5})
        self.assertEqual(cells["2"], {"forecastWin": 7.2})
        self.assertNotIn("3", cells)  # "-" は値なし

    def test_speed_main(self):
        result = nk._speed_table_parse(SPEED_HTML, want_recent5=False)
        self.assertEqual(result["1"]["nk_best"], 70)
        self.assertEqual(result["1"]["nk_avg5"], 65)
        self.assertEqual(result["1"]["nk_recent"], [57, 34, 28])
        self.assertIsNone(result["2"]["nk_best"])
        self.assertEqual(result["2"]["nk_recent"], [None, 29, 51])
        self.assertEqual(result["3"]["nk_avg5"], -6)

    def test_speed_main_picks_full_table_not_small_or_past(self):
        # 2026-12-19 実測: 主表の前に小さい表（先頭3頭）があり
        # 最初の表を掴むと3頭しか読めなかった。近5走 Past 表
        # （2段見出し）が同居すると行数では主表を上回るため、
        # 距離／コース列のある主表を選ばなければならない。
        def rows(n, best0):
            return "".join(
                f"<tr><td>{i}</td><td>ウマ{i}</td>"
                f"<td>{best0 + i}</td><td>{60 + i}</td><td>55</td>"
                f"<td>56</td><td>57</td><td>58</td><td>59</td></tr>"
                for i in range(1, n + 1))
        hdr = ("<tr><th>馬番</th><th>馬名</th><th>最高</th>"
               "<th>5走平均</th><th>距離</th><th>コース</th>"
               "<th>3走前</th><th>2走前</th><th>前走</th></tr>")
        small = f"<table>{hdr}{rows(3, 70)}</table>"
        main = f"<table>{hdr}{rows(12, 90)}</table>"
        past_hdr = ("<tr><th>馬番</th><th>馬名</th>"
                    "<th>過去1年最高</th><th>5走平均</th>"
                    "<th colspan=5>近走成績</th></tr>"
                    "<tr><th></th><th></th><th></th><th></th>"
                    "<th>5走前</th><th>4走前</th><th>3走前</th>"
                    "<th>2走前</th><th>前走</th></tr>")
        past_rows = "".join(
            f"<tr><td>{i}</td><td>ウマ{i}</td>"
            f"<td>東京芝1600 S {80 + i} (-20)</td><td>{60 + i}</td>"
            f"<td>-</td><td>-</td><td>57</td><td>58</td>"
            f"<td>59</td></tr>" for i in range(1, 13))
        past = f"<table>{past_hdr}{past_rows}</table>"
        for html in (small + main, small + main + past,
                     small + past + main):
            result = nk._speed_table_parse(html, want_recent5=False)
            self.assertEqual(len(result), 12)
            self.assertEqual(result["1"]["nk_best"], 91)
            self.assertEqual(result["1"]["nk_dist"], 55)
            self.assertEqual(result["1"]["nk_course"], 56)
            self.assertEqual(result["1"]["nk_recent"], [57, 58, 59])

    def test_speed_teaser_page_is_premium_failure(self):
        # 2026-12-19〜21 実測: プレミアムが失効したセッションでは
        # タイム指数ページが先頭3頭だけの無料プレビューになり、
        # パース成功（3頭）と誤認して材料に書き出してしまった。
        # プレビューは成功ではなくプレミアム拒否として記録する。
        teaser = (
            "<table><tr><th>馬番</th><th>馬名</th><th>最高</th>"
            "<th>5走平均</th><th>距離</th><th>コース</th>"
            "<th>3走前</th><th>2走前</th><th>前走</th></tr>"
            "<tr><td>1</td><td>ウマ1</td><td>70</td><td>65</td>"
            "<td>60</td><td>62</td><td>57</td><td>34</td>"
            "<td>28</td></tr>"
            "<tr><td>2</td><td>ウマ2</td><td>60</td><td>55</td>"
            "<td>50</td><td>52</td><td>47</td><td>44</td>"
            "<td>48</td></tr>"
            "<tr><td>3</td><td>ウマ3</td><td>50</td><td>45</td>"
            "<td>40</td><td>42</td><td>37</td><td>34</td>"
            "<td>38</td></tr></table>"
            "<p>続きはプレミアムサービス<br>"
            "登録でご覧になれます。</p>")
        self.assertTrue(nk._speed_page_is_teaser(teaser))
        self.assertFalse(nk._speed_page_is_teaser(SPEED_HTML))
        with tempfile.TemporaryDirectory() as tmp:
            collector = nk.DayCollector(
                None, "2026-12-21", Path(tmp), 0.0, nk.ALL_MATERIALS)
            collector.get = lambda _url, **_kw: teaser
            collector._collect_speed(
                "202642122101", "nar", "nar-2026-12-21-浦和-01")
            self.assertNotIn(
                "202642122101", collector.store["nar"]["speed"])
            self.assertFalse(collector.premium_data_races["nar"])
            reasons = [f["reason"] for f in collector.failures
                       if f["material"] == "speed"]
            self.assertTrue(
                any("PREMIUM_ACCESS_DENIED" in r for r in reasons),
                reasons)

    def test_speed_recent5(self):
        result = nk._speed_table_parse(SPEED5_HTML, want_recent5=True)
        self.assertEqual(result["1"], [53, 59, 57, 34, 28])
        self.assertEqual(result["2"], [None, None, None, 29, 51])

    def test_newspaper_all_columns(self):
        result = nk.parse_newspaper(NEWSPAPER_HTML)
        self.assertEqual(set(result["columns"]),
                         {"本紙", "CP予想", "古澤"})
        h1 = result["horses"]["1"]
        self.assertEqual(h1["marks"],
                         {"本紙": "◎", "CP予想": "○", "古澤": "△"})
        self.assertEqual(h1["chokyo"], "まずまずC")
        self.assertEqual(h1["rating"], 85.5)
        self.assertEqual(result["horses"]["2"]["marks"],
                         {"本紙": "▲", "CP予想": "◎"})
        self.assertIsNone(result["horses"]["2"]["rating"])

    def test_course_table(self):
        rows = nk.parse_course_table(COURSE_HTML)
        self.assertEqual(rows[0], ["1枠", 30, 32, 35, 441, 538,
                                   "5%", "11%", "18%", "73%", "70%"])
        self.assertEqual(rows[1][0], "2枠")
        self.assertEqual(
            nk.parse_aggregation_period(COURSE_HTML), "過去3年間")

    def test_course_tab_discovery(self):
        html = ('<a href="/race/data_list.html?race_id=1&'
                'mode=courseanalysis&cid=0">枠順別</a>'
                '<a href="/race/data_list.html?race_id=1&'
                'mode=courseanalysis&cid=1">脚質別</a>'
                '<a href="/race/data_list.html?race_id=1&'
                'mode=courseanalysis&cid=3">騎手別</a>')
        tabs = nk.discover_course_tabs(html)
        self.assertIn("有利な枠順", tabs)
        self.assertIn("有利な脚質", tabs)
        self.assertIn("得意な騎手", tabs)

    def test_course_tab_discovery_skips_foreign_links(self):
        # 2026-12-10: links elsewhere on the page whose text says
        # 騎手 (a premium sign-up link carrying the course-analysis
        # URL, the 出走馬 section) must not be taken for the tab;
        # a tab that is not linked falls back to its known URL.
        html = ('<a href="https://regist.netkeiba.com/?pid=premium&'
                'return=data_list.html?race_id=7&mode=courseanalysis'
                '&cid=2">騎手</a>'
                '<a href="/race/data_list.html?race_id=7&mode=concerned'
                '&cid=0">騎手</a>'
                '<a href="/race/data_list.html?race_id=7&'
                'mode=courseanalysis&cid=3#race_data__menu">調教師</a>')
        tabs = nk.discover_course_tabs(html, "7")
        self.assertEqual(tabs["得意な調教師"],
                         "/race/data_list.html?race_id=7&"
                         "mode=courseanalysis&cid=3")
        self.assertEqual(tabs["得意な騎手"],
                         "data_list.html?race_id=7&"
                         "mode=courseanalysis&cid=2")
        self.assertEqual(tabs["得意な種牡馬"],
                         "data_list.html?race_id=7&mode=coursedata&cid=1")

    def test_barometer(self):
        values = nk.parse_barometer(BAROMETER_HTML)
        self.assertEqual(values, {"1": 59.0, "2": 50.0, "3": 61.0})

    def test_comments(self):
        comments = nk.parse_stable_comments(COMMENTS_HTML)
        self.assertEqual(comments["1"], "状態は上向き。初戦からやれる。")
        self.assertEqual(comments["2"], "使って良化するタイプ。")
        self.assertIsNone(
            nk.parse_stable_comments("<html><body>x</body></html>"))

    def test_nar_odds(self):
        cells = nk.parse_nar_odds(NAR_ODDS_HTML)
        self.assertEqual(cells["1"]["finalWin"], 2.5)
        self.assertEqual(cells["1"]["placeLow"], 1.2)
        self.assertEqual(cells["1"]["placeHigh"], 1.8)
        self.assertNotIn("3", cells)  # 0.0 は未発売

    def test_jra_odds_payload(self):
        raw = ('callback({"data":{"odds":{"1":{"1":["3.5","x","1"],'
               '"2":["7.2","x","2"]},"2":{"1":["1.3","2.1","1"]}}}});')
        values = nk._parse_jra_odds_payload(raw)
        self.assertEqual(values[1]["winOdds"], 3.5)
        self.assertEqual(values[1]["placeLow"], 1.3)
        self.assertEqual(values[1]["placeHigh"], 2.1)
        self.assertEqual(values[2]["winOdds"], 7.2)

    def test_pace(self):
        self.assertEqual(nk.parse_pace_label(PACE_HTML), "H")
        result = nk.parse_pace(PACE_HTML, ROSTER)
        self.assertIsNotNone(result)
        groups = result["positions_groups"]
        self.assertEqual(groups["start"], [[3, 1, 2]])
        self.assertEqual(groups["c3"], [[1, 3, 2]])
        self.assertEqual(groups["c4"], [[1, 2, 3]])
        self.assertEqual(
            result["horses_extra"]["1"]["style_class"], "先行")
        self.assertIsNone(result["horses_extra"]["1"]["stretch"])


# --- 2026-11-30 初回実走の外れに対する修正の回帰テスト -------
# フィクスチャは実ページ（出馬表スナップショット・SP新聞
# スナップショット）で確認した構造を再現したもの。

NAR_SHUTUBA_ODDS_HTML = """
<table>
<tr><th>枠</th><th>馬 番</th><th>印</th><th>馬名</th><th>性齢</th>
<th>斤量</th><th>騎手</th><th>厩舎</th><th>馬体重 (増減)</th>
<th class="Popular">予想 オッズ</th><th>人気</th></tr>
<tr><td>1</td><td>1</td><td>--</td><td>テストウマ</td><td>牡4</td>
<td>57.0</td><td>山田</td><td>佐藤</td>
<td class="Weight"><td class="Popular Txt_R">42.2<br></td>
<td class="Popular Txt_C"><span>8</span></td></td>
<td>編集</td></tr>
<tr><td>8</td><td>9</td><td>--</td><td>サンプルホース</td>
<td>牝5</td><td>52.0</td><td>鈴木</td><td>佐藤</td>
<td class="Weight"><td class="Popular Txt_R">48.3<br></td>
<td class="Popular Txt_C"><span>9</span></td></td>
<td>編集</td></tr>
</table>
"""

JRA_SHUTUBA_ODDS_HTML = """
<table>
<tr><th>枠</th><th>馬 番</th><th>印</th><th>馬名</th><th>性齢</th>
<th>斤量</th><th>騎手</th><th>厩舎</th><th>馬体重 (増減)</th>
<th class="Popular">更新</th><th>人気</th></tr>
<tr><td>1</td><td>1</td><td>--</td><td>テストウマ</td><td>牡3</td>
<td>55.0</td><td>山田</td><td>佐藤</td><td></td>
<td class="Txt_R Popular">---.-</td><td>**</td></tr>
<tr><td>1</td><td>2</td><td>--</td><td>サンプルホース</td>
<td>牝3</td><td>55.0</td><td>鈴木</td><td>佐藤</td><td></td>
<td class="Txt_R Popular">3.4</td><td>1</td></tr>
</table>
"""

PACE_DEPLOY_HTML = """
<html><body>
<section class="Sec_Deploy_Race">
<div class="Title_Sec"><dl class="RacePace"><dt>ペース</dt>
<dd class="Pace_S">S</dd></dl></div>
<div class="DeployRace_SlideBox">
<div class="DeployRace_SlideBoxItem"><ul>
<li><dl><dt>先頭</dt><dd><ul><li>3ミホノ</li></ul></dd></dl></li>
<li><dl><dt>先団</dt><dd><ul><li>1テストウマ</li></ul></dd></dl></li>
<li><dl><dt>中団</dt><dd><ul><li>2サンプル</li></ul></dd></dl></li>
<li><dl><dt>後方</dt><dd><ul></ul></dd></dl></li>
</ul></div>
<div class="DeployRace_SlideBoxItem"><ul>
<li><dl><dt>先頭</dt><dd><ul><li>3ミホノ</li><li>1テストウマ</li>
</ul></dd></dl></li>
<li><dl><dt>先団</dt><dd><ul><li>2サンプル</li></ul></dd></dl></li>
<li><dl><dt>中団</dt><dd><ul></ul></dd></dl></li>
<li><dl><dt>後方</dt><dd><ul></ul></dd></dl></li>
</ul></div>
<div class="DeployRace_SlideBoxItem"><ul>
<li><dl><dt>先頭</dt><dd><ul><li>1テストウマ</li></ul></dd></dl></li>
<li><dl><dt>先団</dt><dd><ul><li>3ミホノ</li></ul></dd></dl></li>
<li><dl><dt>中団</dt><dd><ul><li>2サンプル</li></ul></dd></dl></li>
<li><dl><dt>後方</dt><dd><ul></ul></dd></dl></li>
</ul></div>
</div></section>
</body></html>
"""

PRO_WINDOW_HTML = """
<html><body><div class="OpinionList">
<p>[1] テストウマ 指数 63.37</p>
<p>[2] サンプルホース 指数 41.42</p>
<p>[3] ミホノテスト 指数 55.01</p>
</div></body></html>
"""

PRO_TABLE_HTML = """
<html><body>
<table>
<tr><th>馬番</th><th>馬名</th><th>馬場適正指数</th></tr>
<tr><td>1</td><td>テストウマ</td><td>63.37</td></tr>
<tr><td>2</td><td>サンプルホース</td><td>41.42</td></tr>
<tr><td>3</td><td>ミホノテスト</td><td>55.01</td></tr>
</table></body></html>
"""

SPEED_BOTH_HTML = SPEED_HTML + SPEED5_HTML


class RealRunFixTests(unittest.TestCase):
    def test_header_index_ignores_spaces(self):
        self.assertEqual(
            nk.header_index(["枠", "馬 番", "馬名"], "馬番"), 1)

    def test_nar_shutuba_odds_nested_cells(self):
        # 地方の入れ子 td 構造＋「馬 番」見出しでも全頭・正しい
        # 馬番で forecastWin が取れる（枠番の誤認をしない）
        cells = nk.parse_shutuba_odds(NAR_SHUTUBA_ODDS_HTML)
        self.assertEqual(cells["1"], {"forecastWin": 42.2})
        self.assertEqual(cells["9"], {"forecastWin": 48.3})
        self.assertNotIn("8", cells)

    def test_jra_shutuba_odds_header_without_odds_word(self):
        # 中央の見出しは「更新」だけ。発売前の ---.- は値なし、
        # 数値がある行は finalWin として拾う
        cells = nk.parse_shutuba_odds(JRA_SHUTUBA_ODDS_HTML)
        self.assertNotIn("1", cells)
        self.assertEqual(cells["2"], {"finalWin": 3.4})

    def test_pace_deploy_structure(self):
        self.assertEqual(nk.parse_pace_label(PACE_DEPLOY_HTML), "S")
        result = nk.parse_pace(PACE_DEPLOY_HTML, ROSTER)
        self.assertIsNotNone(result)
        groups = result["positions_groups"]
        self.assertEqual(groups["start"], [[3], [1], [2]])
        self.assertEqual(groups["c3"], [[3, 1], [2]])
        self.assertEqual(groups["c4"], [[1], [3], [2]])
        self.assertEqual(result["pace_ai"], "S")

    def test_speed_recent5_not_from_main_table(self):
        # 標準ビューの表（3走前〜前走）を近5走と誤読しない
        self.assertIsNone(
            nk._speed_table_parse(SPEED_HTML, want_recent5=True))
        # 両表が同居するページでは近5走の表を読む
        result = nk._speed_table_parse(SPEED_BOTH_HTML,
                                       want_recent5=True)
        self.assertEqual(result["1"], [53, 59, 57, 34, 28])


def make_collector(tmp: Path) -> nk.DayCollector:
    collector = nk.DayCollector(None, "2026-11-29", tmp, 0.0,
                                nk.ALL_MATERIALS)
    rid = "202605050801"
    collector.venue_of_race[rid] = ("jra", "東京")
    store = collector.store["jra"]
    store["entries"][rid] = {"horses": ROSTER}
    store["speed"][rid] = {"horses": {
        n: {"name": e["name"], "nk_best": 70, "nk_avg5": 65,
            "nk_dist": 60, "nk_course": 62,
            "nk_recent": [57, 34, 28],
            "nk_recent5": [53, 59, 57, 34, 28]}
        for n, e in ROSTER.items()}}
    store["newspaper"][rid] = {
        "columns": ["本紙", "CP予想"],
        "horses": {n: {"name": e["name"],
                       "marks": {"本紙": "◎", "CP予想": "○"},
                       "chokyo": "まずまずC", "rating": None}
                   for n, e in ROSTER.items()}}
    store["pace"][rid] = {
        "pace_ai": "H",
        "positions_groups": {"start": [[1, 2, 3]],
                             "c3": [[1, 2, 3]], "c4": [[1, 2, 3]]},
        "horses_extra": {n: {"name": e["name"], "stretch": None,
                             "style_class": "先行"}
                         for n, e in ROSTER.items()}}
    store["odds"][rid] = {"horses": {
        n: {"forecastWin": 3.5} for n in ROSTER}}
    store["course"][rid] = {
        "arvexq_race_id": "jra-2026-11-29-東京-01",
        "コース": "東京ダート1600m", "集計期間": "過去3年間",
        "有利な枠順": {"行": [["1枠", 30, 32, 35, 441, 538,
                              "5%", "11%", "18%", "73%", "70%"]]}}
    store["judgements"][rid] = {"horses": {
        n: {"nkFormDev": 55.0} for n in ROSTER}}
    store["comments"][rid] = {
        "horses": {n: {"comment": "状態は上向き。",
                       "name": e["name"]}
                   for n, e in ROSTER.items()},
        "published": True}
    collector.targets.append({
        "netkeiba_race_id": rid,
        "arvexq_race_id": "jra-2026-11-29-東京-01",
        "track": "東京", "race_no": 1, "surface": "ダート",
        "distance": 1600, "note": "test"})
    return collector


class FinalsFormatTests(unittest.TestCase):
    def test_finals_schema_matches_reference(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            collector = make_collector(tmp)
            collector.write_parts("jra", "東京")
            collector.write_finals("jra")
            box = tmp / "2026-11-29" / "jra"
            speed = json.loads((box / "speed-index.json").read_text())
            self.assertEqual(set(speed.keys()),
                             {"date", "material", "coverage",
                              "races"})
            horse = speed["races"]["202605050801"]["horses"]["1"]
            self.assertEqual(
                set(horse.keys()),
                {"name", "nk_best", "nk_avg5", "nk_dist",
                 "nk_course", "nk_recent", "nk_recent5"})
            news = json.loads((box / "newspaper.json").read_text())
            self.assertEqual(
                set(news["races"]["202605050801"]["horses"]["1"]
                    .keys()),
                {"name", "marks", "chokyo", "rating"})
            self.assertFalse((box / "pro-index.json").exists())
            odds = json.loads((box / "odds.json").read_text())
            self.assertEqual(odds["note"], "予想オッズ（発売前）")
            pace = json.loads(
                (box / "pace-forecast.json").read_text())
            self.assertEqual(
                set(pace["races"]["202605050801"].keys()),
                {"pace_ai", "positions_groups", "horses_extra"})
            course = json.loads(
                (box / "course-analysis.json").read_text())
            self.assertIn("有利な枠順",
                          course["202605050801"])
            # part ファイルも会場別に書かれている
            self.assertTrue((box / "speed-part-tokyo.json").exists())

    def test_speed_coverage_counts_best_src(self):
        # 2026-12-13: the speed-index coverage names how many
        # horses carry an nk_best and how many of those carry
        # its source, so a whole day collected without the
        # source capture is visible in the file itself.
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            collector = make_collector(tmp)
            horses = collector.store["jra"]["speed"][
                "202605050801"]["horses"]
            horses["1"]["nk_best_src"] = {
                "track": "東京", "surface": "芝",
                "distance": 1400, "value": 70}
            collector.write_finals("jra")
            box = tmp / "2026-11-29" / "jra"
            speed = json.loads((box / "speed-index.json").read_text())
            self.assertEqual(speed["coverage"]["horses_with_best"],
                             len(ROSTER))
            self.assertEqual(
                speed["coverage"]["horses_with_best_src"], 1)

    def test_speed_coverage_zero_best_src_is_visible(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            collector = make_collector(tmp)
            collector.write_finals("jra")
            box = tmp / "2026-11-29" / "jra"
            speed = json.loads((box / "speed-index.json").read_text())
            self.assertEqual(speed["coverage"]["horses_with_best"],
                             len(ROSTER))
            self.assertEqual(
                speed["coverage"]["horses_with_best_src"], 0)

    @unittest.skipUnless(REF_BOX.is_dir(), "reference box not found")
    def test_reference_schema_parity(self):
        """実保存データ（2026-11-29）のトップレベル構造と一致する
        ことを、主要材料について確認する。"""
        ref_jra = REF_BOX / "jra"
        ref_speed = json.loads(
            (ref_jra / "speed-index.json").read_text())
        self.assertEqual(set(ref_speed.keys()),
                         {"date", "material", "coverage", "races"})
        ref_race = next(iter(ref_speed["races"].values()))
        ref_horse = next(iter(ref_race["horses"].values()))
        self.assertEqual(
            set(ref_horse.keys()),
            {"name", "nk_best", "nk_avg5", "nk_dist", "nk_course",
             "nk_recent", "nk_recent5"})


class GateTests(unittest.TestCase):
    def _targets(self):
        return [{
            "netkeiba_race_id": "202605050801",
            "arvexq_race_id": "jra-2026-11-29-東京-01",
            "track": "東京", "race_no": 1, "surface": "ダート",
            "distance": 1600}]

    def test_gate_passes_when_full(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            collector = make_collector(tmp)
            collector.write_finals("jra")
            failures = nk.run_gate(
                "2026-11-29", tmp / "2026-11-29", self._targets(),
                0.90, {"speed", "newspaper", "pace",
                       "comments", "odds", "course"})
            self.assertEqual(failures, [])

    def test_judgements_retired_from_default_materials(self):
        # 2026-12-13 本人決定: 調子偏差値は収集を停止する。
        # 既定の材料集合に含めない（明示指定での再開は可能）。
        self.assertNotIn("judgements", nk.ALL_MATERIALS)

    def test_gate_flags_missing_roster(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            (tmp / "2026-11-29" / "jra").mkdir(parents=True)
            failures = nk.run_gate(
                "2026-11-29", tmp / "2026-11-29", self._targets(),
                0.90, {"speed"})
            self.assertTrue(any(
                f["material"] == "race-entries" for f in failures))


# ------------------------------------------------------------------
# 実走#2診断に基づく修正分（2026-11-30）
# ------------------------------------------------------------------

SPEED_PAST_HTML = """
<table class="SpeedIndex_Table Past">
<tr class="Header">
<th>馬 番</th><th>チェック</th><th>馬名</th>
<th>過去1年<br>最高</th>
<th colspan="5">近走成績<br>[1行目]場名・芝ダート・距離<br>
[2行目]ペース・タイム指数・馬場指数</th>
<th>5走<br>平均</th><th>単勝<br>オッズ</th><th>人 気</th>
</tr>
<tr class="Header"><th>5走前</th><th>4走前</th><th>3走前</th>
<th>2走前</th><th>前走</th></tr>
<tr><td>1</td><td></td><td>テストウマ</td>
<td>東京芝1400 S 86 (-29)</td>
<td>東京芝1600 S 88 (-20)</td><td>中山芝1600 M 84 (-18)</td>
<td>中京芝1600 S 77 (-18)</td><td>東京芝1400 S 70 (-27)</td>
<td>東京芝1400 S 86 (-29)</td>
<td>81</td><td>10.8</td><td>5</td></tr>
<tr><td>2</td><td></td><td>サンプルホース</td>
<td>中京芝1400 M 97 (-20)</td>
<td></td><td>-</td>
<td>新潟芝1200 M 85 (-18)</td><td>中京芝1400 M 97 (-20)</td>
<td>東京芝1600 M 83 (-23)</td>
<td>85</td><td>7.0</td><td>3</td></tr>
</table>
"""

OIKIRI_HTML = """
<table class="race_table_01 nk_tb_common OikiriTable Stable_Time">
<tr><th>枠</th><th>馬 番</th><th>馬名</th><th>日付</th>
<th>コース</th><th>馬場</th><th>乗り役</th>
<th class="TrainTime">調教タイム ラップ表示</th><th>位置</th>
<th>脚色</th><th>評価</th></tr>
<tr><td class="Waku1">1</td><td class="Umaban">1</td>
<td class="Horse_Info fc">テストウマ 前走</td>
<td class="Training_Day">2026/11/26(木)</td><td>美Ｗ</td>
<td>良</td><td>助手</td>
<td class="TrainingTimeData txt_l">85.4 (15.8) 69.6</td>
<td>2</td><td class="TrainingLoad">馬也</td>
<td class="Training_Critic">動き平凡</td>
<td class="Rank_D">D</td></tr>
<tr><td class="Waku1">1</td><td class="Umaban">2</td>
<td class="Horse_Info fc">サンプルホース 前走</td>
<td class="Training_Day">2026/11/26(木)</td><td>栗坂</td>
<td>良</td><td>騎手</td>
<td class="TrainingTimeData txt_l">52.1 (12.4)</td>
<td>5</td><td class="TrainingLoad">強め</td>
<td class="Training_Critic">好調子</td>
<td class="Rank_B">B</td></tr>
</table>
"""

PRO_LIST_PAYLOAD = {
    "status": "OK",
    "data": {"ary_item": [
        {"common_yid": "N1", "goods_kbn": "no1_free",
         "yosoka_name": "本<br>紙<br>",
         "mark": {"1": "3", "2": "2", "3": "1"}},
        {"common_yid": "N12", "goods_kbn": "no1_premium",
         "yosoka_name": "C<br>P<br>予<br>想<br>",
         "mark": {"0": "1", "1": "5", "2": "4"}},
        {"common_yid": "U1", "goods_kbn": "umai_sell",
         "yosoka_name": "売り物", "mark": {"1": "1"}},
    ], "base_info": {}},
}

YOSO_DATA_PAYLOAD = {
    "status": "OK",
    "data": {"yoso_comment": "",
             "yoso_shirushi":
                 '[{"Bamei9": "テストウマ", "MarkID": "1",'
                 ' "Umaban": 1, "Wakuban": 1},'
                 ' {"Bamei9": "サンプルホース", "MarkID": "4",'
                 ' "Umaban": 2, "Wakuban": 1}]'},
}


class Run2FixTests(unittest.TestCase):
    def test_speed_run_value(self):
        self.assertEqual(
            nk._speed_run_value("東京芝1600 S 88 (-20)"), 88)
        self.assertEqual(
            nk._speed_run_value("中京ダ1800 M 92 (3)"), 92)
        self.assertEqual(nk._speed_run_value("85"), 85)
        self.assertIsNone(nk._speed_run_value("-"))
        self.assertIsNone(nk._speed_run_value(""))

    def test_speed_recent5_past_table(self):
        result = nk.parse_speed_recent5(SPEED_PAST_HTML)
        self.assertEqual(result["1"], [88, 84, 77, 70, 86])
        self.assertEqual(result["2"], [None, None, 85, 97, 83])
        # want_recent5 経由でも同じ結果
        via = nk._speed_table_parse(SPEED_PAST_HTML,
                                    want_recent5=True)
        self.assertEqual(via, result)

    def test_parse_jsonp(self):
        payload = nk.parse_jsonp(
            'cb({"status": "OK", "data": {"x": 1}})')
        self.assertEqual(payload["data"]["x"], 1)
        self.assertIsNone(nk.parse_jsonp(
            'cb({"status": "NG", "reason": "x"})'))
        self.assertIsNone(nk.parse_jsonp("not json"))

    def test_pro_yoso_list_umaban_keys(self):
        # 本紙は馬番キー解釈、CP予想は0始まり位置解釈で読める
        columns, marks = nk.parse_pro_yoso_list(
            PRO_LIST_PAYLOAD, ROSTER)
        self.assertEqual(columns, ["本紙", "CP予想"])
        self.assertEqual(marks["本紙"],
                         {"1": "▲", "2": "○", "3": "◎"})
        self.assertEqual(marks["CP予想"],
                         {"1": "◎", "2": "☆", "3": "△"})

    def test_yoso_data_honshi(self):
        honshi = nk.parse_yoso_data(YOSO_DATA_PAYLOAD)
        self.assertEqual(honshi, {"1": "◎", "2": "△"})

    def test_choose_newspaper_marks_honshi_override(self):
        columns, marks = nk.choose_newspaper_marks(
            ["本紙"], {"本紙": {"1": "▲"}}, {"1": "◎", "2": "△"})
        self.assertEqual(marks["本紙"], {"1": "◎", "2": "△"})
        self.assertEqual(columns, ["本紙"])

    def test_oikiri(self):
        result = nk.parse_oikiri(OIKIRI_HTML)
        self.assertEqual(result, {"1": "動き平凡D", "2": "好調子B"})

    def test_disk_cache_freshness(self):
        with tempfile.TemporaryDirectory() as td:
            cache = nk.HorseDiskCache(Path(td))
            cache.put("ped", "H1", "2026-11-01", {"sire": "X"})
            cache.put("result-runs", "H1", "2026-11-01",
                      [{"date": "2026-10-01"}])
            cache.put("result-runs", "H2", "2026-11-30", [])
            c1 = nk.DayCollector.__new__(nk.DayCollector)
            c1.date = "2026-11-30"
            # 構造情報は古くても可、結果由来は対象日以降のみ
            self.assertTrue(c1._disk_fresh(
                "ped", cache.get("ped", "H1")))
            self.assertFalse(c1._disk_fresh(
                "result-runs", cache.get("result-runs", "H1")))
            self.assertTrue(c1._disk_fresh(
                "result-runs", cache.get("result-runs", "H2")))

    def test_disk_cache_result_runs_format_version(self):
        # 2026-12-27分の事故の再現: 着差・通過を取り込む前の
        # 旧形式キャッシュ（runs_format 無し）は、as_of が対象日
        # 以降でも鮮度なしとして取り直しの対象になる。
        with tempfile.TemporaryDirectory() as td:
            cache = nk.HorseDiskCache(Path(td))
            legacy = {"kind": "result-runs", "horse_id": "H9",
                      "as_of": "2026-12-27",
                      "value": [{"date": "2026-12-01"}]}
            (Path(td) / "result-runs-H9.json").write_text(
                json.dumps(legacy), encoding="utf-8")
            c1 = nk.DayCollector.__new__(nk.DayCollector)
            c1.date = "2026-12-27"
            self.assertFalse(c1._disk_fresh(
                "result-runs", cache.get("result-runs", "H9")))
            # put は現行形式を刻印し、as_of が対象日以降なら鮮度あり。
            cache.put("result-runs", "H9", "2026-12-27",
                      [{"date": "2026-12-01"}])
            entry = cache.get("result-runs", "H9")
            self.assertEqual(entry["runs_format"],
                             nk.RESULT_RUNS_FORMAT_VERSION)
            self.assertTrue(c1._disk_fresh("result-runs", entry))
            # 他の種別には刻印しない。
            cache.put("ped", "H9", "2026-12-27", {"sire": "X"})
            self.assertNotIn("runs_format", cache.get("ped", "H9"))

    def test_page_asset_summary(self):
        html = ('<html><head>'
                '<script src="https://cdn.example.com/a.js">'
                '</script>'
                '<script>var u = "/api/api_get_x.html";</script>'
                '</head><body>shell</body></html>')
        summary = nk.page_asset_summary(html)
        self.assertIn("a.js", summary)
        self.assertIn("/api/api_get_x.html", summary)


# --- 2026-11-30 実走#3 の残件に対する修正の回帰テスト -------
# フィクスチャは実ページ・実 API で確認した構造の再現。

# 地方の新聞ビューの AI展開予測（AiTenkai）。タブのラベル
# （スタート後/3コーナー/4コーナー）が並んだ直後に
# DevelopImg01（スタート後）のアイコン列が来る実構造。
NAR_DEVELOP_HTML = """
<html><head><title>金沢1R 新聞</title></head><body>
<div class="AiTenkaiBlock02 Dirt">
<ul class="PositionTab" id="CornerSwitch">
<li class="Active"><a href="javascript:void(0);" id="Corner01">
<span class="Btn">スタート後</span></a></li>
<li><a href="javascript:void(0);" id="Corner02">
<span class="Btn">3コーナー</span></a></li>
<li><a href="javascript:void(0);" id="Corner03">
<span class="Btn">4コーナー</span></a></li>
</ul>
<div class="DevelopImg01 Dirt"><div class="DevelopImgWrap">
<a href="https://db.netkeiba.com/horse/1">
<span class="HorseIcon Color03" id="Horse2">
<span class="Waku Waku2">2</span>
<span class="HorseName">サンプ</span></span></a>
<a href="https://db.netkeiba.com/horse/2">
<span class="HorseIcon Color03" id="Horse1">
<span class="Waku Waku1">1</span>
<span class="HorseName">テスト</span></span></a>
<a href="https://db.netkeiba.com/horse/3">
<span class="HorseIcon Color03" id="Horse3">
<span class="Waku Waku3">3</span>
<span class="HorseName">ミホノ</span></span></a>
</div></div>
<div class="DevelopImg03 Dirt"><div class="DevelopImgWrap">
<a href="https://db.netkeiba.com/horse/3">
<span class="HorseIcon Color03" id="Horse3">
<span class="Waku Waku3">3</span>
<span class="HorseName">ミホノ</span></span></a>
<a href="https://db.netkeiba.com/horse/2">
<span class="HorseIcon Color03" id="Horse2">
<span class="Waku Waku2">2</span>
<span class="HorseName">サンプ</span></span></a>
<a href="https://db.netkeiba.com/horse/1">
<span class="HorseIcon Color03" id="Horse1">
<span class="Waku Waku1">1</span>
<span class="HorseName">テスト</span></span></a>
</div></div>
</div>
</body></html>
"""

# DevelopImg01 だけがある形（実ページの素 HTML はこの形）
NAR_DEVELOP_START_ONLY_HTML = """
<html><head><title>金沢1R 新聞</title></head><body>
<ul class="PositionTab" id="CornerSwitch">
<li class="Active"><a href="javascript:void(0);" id="Corner01">
<span class="Btn">スタート後</span></a></li>
<li><a href="javascript:void(0);" id="Corner02">
<span class="Btn">3コーナー</span></a></li>
<li><a href="javascript:void(0);" id="Corner03">
<span class="Btn">4コーナー</span></a></li>
</ul>
<div class="DevelopImg01 Dirt"><div class="DevelopImgWrap">
<a href="https://db.netkeiba.com/horse/1">
<span class="HorseIcon Color03" id="Horse3">
<span class="Waku Waku3">3</span>
<span class="HorseName">ミホノ</span></span></a>
<a href="https://db.netkeiba.com/horse/2">
<span class="HorseIcon Color03" id="Horse1">
<span class="Waku Waku1">1</span>
<span class="HorseName">テスト</span></span></a>
<a href="https://db.netkeiba.com/horse/3">
<span class="HorseIcon Color03" id="Horse2">
<span class="Waku Waku2">2</span>
<span class="HorseName">サンプ</span></span></a>
</div></div>
</body></html>
"""

PRO_LIST_PAGE_HTML = """
<html><head><title>金沢1R プロ予想一覧</title></head><body>
<!-- padding padding padding padding padding padding padding
     padding padding padding padding padding padding padding -->
<ul>
<li><a href="yoso_pro_opinion_detail.html?race_id=202646113001&yosoka_id=20&rf=list">馬場適正</a></li>
<li><a href="yoso_pro_opinion_detail.html?yosoka_id=7&race_id=202646113001">別予想家</a></li>
</ul>
</body></html>
"""

PRO_MARK_LIST_HTML = """
<html><head><title>金沢1R 予想</title></head><body>
<!-- padding padding padding padding padding padding padding
     padding padding padding padding padding padding padding -->
<a href="https://nar.netkeiba.com/yoso/yoso_pro_opinion_list.html?race_id=202646113001">プロ予想一覧</a>
</body></html>
"""

PRO_DETAIL_LIST_LANDING_HTML = """
<html><head><title>金沢1R プロ予想一覧</title></head><body>
<!-- padding padding padding padding padding padding padding
     padding padding padding padding padding padding padding -->
<p>プロ予想一覧（詳細リンクなし）</p>
</body></html>
"""

PRO_DETAIL_HTML = """
<html><head><title>金沢1R プロ予想詳細</title></head><body>
<!-- padding padding padding padding padding padding padding
     padding padding padding padding padding padding padding -->
<div class="OpinionList">
<p>[1] テストウマ 指数 63.37</p>
<p>[2] サンプルホース 指数 41.42</p>
<p>[3] ミホノテスト 指数 55.01</p>
</div>
</body></html>
"""


class _FakeResp:
    def __init__(self, text, url, status=200):
        self.text = text
        self.url = url
        self.status_code = status


class _AuthenticatedFetchSession:
    def __init__(self, text, url, status=200, authenticated=True):
        self.text = text
        self.url = url
        self.status = status
        self.cookies = {"nkauth": "test-cookie"} if authenticated else {}

    def get(self, url, timeout=None, headers=None):
        return _FakeResp(self.text, self.url, status=self.status)


class _StubSession:
    """URL の部分一致で応答を返すセッションの代役。
    呼ばれた URL を記録する（試行経路の検証用）。"""

    def __init__(self, routes):
        self.routes = routes
        self.calls: list[str] = []

    def get(self, url, timeout=None, headers=None):
        self.calls.append(url)
        for needle, text in self.routes:
            if needle in url:
                if callable(text):
                    text = text(url)
                return _FakeResp(text, url)
        return _FakeResp("", url, status=404)


class _AnalysisPostSession:
    def __init__(self, payload, status=200):
        self.payload = json.dumps(payload, ensure_ascii=False)
        self.status = status
        self.cookies = {"nkauth": "fake-cookie"}
        self.calls = []

    def post(self, url, data=None, timeout=None, headers=None):
        self.calls.append({
            "url": url, "data": data, "timeout": timeout,
            "headers": headers})
        return _FakeResp(self.payload, url, status=self.status)


class AnalysisApiTests(unittest.TestCase):
    def test_analysis_scores_match_frontend_icons_and_keep_api_rows(self):
        root = {
            "freq_horse": [
                {
                    "horse_id": "H1", "horse_name": "テストウマ",
                    "race_count": "3", "total_eval": "A",
                    "course_score": "6.5", "kyori_score": "4.1",
                    "blood_score": "6.1", "rotate_score": "2",
                    "waku_score": "4", "other_score": "0",
                },
                {
                    "horse_id": "H2", "horse_name": "評価欠損",
                    "race_count": "8", "total_eval": "",
                },
            ],
            "freq_sire": {"H1": {"sire_name": "種牡馬"}},
            "freq_bms": {"H1": {"bms_name": "母父"}},
            "freq_jockey": {"H1": {"jockey_name": "騎手"}},
            "freq_trainer": {"H1": {"trainer_name": "調教師"}},
        }
        horses, absent, missing = nk.parse_horse_analysis_api(
            root,
            {"1": {"name": "テストウマ"},
             "2": {"name": "評価欠損"},
             "3": {"name": "初出走"}},
            {"1": "H1", "2": "H2"},
        )
        entry = horses["1"]
        self.assertEqual(entry["総合評価"], "A")
        self.assertEqual(entry["コース"]["判定"], "◎")
        self.assertEqual(entry["距離"]["判定"], "○")
        self.assertEqual(entry["産駒"]["判定"], "◎")
        self.assertEqual(entry["ローテ"]["判定"], "△")
        self.assertEqual(entry["枠順"]["判定"], "△")
        self.assertNotIn("判定", entry["その他"])
        self.assertEqual(entry["api"]["freq_sire"]["sire_name"], "種牡馬")
        self.assertEqual(entry["api"]["freq_bms"]["bms_name"], "母父")
        self.assertEqual(entry["api"]["freq_trainer"]["trainer_name"],
                         "調教師")
        self.assertEqual(entry["api"]["freq_jockey"]["jockey_name"],
                         "騎手")
        self.assertEqual(entry["api"]["freq_horse"]["course_score"], "6.5")
        self.assertEqual(absent, {
            "3": "AplFreqSumに当該馬の評価行なし（初出走表示）"})
        self.assertEqual(missing, ["2"])

    def test_analysis_api_uses_circuit_endpoint_and_json_post(self):
        race_id = "202605050912"
        root = {"freq_horse": []}
        session = _AnalysisPostSession({
            "status": "OK",
            "data": {f"nkrace_freq_sum::{race_id}": root},
        })
        collector = nk.DayCollector(
            session, "2026-11-30", Path("/tmp"), 0.0,
            nk.ALL_MATERIALS)
        self.assertEqual(
            collector._analysis_api_payload(race_id, "jra"), root)
        call = session.calls[0]
        self.assertEqual(
            call["url"], "https://race.sp.netkeiba.com/race_api/")
        self.assertEqual(call["data"], {
            "input": "UTF-8", "output": "json",
            "class": "AplFreqSum", "method": "get",
            "compress": "0", "race_id": race_id})
        self.assertIn("XMLHttpRequest", call["headers"]["X-Requested-With"])

    def test_collection_saves_api_rows_and_records_unscored_horse(self):
        race_id = "202605050912"
        root = {
            "freq_horse": [
                {"horse_id": "H1", "horse_name": "テストウマ",
                 "race_count": "3", "total_eval": "B",
                 "course_score": "5.2"},
                {"horse_id": "H2", "horse_name": "評価欠損",
                 "race_count": "8", "total_eval": ""},
            ],
            "freq_jockey": {
                "H1": {"jockey_id": "J1", "jockey_name": "騎手名"},
            },
            "freq_trainer": {
                "H1": {"trainer_id": "T1", "trainer_name": "調教師名"},
            },
        }
        session = _AnalysisPostSession({
            "status": "OK",
            "data": {f"nkrace_freq_sum::{race_id}": root},
        })
        collector = nk.DayCollector(
            session, "2026-11-30", Path("/tmp"), 0.0,
            nk.ALL_MATERIALS)
        collector.horse_ids[race_id] = {"1": "H1", "2": "H2"}
        roster = {"1": {"name": "テストウマ"},
                  "2": {"name": "評価欠損", "jockey": "既存騎手"}}
        collector._collect_analysis(
            race_id, "jra", "jra-2026-11-30-東京-12",
            roster)

        saved = collector.store["jra"]["analysis"][race_id]
        self.assertEqual(saved["source"],
                         "netkeiba race_api AplFreqSum")
        self.assertEqual(saved["horses"]["1"]["総合評価"], "B")
        self.assertEqual(saved["horses"]["1"]["コース"]["判定"], "○")
        self.assertEqual(saved["horses"]["1"]["api"]["freq_horse"],
                         root["freq_horse"][0])
        self.assertEqual(roster["1"]["jockey"], "騎手名")
        self.assertEqual(roster["1"]["trainer"], "調教師名")
        self.assertEqual(roster["1"]["jockey_id"], "J1")
        self.assertEqual(roster["1"]["trainer_id"], "T1")
        self.assertEqual(roster["1"]["trainer_source"],
                         "netkeiba race_api AplFreqSum")
        self.assertEqual(roster["2"]["jockey"], "既存騎手")
        self.assertEqual(len(collector.failures), 1)
        self.assertIn("馬番: 2", collector.failures[0]["reason"])


class Run3FixTests(unittest.TestCase):
    def test_parse_jsonp_bare_parens(self):
        payload = nk.parse_jsonp('({"status": "OK", "data": {}})')
        self.assertIsNotNone(payload)

    def test_api_payload_uses_jsonp_params(self):
        # 実 API の必須パラメータ（input=UTF-8&output=jsonp
        # ＋callback）が付いた URL で叩き、JSONP を読む
        body = "arvexqcb(" + json.dumps(PRO_LIST_PAYLOAD) + ")"
        stub = _StubSession([
            ("api_get_pro_yoso_list_v2.html", body)])
        collector = nk.DayCollector(stub, "2026-11-30",
                                    Path("/tmp"), 0.0,
                                    nk.ALL_MATERIALS)
        payload, notes = collector._api_payload(
            ["https://race.netkeiba.com/api/",
             "https://race.netkeiba.com/yoso/"],
            "api_get_pro_yoso_list_v2.html", "202605050912",
            referer="https://race.netkeiba.com/race/"
                    "newspaper.html?race_id=202605050912")
        self.assertIsNotNone(payload)
        first = stub.calls[0]
        self.assertIn("input=UTF-8", first)
        self.assertIn("output=jsonp", first)
        self.assertIn("callback=arvexqcb", first)
        self.assertIn("/api/", first)
        columns, marks = nk.parse_pro_yoso_list(payload, ROSTER)
        self.assertEqual(columns, ["本紙", "CP予想"])

    def test_api_payload_var_export_diagnostics(self):
        # output=jsonp が効かない応答（var_export ダンプ）が
        # 返る場合は payload None で、試行メモに形式と経路が
        # 残る（実走#3 の empty payload の切り分け形）
        dump = "array (\n  'status' => 'OK',\n  'data' => \n)"
        stub = _StubSession([
            ("api_get_pro_yoso_list_v2.html", dump)])
        collector = nk.DayCollector(stub, "2026-11-30",
                                    Path("/tmp"), 0.0,
                                    nk.ALL_MATERIALS)
        payload, notes = collector._api_payload(
            ["https://nar.netkeiba.com/yoso/",
             "https://nar.netkeiba.com/api/"],
            "api_get_pro_yoso_list_v2.html", "202646113001")
        self.assertIsNone(payload)
        joined = " / ".join(notes)
        self.assertIn("var_export形式", joined)
        self.assertIn("primary+cb+ref", joined)
        self.assertIn("swapped+cb+ref", joined)
        self.assertIn("HTTP 200", joined)
        # 入れ替えパス（/api/）も実際に試している
        self.assertTrue(any("/api/" in u for u in stub.calls))
        self.assertTrue(any("/yoso/" in u for u in stub.calls))

    def test_fetch_distinguishes_expired_session(self):
        session = _AuthenticatedFetchSession(
            "access denied", "https://race.netkeiba.com/race/speed.html",
            status=403, authenticated=False)
        with self.assertRaisesRegex(nk.CollectError, "SESSION_EXPIRED"):
            nk.fetch_full(session, "https://race.netkeiba.com/race/speed.html")

    def test_fetch_distinguishes_premium_denial(self):
        session = _AuthenticatedFetchSession(
            "access denied", "https://race.netkeiba.com/race/speed.html",
            status=403)
        with self.assertRaisesRegex(
                nk.CollectError, "PREMIUM_ACCESS_DENIED"):
            nk.fetch_full(session, "https://race.netkeiba.com/race/speed.html")

    def test_fetch_detects_premium_gate_page(self):
        session = _AuthenticatedFetchSession(
            "<html>プレミアム会員限定コンテンツ</html>",
            "https://race.netkeiba.com/race/speed.html")
        with self.assertRaisesRegex(
                nk.CollectError, "PREMIUM_ACCESS_DENIED"):
            nk.fetch_full(session, "https://race.netkeiba.com/race/speed.html")

    def test_fetch_detects_login_redirect(self):
        session = _AuthenticatedFetchSession(
            "login", "https://regist.netkeiba.com/?pid=login")
        with self.assertRaisesRegex(nk.CollectError, "SESSION_EXPIRED"):
            nk.fetch_full(session, "https://race.netkeiba.com/race/speed.html")

    def test_fetch_allows_authenticated_data_page(self):
        body = "<html>" + ("speed index " * 30) + "</html>"
        url = "https://race.netkeiba.com/race/speed.html"
        session = _AuthenticatedFetchSession(body, url)
        self.assertEqual(nk.fetch_full(session, url), (body, url))

    def test_pace_develop_img_phases(self):
        # AiTenkai の DevelopImg が正しい時点に帰属する
        # （タブのラベルで誤読して start を c4 に入れない）
        result = nk.parse_pace(NAR_DEVELOP_HTML, ROSTER)
        self.assertIsNotNone(result)
        groups = result["positions_groups"]
        self.assertEqual(groups["start"], [[2, 1, 3]])
        self.assertEqual(groups["c4"], [[3, 2, 1]])
        self.assertNotIn("c3", groups)

    def test_pace_develop_img_start_only(self):
        # DevelopImg01 だけの実形では start だけが入る
        # （実走#2/#3 で c4 に入っていた並びの正しい帰属）
        result = nk.parse_pace(NAR_DEVELOP_START_ONLY_HTML,
                               ROSTER)
        self.assertIsNotNone(result)
        self.assertEqual(result["positions_groups"],
                         {"start": [[3, 1, 2]]})

    def test_merge_newspaper_keeps_old_columns_and_races(self):
        old = {
            "R1": {"columns": ["本紙", "CP予想"],
                   "horses": {
                       "1": {"name": "テストウマ",
                             "marks": {"本紙": "○",
                                       "CP予想": "◎"},
                             "chokyo": "まずまずC",
                             "rating": 85.5}}},
            "R2": {"columns": ["本紙"],
                   "horses": {"1": {"name": "サンプルホース",
                                    "marks": {"本紙": "◎"},
                                    "chokyo": None,
                                    "rating": None}}},
        }
        new = {
            "R1": {"columns": ["本紙"],
                   "horses": {
                       "1": {"name": "テストウマ",
                             "marks": {"本紙": "◎"},
                             "chokyo": None, "rating": None}}},
        }
        merged = nk._merge_races("newspaper", old, new)
        # 今回取れなかったレース R2 が消えない
        self.assertIn("R2", merged)
        entry = merged["R1"]["horses"]["1"]
        # 今回の本紙が勝ち、今回欠けた CP予想・調教・
        # レーティングは既存が残る
        self.assertEqual(entry["marks"],
                         {"本紙": "◎", "CP予想": "◎"})
        self.assertEqual(entry["chokyo"], "まずまずC")
        self.assertEqual(entry["rating"], 85.5)
        self.assertEqual(merged["R1"]["columns"],
                         ["本紙", "CP予想"])

    def test_merge_pace_keeps_old_phases(self):
        old = {"R1": {
            "pace_ai": "M",
            "positions_groups": {"start": [[1, 2, 3]],
                                 "c3": [[1, 3, 2]],
                                 "c4": [[1, 2, 3]]},
            "horses_extra": {"1": {"name": "テストウマ",
                                   "stretch": "○",
                                   "style_class": "先行"}}}}
        new = {"R1": {
            "pace_ai": "H",
            "positions_groups": {"start": [[2, 1, 3]]},
            "horses_extra": {"1": {"name": "テストウマ",
                                   "stretch": None,
                                   "style_class": None}}}}
        merged = nk._merge_races("pace", old, new)
        entry = merged["R1"]
        self.assertEqual(entry["pace_ai"], "H")
        self.assertEqual(entry["positions_groups"]["start"],
                         [[2, 1, 3]])
        # 今回欠けた c3/c4 と style_class は既存が残る
        self.assertEqual(entry["positions_groups"]["c3"],
                         [[1, 3, 2]])
        self.assertEqual(entry["positions_groups"]["c4"],
                         [[1, 2, 3]])
        self.assertEqual(
            entry["horses_extra"]["1"]["style_class"], "先行")

    def test_rerun_finals_do_not_shrink_box(self):
        # 既存の箱（別レース＋手厚い pace）がある状態で、
        # 今回分だけを持つ collector が write_finals しても
        # 既存分が消えない・減らない
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            box = tmp / "2026-11-29" / "jra"
            box.mkdir(parents=True)
            old_pace = {
                "date": "2026-11-29", "material": "pace forecast",
                "coverage": {},
                "races": {
                    "202605050801": {
                        "pace_ai": "M",
                        "positions_groups": {
                            "start": [[1, 2, 3]],
                            "c3": [[1, 3, 2]], "c4": [[1, 2, 3]]},
                        "horses_extra": {}},
                    "202605050802": {
                        "pace_ai": "S",
                        "positions_groups": {
                            "start": [[1, 2]], "c3": [[1, 2]],
                            "c4": [[1, 2]]},
                        "horses_extra": {}}}}
            (box / "pace-forecast.json").write_text(
                json.dumps(old_pace, ensure_ascii=False))
            collector = make_collector(tmp)
            # 今回分は start だけ（c3/c4 が取れなかった再実行）
            collector.store["jra"]["pace"]["202605050801"] = {
                "pace_ai": "H",
                "positions_groups": {"start": [[2, 1, 3]]},
                "horses_extra": {
                    n: {"name": e["name"], "stretch": None,
                        "style_class": None}
                    for n, e in ROSTER.items()}}
            collector.write_finals("jra")
            pace = json.loads(
                (box / "pace-forecast.json").read_text())
            races = pace["races"]
            # 今回触らなかったレースが残る
            self.assertIn("202605050802", races)
            entry = races["202605050801"]
            self.assertEqual(entry["pace_ai"], "H")
            self.assertEqual(
                entry["positions_groups"]["start"], [[2, 1, 3]])
            self.assertEqual(
                entry["positions_groups"]["c3"], [[1, 3, 2]])
            # part ファイル側も既存レースが残る
            collector.venue_of_race["202605050802"] = ("jra", "東京")
            part_path = box / "pace-part-tokyo.json"
            part_path.write_text(json.dumps({
                "date": "2026-11-29", "material": "pace forecast",
                "venue": "東京",
                "races": {"202605050802":
                          old_pace["races"]["202605050802"]}},
                ensure_ascii=False))
            collector.write_parts("jra", "東京")
            part = json.loads(part_path.read_text())
            self.assertIn("202605050802", part["races"])
            self.assertIn("202605050801", part["races"])

    def test_merge_profiles_keeps_untouched_horses(self):
        old = {"H1": {"sire": "父A", "dam": "母A"},
               "H2": {"sire": "父B", "dam": "母B"}}
        new = {"H1": {"sire": "父A", "dam": None}}
        merged = nk._merge_profiles(old, new)
        self.assertEqual(merged["H2"],
                         {"sire": "父B", "dam": "母B"})
        # 今回 None の項目は既存を保持する
        self.assertEqual(merged["H1"]["dam"], "母A")


# ------------------------------------------------------------------
# 実走#4診断に基づく修正分（2026-11-30）
# ------------------------------------------------------------------

SPEED_MAIN_HIDDEN_HTML = """
<table class="SpeedIndex_Table Default RaceTable01">
<tr class="Header">
<th>枠</th><th>馬 番</th><th>印</th><th>馬名</th><th>性齢</th>
<th>斤量</th><th>騎手</th><th>最 高</th><th>５走 平均</th>
<th>距 離</th><th>コ ｜ ス</th>
<th colspan="3">近走成績</th><th>単勝 オッズ</th><th>人 気</th>
</tr>
<tr class="Header"><th>3走</th><th>2走</th><th>前走</th></tr>
<tr>
<td>1</td><td>1</td><td>--</td>
<td><a href="https://db.netkeiba.com/horse/2023100001">テストウマ</a></td>
<td>牝3</td><td>55.0</td><td>津村明秀</td>
<td><span class="Sort_Function_Data_Hidden">1086</span>
<a href="https://db.netkeiba.com/race/202605040107">86</a></td>
<td><span class="Sort_Function_Data_Hidden">1081</span>81</td>
<td><span class="Sort_Function_Data_Hidden">1086</span>
<a href="https://db.netkeiba.com/race/202605040107">86</a></td>
<td><span class="Sort_Function_Data_Hidden">1088</span>
<a href="https://db.netkeiba.com/race/202505050503">88</a></td>
<td><span class="Sort_Function_Data_Hidden">1077</span>
<a href="https://db.netkeiba.com/race/202607010409">77</a></td>
<td><span class="Sort_Function_Data_Hidden">1070</span>
<a href="https://db.netkeiba.com/race/202605050512">70</a></td>
<td><span class="Sort_Function_Data_Hidden">1086</span>
<a href="https://db.netkeiba.com/race/202605050912">86</a></td>
<td>11.1</td><td>3</td>
</tr>
</table>
"""

AI_PACE_SCRIPT_HTML = r"""
<div class="AiTenkaiArea01">
<div class="DataBox"><span class="Data Pace_M NoCheckData">M</span></div>
</div>
<script>
var update = "if (!c1 && !c2) { switch (corner) {\n"
+ "case \'Corner01\':\n"
+ "$(\"#Horse1\").css({ \'top\':\'0%\', \'left\':\'0%\' });"
+ "$(\"#Horse2\").css({ \'top\':\'0%\', \'left\':\'20%\' });"
+ "$(\"#Horse3\").css({ \'top\':\'30%\', \'left\':\'10%\' });"
+ "break;\n"
+ "case \'Corner02\':\n"
+ "$(\"#Horse3\").css({ \'top\':\'0%\', \'left\':\'0%\' });"
+ "$(\"#Horse1\").css({ \'top\':\'16%\', \'left\':\'0%\' });"
+ "$(\"#Horse2\").css({ \'top\':\'16%\', \'left\':\'30%\' });"
+ "break;\n"
+ "case \'Corner03\':\n"
+ "$(\"#Horse2\").css({ \'top\':\'0%\', \'left\':\'0%\' });"
+ "$(\"#Horse3\").css({ \'top\':\'0%\', \'left\':\'15%\' });"
+ "$(\"#Horse1\").css({ \'top\':\'40%\', \'left\':\'0%\' });"
+ "break; } } else { switch (corner) {\n"
+ "case \'Corner01\':\n"
+ "$(\"#Horse3\").css({ \'top\':\'0%\', \'left\':\'0%\' });"
+ "$(\"#Horse2\").css({ \'top\':\'0%\', \'left\':\'20%\' });"
+ "$(\"#Horse1\").css({ \'top\':\'30%\', \'left\':\'10%\' });"
+ "break; } }";
</script>
"""

AI_PACE_STATIC_HTML = """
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
"""

KYAKU_SP_HTML = """
<table class="RaceCommon_Table Kyaku_Type">
<tr><th>逃げ</th><td>−</td></tr>
<tr><th>先行</th><td>
<div class="Kyaku_Type_box">
<span class="WakuBan7 Waku_Umaban">2</span><br>
<span class="UmaName">サンプ</span></div>
</td></tr>
<tr><th>差し</th><td>
<div class="Kyaku_Type_box">
<span class="WakuBan1 Waku_Umaban">1</span><br>
<span class="UmaName">テスト</span></div>
<div class="Kyaku_Type_box">
<span class="WakuBan3 Waku_Umaban">3</span><br>
<span class="UmaName">ミホノ</span></div>
</td></tr>
</table>
"""


class Run4FixTests(unittest.TestCase):
    def test_speed_main_hidden_sort_span(self):
        # セル内の隠し並べ替えキー（値+1000）を除いて読み、
        # 2段見出しの近走・「コ｜ス」見出しも解決する
        result = nk._speed_table_parse(
            SPEED_MAIN_HIDDEN_HTML, want_recent5=False)
        self.assertEqual(result["1"]["nk_best"], 86)
        self.assertEqual(result["1"]["nk_avg5"], 81)
        self.assertEqual(result["1"]["nk_dist"], 86)
        self.assertEqual(result["1"]["nk_course"], 88)
        self.assertEqual(result["1"]["nk_recent"], [77, 70, 86])
        self.assertEqual(result["1"]["name"], "テストウマ")

    def test_speed_past_summary(self):
        summary = nk.parse_speed_past_summary(SPEED_PAST_HTML)
        self.assertEqual(summary["1"],
                         {"nk_best": 86, "nk_avg5": 81,
                          "nk_best_src": {"track": "東京", "surface": "芝",
                                          "distance": 1400, "value": 86}})
        self.assertEqual(summary["2"],
                         {"nk_best": 97, "nk_avg5": 85,
                          "nk_best_src": {"track": "中京", "surface": "芝",
                                          "distance": 1400, "value": 97}})

    def test_pace_ai_script_positions_jra(self):
        # スクリプトの最初の3局面（チェックなし）が正。
        # グループ内は中央＝left 降順
        result = nk.parse_pace(AI_PACE_SCRIPT_HTML, ROSTER,
                               "jra")
        self.assertEqual(result["pace_ai"], "M")
        groups = result["positions_groups"]
        self.assertEqual(groups["start"], [[2, 1], [3]])
        self.assertEqual(groups["c3"], [[3], [2, 1]])
        self.assertEqual(groups["c4"], [[3, 2], [1]])

    def test_pace_ai_script_positions_nar_ascending(self):
        # 地方はグループ内が left 昇順（本番収集との照合結果）
        result = nk.parse_pace(AI_PACE_SCRIPT_HTML, ROSTER,
                               "nar")
        groups = result["positions_groups"]
        self.assertEqual(groups["start"], [[1, 2], [3]])
        self.assertEqual(groups["c3"], [[3], [1, 2]])

    def test_pace_ai_static_figure_fallback(self):
        result = nk.parse_pace(AI_PACE_STATIC_HTML, ROSTER,
                               "jra")
        self.assertEqual(result["pace_ai"], "S")
        self.assertEqual(result["positions_groups"],
                         {"start": [[2, 1], [3]]})

    def test_kyaku_styles_sp_variant(self):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(KYAKU_SP_HTML, "html.parser")
        self.assertEqual(nk._kyaku_styles(soup),
                         {"2": "先行", "1": "差し", "3": "差し"})

    def test_gate_cp_column_skipped_when_cp_unpublished(self):
        # 収集時に「CP予想は列にあるが印0件」と記録された
        # レースは CP列チェックで落とさない
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            collector = make_collector(tmp)
            rid = "202605050801"
            news = collector.store["jra"]["newspaper"][rid]
            for h in news["horses"].values():
                h["marks"] = {"本紙": "◎"}
            collector.newspaper_cp[rid] = {"listed": True,
                                           "marks": 0}
            collector.write_finals("jra")
            failures = nk.run_gate(
                "2026-11-29", tmp / "2026-11-29",
                GateTests()._targets(), 0.90, {"newspaper"})
            self.assertFalse(any(
                f["material"] == "newspaper-cp-column"
                for f in failures))

    def test_gate_cp_column_flagged_without_record(self):
        # 記録が無ければ従来どおり CP列まるごと欠けを検知する
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            collector = make_collector(tmp)
            rid = "202605050801"
            news = collector.store["jra"]["newspaper"][rid]
            for h in news["horses"].values():
                h["marks"] = {"本紙": "◎"}
            collector.write_finals("jra")
            failures = nk.run_gate(
                "2026-11-29", tmp / "2026-11-29",
                GateTests()._targets(), 0.90, {"newspaper"})
            self.assertTrue(any(
                f["material"] == "newspaper-cp-column"
                for f in failures))

    def test_course_descriptor(self):
        html = ("<html><head><title>東京芝1400mの有利な枠順 "
                "データ分析・過去の傾向 | 東京12R</title>"
                "</head><body></body></html>")
        self.assertEqual(
            nk.parse_course_descriptor(html, "東京"),
            "東京芝1400m")
        self.assertIsNone(
            nk.parse_course_descriptor(html, "中山"))


if __name__ == "__main__":
    unittest.main()


class RaceListCircuitTests(unittest.TestCase):
    def test_nar_list_drops_central_code_65_and_jra_codes(self):
        html = ("race_id=202644111601 race_id=202665111609 "
                "race_id=202608111609 race_id=202636111602")
        with mock.patch.object(nk, "fetch", return_value=html):
            self.assertEqual(nk.race_list_for_date(None, "2026-11-16", "nar"),
                             ["202636111602", "202644111601"])

    def test_jra_past_date_falls_back_to_the_results_database(self):
        def fake(_s, url, **_kw):
            if "db.netkeiba.com" in url:
                return "/race/202608050611/ /race/202605050611/ /race/202644111601/"
            return "no links " * 100
        with mock.patch.object(nk, "fetch", side_effect=fake):
            self.assertEqual(nk.race_list_for_date(None, "2026-11-16", "jra"),
                             ["202605050611", "202608050611"])


# ------------------------------------------------------------------
# 2026-12-11 夜の事故対応: 新馬戦（存在しないデータ）と
# ゲート合否の作り替え
# ------------------------------------------------------------------

NO_DATA_RUNS_HTML = """
<html><head><title>テストウマの競走成績</title></head><body>
<h1>テストウマの競走成績</h1>
<p>競走データがありません</p>
</body></html>
"""

BROKEN_RUNS_HTML = """
<html><head><title>error</title></head><body>
<p>ページを表示できません</p>
</body></html>
"""


STANDARD_RUNS_HTML = """
<html><head><title>テストウマの競走成績</title></head><body>
<table class="db_h_race_results">
<tr><th>日付</th><th>開催</th><th>天気</th><th>R</th><th>レース名</th>
<th>映像</th><th>頭数</th><th>枠番</th><th>馬番</th><th>オッズ</th>
<th>人気</th><th>着順</th><th>騎手</th><th>斤量</th><th>距離</th>
<th>馬場</th><th>馬場指数</th><th>タイム</th><th>着差</th>
<th>タイム指数</th><th>通過</th><th>上がり</th><th>馬体重</th></tr>
<tr><td>2026/11/23</td><td>5東京7</td><td>晴</td><td>11</td>
<td><a href="/race/202605050611/">東京スポーツ杯2歳S</a></td>
<td></td><td>13</td><td>7</td><td>12</td><td>25.4</td>
<td>7</td><td>2</td><td>騎手名</td><td>56.0</td><td>芝1800</td>
<td>良</td><td>**</td><td>1:47.5</td><td>1/2</td>
<td>94</td><td>12-9-10</td><td>34.1</td><td>470(0)</td></tr>
<tr><td>2026/10/11</td><td>4京都4</td><td>晴</td><td>2</td>
<td><a href="/race/202608040402/">2歳未勝利</a></td>
<td></td><td>14</td><td>5</td><td>5</td><td>3.1</td>
<td>1</td><td>1</td><td>騎手名</td><td>56.0</td><td>芝2000</td>
<td>良</td><td>**</td><td>1:59.1</td><td></td>
<td>90</td><td>5-5-5-5</td><td>33.9</td><td>472(+2)</td></tr>
</table>
</body></html>
"""


class ResultRunsDetailTests(unittest.TestCase):
    def test_result_runs_carry_margin_and_corners(self):
        # db 成績表の「着差」「通過」列が過去走に入ること。
        # 通過の最後の要素が 4 角位置。勝ち馬の着差は空欄。
        runs = nk.parse_db_result_runs(STANDARD_RUNS_HTML)
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[0]["marginText"], "1/2")
        self.assertEqual(runs[0]["cornerPositions"], [12, 9, 10])
        self.assertEqual(runs[1]["marginText"], "")
        self.assertEqual(runs[1]["cornerPositions"], [5, 5, 5, 5])

    def test_parse_passing_rejects_non_numeric(self):
        self.assertIsNone(nk._parse_passing(""))
        self.assertIsNone(nk._parse_passing("**-**"))
        self.assertEqual(nk._parse_passing("4-4-3-3"), [4, 4, 3, 3])

    def test_first3f_seconds(self):
        self.assertEqual(
            nk.first3f_seconds([13.0, 11.8, 12.5, 12.6]), 37.3)
        self.assertIsNone(nk.first3f_seconds([13.0, 11.8]))
        self.assertIsNone(nk.first3f_seconds(None))

    def test_enrich_runs_with_results(self):
        runs = [{"date": "2026-11-23", "raceId": "202605050611",
                 "marginText": None, "cornerPositions": None},
                {"date": "2026-10-11", "raceId": "202608040402",
                 "marginText": "1/2", "cornerPositions": [5, 5, 5, 5]}]
        index = {
            "202605050611": {
                "raceLapTimes": [12.5, 11.0, 11.6, 12.0],
                "finishers": {"テストウマ": {
                    "marginText": "アタマ",
                    "cornerPositions": [12, 9, 10]}}},
            "202608040402": {
                "raceLapTimes": [12.9, 11.5, 12.2, 12.4],
                "finishers": {}},
        }
        out = nk.enrich_runs_with_results(runs, "テストウマ", index)
        # ラップのある分は前半3Fが付く。
        self.assertEqual(out[0]["first3FSeconds"], 35.1)
        self.assertEqual(out[1]["first3FSeconds"], 36.6)
        # db で欠けた着差・通過は結果表で補う。取れている分は
        # 上書きしない。
        self.assertEqual(out[0]["marginText"], "アタマ")
        self.assertEqual(out[0]["cornerPositions"], [12, 9, 10])
        self.assertEqual(out[1]["marginText"], "1/2")

    def test_load_results_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {"date": "2026-11-23", "races": {
                "jra-2026-11-23-東京-11": {
                    "netkeibaRaceId": "202605050611",
                    "result": {
                        "raceLapTimes": [12.5, 11.0, 11.6],
                        "finishers": [{"name": "テストウマ",
                                       "marginText": "",
                                       "cornerPositions": [3, 3]}]}}}}
            (Path(tmp) / "2026-11-23.json").write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8")
            index = nk.load_results_index(Path(tmp))
        entry = index["202605050611"]
        self.assertEqual(entry["raceLapTimes"], [12.5, 11.0, 11.6])
        self.assertIn("テストウマ", entry["finishers"])
        self.assertEqual(nk.load_results_index(Path("/nonexistent")),
                         {})


class DebutAndVerdictTests(unittest.TestCase):
    def test_result_runs_no_data_page_is_empty_not_failure(self):
        # 未出走馬の成績ページは表が無く「競走データが
        # ありません」と明示される（2026-12-11 実ページで
        # 確認）。これは取得失敗ではなく 0走。
        self.assertEqual(nk.parse_db_result_runs(NO_DATA_RUNS_HTML),
                         [])

    def test_result_runs_broken_page_stays_failure(self):
        # 明示文言の無い壊れたページは従来どおり失敗（None）。
        self.assertIsNone(nk.parse_db_result_runs(BROKEN_RUNS_HTML))

    def _collector(self):
        return nk.DayCollector(None, "2026-12-12", Path("/tmp"),
                               0.0, nk.ALL_MATERIALS)

    def test_speed_parse_empty_on_debut_race_is_not_applicable(self):
        race_id = "202606050305"
        collector = self._collector()
        collector.debut_race_titles[race_id] = "2歳新馬"
        with mock.patch.object(
                collector, "get",
                return_value="<html><body>no table</body></html>"):
            collector._collect_speed(
                race_id, "jra", "jra-2026-12-12-中山-05")
        self.assertEqual(collector.failures, [])
        self.assertEqual(len(collector.not_applicable), 1)
        self.assertEqual(
            collector.not_applicable[0]["material"], "speed")
        self.assertIn("2歳新馬",
                      collector.not_applicable[0]["reason"])

    def test_speed_parse_empty_on_normal_race_stays_failure(self):
        race_id = "202606050307"
        collector = self._collector()
        with mock.patch.object(
                collector, "get",
                return_value="<html><body>no table</body></html>"):
            collector._collect_speed(
                race_id, "jra", "jra-2026-12-12-中山-07")
        self.assertEqual(len(collector.failures), 1)
        self.assertEqual(collector.failures[0]["material"], "speed")
        self.assertEqual(collector.not_applicable, [])

    def test_analysis_missing_on_debut_race_marks_all_absent(self):
        race_id = "202606050305"
        roster = {"1": {"name": "テストウマ"},
                  "2": {"name": "サンプルホース"}}
        for payload in (
                {"status": "OK", "data": {}},
                {"status": "OK", "data": {
                    f"nkrace_freq_sum::{race_id}": {
                        "freq_jockey": {}}}}):
            session = _AnalysisPostSession(payload)
            collector = nk.DayCollector(
                session, "2026-12-12", Path("/tmp"), 0.0,
                nk.ALL_MATERIALS)
            collector.debut_race_titles[race_id] = "2歳新馬"
            collector._collect_analysis(
                race_id, "jra", "jra-2026-12-12-中山-05", roster)
            self.assertEqual(collector.failures, [])
            self.assertEqual(len(collector.not_applicable), 1)
            saved = collector.store["jra"]["analysis"][race_id]
            self.assertEqual(saved["horses"], {})
            self.assertEqual(
                set(saved["analysis_absent"]), {"1", "2"})

    def test_analysis_missing_on_normal_race_stays_failure(self):
        race_id = "202607040311"
        session = _AnalysisPostSession({"status": "OK", "data": {}})
        collector = nk.DayCollector(
            session, "2026-12-12", Path("/tmp"), 0.0,
            nk.ALL_MATERIALS)
        collector._collect_analysis(
            race_id, "jra", "jra-2026-12-12-中京-11",
            {"1": {"name": "テストウマ"}})
        self.assertEqual(len(collector.failures), 1)
        self.assertEqual(collector.failures[0]["material"],
                         "analysis")
        self.assertEqual(collector.not_applicable, [])

    def _targets(self, n):
        return [{"netkeiba_race_id": f"2026060503{i:02d}",
                 "arvexq_race_id": f"jra-2026-12-12-中山-{i:02d}"}
                for i in range(1, n + 1)]

    def test_verdict_passes_with_partial_gaps(self):
        # 2026-12-11 夜の実績相当: スピード・分析に一部の
        # 欠けがあっても、土台が取れていれば合格。
        failures = [
            {"race": "jra-2026-12-12-中山-01",
             "material": "speed", "values": 0, "roster": 16,
             "rate": 0.0},
            {"race": "jra-2026-12-12-中山-02",
             "material": "analysis", "values": 0, "roster": 14,
             "rate": 0.0},
        ]
        reasons = nk.gate_verdict(
            failures, self._targets(3),
            premium_confirmed=True, premium_expected=True)
        self.assertEqual(reasons, [])

    def test_verdict_fails_when_premium_dead(self):
        reasons = nk.gate_verdict(
            [], self._targets(3),
            premium_confirmed=False, premium_expected=True)
        self.assertEqual(len(reasons), 1)
        self.assertIn("プレミアム", reasons[0])

    def test_verdict_skips_premium_when_not_expected(self):
        # 全レースが新馬戦の日はプレミアム確認自体が
        # 意味を持たない（スピード指数が存在しない）。
        reasons = nk.gate_verdict(
            [], self._targets(3),
            premium_confirmed=False, premium_expected=False)
        self.assertEqual(reasons, [])

    def test_verdict_fails_when_entries_mostly_missing(self):
        failures = [
            {"race": "jra-2026-12-12-中山-01",
             "material": "race-entries", "values": 0, "roster": 0,
             "rate": 0.0},
            {"race": "jra-2026-12-12-中山-02",
             "material": "race-entries", "values": 0, "roster": 0,
             "rate": 0.0},
        ]
        reasons = nk.gate_verdict(
            failures, self._targets(3),
            premium_confirmed=True, premium_expected=True)
        self.assertEqual(len(reasons), 1)
        self.assertIn("出走表", reasons[0])

    def test_verdict_passes_when_entries_partially_missing(self):
        failures = [
            {"race": "jra-2026-12-12-中山-01",
             "material": "race-entries", "values": 0, "roster": 0,
             "rate": 0.0},
        ]
        reasons = nk.gate_verdict(
            failures, self._targets(3),
            premium_confirmed=True, premium_expected=True)
        self.assertEqual(reasons, [])


def _head_html(page_title, h1="テストレース"):
    return ("<html><head><title>" + page_title + "</title></head>"
            "<body>"
            '<h1 class="RaceName">' + h1 + "</h1>"
            '<div class="RaceData01">15:40発走 / 芝1600m / 天候:晴 / '
            "馬場:良</div></body></html>")


class RaceHeadGradeTests(unittest.TestCase):
    """parse_race_head の grade: ネット競馬の出馬表ページは
    <title> が「阪神ＪＦ(G1) 出馬表 | …」の形でグレードを
    レース名の直後に括弧書きする（2026-12-13 実物で確認）。
    その表記を拾い、無いレースでは None のままにする。"""

    def test_grade_g1_from_page_title(self):
        head = nk.parse_race_head(_head_html(
            "阪神ＪＦ(G1) 出馬表 | 2026年12月13日 阪神11R "
            "レース情報(JRA) - netkeiba", "阪神JF"))
        self.assertEqual(head["grade"], "G1")
        self.assertEqual(head["title"], "阪神JF")

    def test_grade_g3_capella(self):
        head = nk.parse_race_head(_head_html(
            "カペラＳ(G3) 出馬表 | 2026年12月13日 中山11R "
            "レース情報(JRA) - netkeiba", "カペラS"))
        self.assertEqual(head["grade"], "G3")

    def test_grade_g3_chunichi(self):
        head = nk.parse_race_head(_head_html(
            "中日新聞杯(G3) 出馬表 | 2026年12月12日 中京11R "
            "レース情報(JRA) - netkeiba", "中日新聞杯"))
        self.assertEqual(head["grade"], "G3")

    def test_grade_jpn3(self):
        head = nk.parse_race_head(_head_html(
            "クイーン賞(Jpn3) 出馬表 | 2026年12月3日 船橋11R "
            "レース情報(地方競馬) - netkeiba", "クイーン賞"))
        self.assertEqual(head["grade"], "Jpn3")

    def test_grade_fullwidth_parens_and_roman_numerals(self):
        head = nk.parse_race_head(_head_html(
            "テストＳ（Ｇ２） 出馬表 | レース情報(JRA) - netkeiba",
            "テストS"))
        self.assertEqual(head["grade"], "G2")
        head = nk.parse_race_head(_head_html(
            "テスト杯(GⅡ) 出馬表 | レース情報(JRA) - netkeiba",
            "テスト杯"))
        self.assertEqual(head["grade"], "G2")

    def test_no_grade_for_class_parentheses(self):
        head = nk.parse_race_head(_head_html(
            "甲東特別(2勝クラス) 出馬表 | 2026年12月13日 阪神12R "
            "レース情報(JRA) - netkeiba", "甲東特別"))
        self.assertIsNone(head["grade"])

    def test_no_grade_without_marker(self):
        head = nk.parse_race_head(_head_html(
            "知立S 出馬表 | 2026年12月12日 中京11R "
            "レース情報(JRA) - netkeiba", "知立S"))
        self.assertIsNone(head["grade"])
