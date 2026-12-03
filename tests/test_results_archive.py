#!/usr/bin/env python3
"""arvexq_results_archive の単体テスト。

一時ディレクトリに最小のリポジトリ配置（scripts/ + rewrite/data/…）を
作り、CLI をサブプロセスで実行して、research/results への出力に
レースタイトル（raceMeta 経由）と斤量（persons 経由・finisher 直接の
両経路）が残り、値が無い馬には作られないことを確認する。
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "arvexq_results_archive.py"

NK = {
    "date": "2026-11-29",
    "races": {
        "jra-2026-11-29-東京-01": {
            "track": "東京", "raceNumber": 1,
            "raceMeta": {"title": "テスト賞", "surface": "ダート",
                         "distance": 1600, "weather": "曇",
                         "condition": "稍重"},
            "persons": {"8": {"jockey": "騎手甲", "trainer": "調教師乙",
                              "carriedWeight": 56.0}},
            "result": {
                "status": "確定",
                "finishers": [
                    {"finish": 1, "horseNumber": 8, "frameNumber": 4,
                     "name": "ウマエイト", "timeSeconds": 98.0,
                     "winOdds": 1.4, "popularity": 1, "bodyWeight": 490,
                     "bodyWeightChange": 4, "marginText": "",
                     "last3FSeconds": 36.5},
                    {"finish": 2, "horseNumber": 5, "frameNumber": 3,
                     "name": "ウマファイブ", "timeSeconds": 98.6,
                     "winOdds": 4.7, "popularity": 2, "bodyWeight": 494,
                     "bodyWeightChange": 2, "marginText": "3",
                     "last3FSeconds": 36.9, "carriedWeight": 54.0},
                    {"finish": 3, "horseNumber": 2, "frameNumber": 1,
                     "name": "ウマツー", "timeSeconds": 99.0,
                     "winOdds": 9.9, "popularity": 3, "bodyWeight": 480,
                     "bodyWeightChange": 0, "marginText": "1",
                     "last3FSeconds": 37.0},
                ],
                "payouts": [{"type": "単勝", "combination": "8",
                             "amount": 140}],
            },
        },
    },
}


class ArchiveTests(unittest.TestCase):
    def run_archive(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "scripts").mkdir(parents=True)
        shutil.copy(SCRIPT, tmp / "scripts" / "arvexq_results_archive.py")
        src_dir = tmp / "rewrite" / "data" / "nk_results"
        src_dir.mkdir(parents=True)
        (src_dir / "2026-11-29.json").write_text(
            json.dumps(NK, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable,
             str(tmp / "scripts" / "arvexq_results_archive.py"),
             "--date", "2026-11-29"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = (tmp / "rewrite" / "data" / "research" / "results"
               / "2026-11-29.json")
        return json.loads(out.read_text(encoding="utf-8"))

    def test_title_and_carried_weight_kept(self):
        data = self.run_archive()
        race = data["races"]["jra-2026-11-29-東京-01"]
        self.assertEqual(race["title"], "テスト賞")
        self.assertEqual(race["distance"], 1600)
        fins = {f["horseNumber"]: f for f in race["finishers"]}
        # persons side channel (the collector's normal route)
        self.assertEqual(fins[8]["carriedWeight"], 56.0)
        self.assertEqual(fins[8]["jockey"], "騎手甲")
        # a finisher that already carries the field itself
        self.assertEqual(fins[5]["carriedWeight"], 54.0)
        # no weight anywhere -> the key stays absent, never invented
        self.assertNotIn("carriedWeight", fins[2])
        # pre-existing fields are untouched
        self.assertEqual(fins[8]["bodyWeight"], 490)
        self.assertEqual(race["payouts"],
                         [{"type": "単勝", "combination": "8",
                           "amount": 140}])


if __name__ == "__main__":
    unittest.main()
