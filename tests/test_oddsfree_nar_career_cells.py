"""Career cells in the odds-free NAR day record builder
(scripts/arvexq_oddsfree_nar_build.py, 2026-12-06).

The lane's jock_top3r / trainer_wr features read jock_starts /
jock_top3 / trainer_starts / trainer_wins from each record's feat,
but the packs carry only names — so the cells were permanently
absent. The builder now fills them from the results archive
(arvexq/prediction/career_form.py), strictly before the race date.
These tests pin: cells present with an archive, absent without
one, and the pack-side rotation / venue features unchanged.
"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_builder(name):
    path = ROOT / 'scripts' / (name + '.py')
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


NAR = _load_builder('arvexq_oddsfree_nar_build')

DAY = '2026-10-03'
NETID = '209901010103'


class _StubCareer:
    def __init__(self, jockey=(0, 0), trainer=(0, 0)):
        self._jockey = jockey
        self._trainer = trainer

    def jockey_starts_top3(self, name, day):
        return self._jockey if name else (0, 0)

    def trainer_starts_wins(self, name, day):
        return self._trainer if name else (0, 0)


class HorseFeatCareerTests(unittest.TestCase):
    def test_cells_filled_from_career(self):
        horse = {'jockey': '騎手A', 'trainer': '調教師A',
                 'allPastRuns': [], 'recentRaces': []}
        feat = NAR._horse_feat(horse, date(2026, 10, 3), '大井',
                               _StubCareer((25, 6), (40, 5)), DAY)
        self.assertEqual(feat['jock_starts'], 25)
        self.assertEqual(feat['jock_top3'], 6)
        self.assertEqual(feat['trainer_starts'], 40)
        self.assertEqual(feat['trainer_wins'], 5)

    def test_cells_absent_without_starts_or_archive(self):
        horse = {'jockey': '騎手Z', 'trainer': '調教師Z',
                 'allPastRuns': [], 'recentRaces': []}
        feat = NAR._horse_feat(horse, date(2026, 10, 3), '大井',
                               _StubCareer(), DAY)
        self.assertNotIn('jock_starts', feat)
        self.assertNotIn('trainer_starts', feat)
        feat = NAR._horse_feat(horse, date(2026, 10, 3), '大井')
        self.assertNotIn('jock_starts', feat)
        self.assertNotIn('trainer_starts', feat)

    def test_pack_features_unchanged(self):
        horse = {'jockey': '騎手A', 'trainer': '調教師A',
                 'allPastRuns': [
                     {'date': '2026-09-20', 'track': '大井',
                      'raceNumber': 3, 'distance': 1400, 'finish': 1,
                      'fieldSize': 12},
                     {'date': '2026-09-01', 'track': '川崎',
                      'raceNumber': 3, 'distance': 1400, 'finish': 2,
                      'fieldSize': 10}],
                 'recentRaces': []}
        feat = NAR._horse_feat(horse, date(2026, 10, 3), '大井',
                               _StubCareer((25, 6), (40, 5)), DAY)
        self.assertEqual(feat['rot_days'], 13)
        self.assertEqual(feat['venue_starts'], 1)
        self.assertEqual(feat['venue_wins'], 1)
        self.assertEqual(feat['venue_top3'], 1)


def _write(dirpath, name, obj):
    with open(os.path.join(dirpath, name), 'w') as fh:
        json.dump(obj, fh, ensure_ascii=False)


def _finisher(number, name, jockey, trainer, finish):
    return {"horseNumber": number, "name": name, "jockey": jockey,
            "trainer": trainer, "finish": finish}


class BuildRecordsCareerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        # results archive: one earlier day so 騎手A / 調教師A have form
        self.archive = root / 'archive'
        self.archive.mkdir()
        _write(self.archive, '2026-10-01.json', {
            "date": "2026-10-01", "races": {
                "nar-2026-10-01-大井-01": {
                    "track": "大井", "raceNumber": 1, "finishers": [
                        _finisher(1, "アルファ", "騎手A", "大井 調教師A", 1),
                        _finisher(2, "ブラボー", "騎手B", "大井 調教師B", 2),
                        _finisher(3, "チャーリー", "騎手A", "大井 調教師A", 3),
                    ]}}})
        # materials: the three files build_records always reads
        self.materials = root / 'materials'
        self.materials.mkdir()
        for name in ('speed-index', 'newspaper', 'pace-forecast'):
            _write(self.materials, name + '.json', {'races': {}})
        # one pack, three runners
        self.packs = root / 'packs'
        self.packs.mkdir()
        horses = [
            {"horseNumber": 1, "name": "アルファ", "jockey": "騎手A",
             "trainer": "調教師A", "allPastRuns": [], "recentRaces": []},
            {"horseNumber": 2, "name": "ブラボー", "jockey": "騎手B",
             "trainer": "調教師B", "allPastRuns": [], "recentRaces": []},
            {"horseNumber": 3, "name": "チャーリー", "jockey": "騎手A",
             "trainer": "調教師A", "allPastRuns": [], "recentRaces": []},
        ]
        _write(self.packs, f'nar-{DAY}-大井-01.json',
               {'detail': {'netkeibaRaceId': NETID, 'horses': horses}})
        self._env = os.environ.get('ARVEXQ_CAREER_FORM_DIR')

    def tearDown(self):
        if self._env is None:
            os.environ.pop('ARVEXQ_CAREER_FORM_DIR', None)
        else:
            os.environ['ARVEXQ_CAREER_FORM_DIR'] = self._env
        self._tmp.cleanup()

    def test_build_records_stamps_career_cells(self):
        os.environ['ARVEXQ_CAREER_FORM_DIR'] = str(self.archive)
        records, stats = NAR.build_records(
            DAY, str(self.materials), str(self.packs),
            nk_materials=str(Path(self._tmp.name) / 'none.json'))
        self.assertEqual(len(records), 1)
        feat = records[0]['feat']
        # 騎手A: 2 starts, 2 top3 before 10-03; 調教師A: 2 starts, 1 win
        self.assertEqual(feat['1']['jock_starts'], 2)
        self.assertEqual(feat['1']['jock_top3'], 2)
        self.assertEqual(feat['1']['trainer_starts'], 2)
        self.assertEqual(feat['1']['trainer_wins'], 1)
        self.assertEqual(stats['career_horses'], 3)

    def test_build_records_without_archive_leaves_cells_absent(self):
        os.environ['ARVEXQ_CAREER_FORM_DIR'] = str(
            Path(self._tmp.name) / 'missing-archive')
        records, stats = NAR.build_records(
            DAY, str(self.materials), str(self.packs),
            nk_materials=str(Path(self._tmp.name) / 'none.json'))
        self.assertEqual(len(records), 1)
        for feat in records[0]['feat'].values():
            self.assertNotIn('jock_starts', feat)
            self.assertNotIn('trainer_starts', feat)
        self.assertEqual(stats['career_horses'], 0)


if __name__ == '__main__':
    unittest.main()
