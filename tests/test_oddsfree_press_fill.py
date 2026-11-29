"""Unit tests for the newspaper fill rule in the odds-free day
record builders (scripts/arvexq_oddsfree_nar_build.py /
arvexq_oddsfree_jra_build.py).

The rule: a race present in newspaper.json whose runner has no
entry is unmarked, not missing — the builder fills an empty-marks
entry so press_all is 0 (the training corpus representation) and
counts the fill in the build stats. A race absent from
newspaper.json is a genuine gap: no fill, press signals stay None.
"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_builder(name):
    path = ROOT / 'scripts' / (name + '.py')
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


NAR = _load_builder('arvexq_oddsfree_nar_build')
JRA = _load_builder('arvexq_oddsfree_jra_build')

DAY = '2026-11-30'
NETID = '209901010101'


def _write(dirpath, name, obj):
    with open(os.path.join(dirpath, name), 'w') as f:
        json.dump(obj, f)


def _materials(tmp, segment, news_races):
    mdir = os.path.join(tmp, 'mat-' + segment)
    os.makedirs(mdir)
    _write(mdir, 'speed-index.json', {'races': {}})
    _write(mdir, 'newspaper.json', {'races': news_races})
    _write(mdir, 'pace-forecast.json', {'races': {}})
    if segment == 'nar':
        _write(mdir, 'nk-judgements.json', {'races': {}})
        _write(mdir, 'pro-index.json', {})
        _write(mdir, 'course-analysis-targets.json', {'targets': [
            {'arvexq_race_id': f'nar-{DAY}-大井-01',
             'netkeiba_race_id': NETID}]})
    return mdir


def _packs(tmp, segment):
    pdir = os.path.join(tmp, 'packs')
    os.makedirs(pdir, exist_ok=True)
    venue = '大井' if segment == 'nar' else '東京'
    pack = {'detail': {
        'netkeibaRaceId': NETID,
        'horses': [{'horseNumber': n} for n in (1, 2, 3, 4)],
    }}
    _write(pdir, f'{segment}-{DAY}-{venue}-01.json', pack)
    return pdir


def _build(mod, segment, news_races):
    with tempfile.TemporaryDirectory() as tmp:
        mdir = _materials(tmp, segment, news_races)
        pdir = _packs(tmp, segment)
        return mod.build_records(DAY, mdir, pdir)


class PressFillTest(unittest.TestCase):
    def _check(self, mod, segment):
        # Race collected; horses 3 and 4 have no newspaper entry.
        news = {NETID: {'horses': {
            '1': {'marks': {'本紙': '◎'}},
            '2': {'marks': {}},
        }}}
        records, stats = _build(mod, segment, news)
        self.assertEqual(len(records), 1)
        sig = records[0]['signals']
        self.assertEqual(sig['1']['press_all'], 5)
        # An existing empty-marks entry is already the canonical
        # unmarked form: press_all 0 and NOT counted as a fill.
        self.assertEqual(sig['2']['press_all'], 0)
        # Missing entries of a collected race are filled as
        # unmarked: press_all 0 (not None).
        self.assertEqual(sig['3']['press_all'], 0)
        self.assertEqual(sig['4']['press_all'], 0)
        self.assertEqual(stats['press_filled'], 2)

        # Race absent from the newspaper file: genuine gap, no
        # fill, press signals stay missing.
        records, stats = _build(mod, segment, {})
        self.assertEqual(len(records), 1)
        sig = records[0]['signals']
        for n in ('1', '2', '3', '4'):
            self.assertIsNone(sig[n]['press_all'])
        self.assertEqual(stats['press_filled'], 0)

    def test_nar_press_fill(self):
        self._check(NAR, 'nar')

    def test_jra_press_fill(self):
        self._check(JRA, 'jra')


if __name__ == '__main__':
    unittest.main()
