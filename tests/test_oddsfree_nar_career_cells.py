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


class BuildRecordsNameOverlayTests(unittest.TestCase):
    """Person-name overlay from the race-details packs.

    The static packs carry the NAR official CSV's spellings,
    which truncate jockey / trainer names to three characters
    (山田太 for 山田太郎); the career archive is keyed by the
    full names, so a truncated pack name matches nobody. With a
    details dir the builder overlays the full names from the
    collection lane's race-details pack before stamping; without
    one the cells stay absent (the pre-fix behaviour).
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        # archive: 山田太郎 rides two finishers (1st and 3rd) for
        # 佐藤健一 on 2026-10-01 -> jockey (2 starts, 2 top3),
        # trainer (2 starts, 1 win), strictly before DAY.
        self.archive = root / 'archive'
        self.archive.mkdir()
        _write(self.archive, '2026-10-01.json', {
            "date": "2026-10-01", "races": {
                "nar-2026-10-01-大井-01": {
                    "track": "大井", "raceNumber": 1, "finishers": [
                        _finisher(1, "アルファ", "山田太郎",
                                  "大井 佐藤健一", 1),
                        _finisher(2, "ブラボー", "山田太郎",
                                  "大井 佐藤健一", 3),
                    ]}}})
        self.materials = root / 'materials'
        self.materials.mkdir()
        for name in ('speed-index', 'newspaper', 'pace-forecast'):
            _write(self.materials, name + '.json', {'races': {}})
        # static pack: three-character spellings, as the official
        # CSV behind the packs carries them
        self.packs = root / 'packs'
        self.packs.mkdir()
        horses = [
            {"horseNumber": 1, "name": "アルファ", "jockey": "山田太",
             "trainer": "佐藤健", "allPastRuns": [], "recentRaces": []},
            {"horseNumber": 2, "name": "ブラボー", "jockey": "山田太",
             "trainer": "佐藤健", "allPastRuns": [], "recentRaces": []},
            {"horseNumber": 3, "name": "チャーリー", "jockey": "鈴木一",
             "trainer": "佐藤健", "allPastRuns": [], "recentRaces": []},
        ]
        _write(self.packs, f'nar-{DAY}-大井-01.json',
               {'detail': {'netkeibaRaceId': NETID, 'horses': horses}})
        # race-details pack: the same card with full names
        self.details = root / 'details'
        self.details.mkdir()
        full = [
            {"horseNumber": 1, "name": "アルファ", "jockey": "山田太郎",
             "trainer": "佐藤健一"},
            {"horseNumber": 2, "name": "ブラボー", "jockey": "山田太郎",
             "trainer": "佐藤健一"},
            {"horseNumber": 3, "name": "チャーリー", "jockey": "鈴木一郎",
             "trainer": "佐藤健一"},
        ]
        _write(self.details, f'nar-{DAY}-大井-01.json',
               {'detail': {'horses': full}})
        self._env = os.environ.get('ARVEXQ_CAREER_FORM_DIR')
        os.environ['ARVEXQ_CAREER_FORM_DIR'] = str(self.archive)

    def tearDown(self):
        if self._env is None:
            os.environ.pop('ARVEXQ_CAREER_FORM_DIR', None)
        else:
            os.environ['ARVEXQ_CAREER_FORM_DIR'] = self._env
        self._tmp.cleanup()

    def _build(self, **kw):
        return NAR.build_records(
            DAY, str(self.materials), str(self.packs),
            nk_materials=str(Path(self._tmp.name) / 'none.json'), **kw)

    def test_truncated_names_match_nobody_without_details(self):
        records, stats = self._build()
        self.assertEqual(len(records), 1)
        for feat in records[0]['feat'].values():
            self.assertNotIn('jock_starts', feat)
            self.assertNotIn('trainer_starts', feat)
        self.assertEqual(stats['names_fixed'], 0)

    def test_details_overlay_stamps_career_cells(self):
        records, stats = self._build(details_dir=str(self.details))
        self.assertEqual(len(records), 1)
        feat = records[0]['feat']
        self.assertEqual(feat['1']['jock_starts'], 2)
        self.assertEqual(feat['1']['jock_top3'], 2)
        self.assertEqual(feat['1']['trainer_starts'], 2)
        self.assertEqual(feat['1']['trainer_wins'], 1)
        # horse 3's rider is not in the archive, but its trainer
        # is: the overlay is per-field, not per-horse.
        self.assertNotIn('jock_starts', feat['3'])
        self.assertEqual(feat['3']['trainer_starts'], 2)
        self.assertEqual(stats['names_fixed'], 3)
        self.assertEqual(stats['career_horses'], 3)

    def test_missing_details_pack_falls_back(self):
        empty = Path(self._tmp.name) / 'empty-details'
        empty.mkdir()
        records, stats = self._build(details_dir=str(empty))
        self.assertEqual(len(records), 1)
        for feat in records[0]['feat'].values():
            self.assertNotIn('jock_starts', feat)
        self.assertEqual(stats['names_fixed'], 0)


if __name__ == '__main__':
    unittest.main()
