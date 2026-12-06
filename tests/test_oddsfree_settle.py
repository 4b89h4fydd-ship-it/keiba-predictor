"""Unit tests for the odds-free settle lane (chain-audit F1 fix,
2026-12-06): scripts/arvexq_oddsfree_settle.py.

The lanes refit every morning on dataset.json, but nothing ever
appended settled records to it — the pool froze at 2026-11-29.
The settle lane builds a date's records with the production
builder, attaches the confirmed winner / top-3 from the packs,
and appends only records that are new, result-confirmed and
material-joined. These tests pin:

* pack_result: only a 確定 result with exactly one winner
  settles; a dead heat or an unconfirmed result does not,
* a settled record lands in dataset.json in the dataset's key
  order with the pack's winner / top-3,
* re-running appends nothing (dedupe against the pool),
* a date with packs but no collected materials is reported as
  a gap, not settled,
* a record whose materials never joined (the 2026-11-30 NAR
  failure mode) is reported unjoined and kept out of the pool,
* a race whose result is not confirmed yet stays unsettled.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

from scripts import arvexq_oddsfree_settle as settle

DATE = '2026-12-01'
RID = f'nar-{DATE}-テスト-01'
NETID = '209901010101'
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pack(result=None, netid=NETID):
    det = {
        'id': RID, 'netkeibaRaceId': netid, 'venue': 'テスト',
        'surface': 'ダート', 'distance': 1400,
        'horses': [
            {'horseNumber': n, 'name': f'テスト{n}',
             'jockey': '山田太郎', 'trainer': '佐藤厩舎',
             'scratched': False, 'allPastRuns': []}
            for n in (1, 2, 3, 4)],
    }
    if result is not None:
        det['result'] = result
    return {'detail': det}


CONFIRMED = {'status': '確定', 'finishers': [
    {'finish': 1, 'horseNumber': 2},
    {'finish': 2, 'horseNumber': 1},
    {'finish': 3, 'horseNumber': 3},
    {'finish': 4, 'horseNumber': 4}]}


def _materials(root, date, netid=NETID, joined=True):
    d = os.path.join(root, 'rewrite', 'data', 'nk_forward',
                     date, 'nar')
    os.makedirs(d, exist_ok=True)
    races = {netid: {'horses': {
        '1': {'nk_best': 101.0}, '2': {'nk_best': 99.0}}}} \
        if joined else {}
    with open(os.path.join(d, 'speed-index.json'), 'w') as f:
        json.dump({'races': races}, f)
    news = {netid: {'horses': {
        '1': {'marks': {'本紙': '◎'}}}}} if joined else {}
    with open(os.path.join(d, 'newspaper.json'), 'w') as f:
        json.dump({'races': news}, f)
    with open(os.path.join(d, 'pace-forecast.json'), 'w') as f:
        json.dump({'races': {}}, f)


def _write_pack(root, pack, date=DATE, rid=RID):
    d = os.path.join(root, 'arvexq', 'ui', 'static',
                     'api-static', 'race')
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, rid + '.json'), 'w') as f:
        json.dump(pack, f, ensure_ascii=False)


def _fake_root():
    root = tempfile.mkdtemp()
    scripts = os.path.join(root, 'scripts')
    os.makedirs(scripts)
    shutil.copy(os.path.join(
        REPO, 'scripts', 'arvexq_oddsfree_nar_build.py'), scripts)
    base = os.path.join(root, 'rewrite', 'data', 'oddsfree_nar')
    os.makedirs(base)
    with open(os.path.join(base, 'dataset.json'), 'w') as f:
        f.write('[]')
    return root


class PackResultTest(unittest.TestCase):

    def test_confirmed_result(self):
        self.assertEqual(settle.pack_result(_pack(CONFIRMED)),
                         (2, [1, 2, 3]))

    def test_unconfirmed_status(self):
        res = dict(CONFIRMED, status='速報')
        self.assertIsNone(settle.pack_result(_pack(res)))

    def test_dead_heat_stays_unsettled(self):
        res = {'status': '確定', 'finishers': [
            {'finish': 1, 'horseNumber': 2},
            {'finish': 1, 'horseNumber': 1},
            {'finish': 3, 'horseNumber': 3}]}
        self.assertIsNone(settle.pack_result(_pack(res)))

    def test_missing_result(self):
        self.assertIsNone(settle.pack_result(_pack()))


class SettleCircuitTest(unittest.TestCase):

    def setUp(self):
        self.root = _fake_root()
        self.addCleanup(shutil.rmtree, self.root, True)

    def _dataset(self):
        return json.load(open(os.path.join(
            self.root, 'rewrite', 'data', 'oddsfree_nar',
            'dataset.json')))

    def test_appends_settled_record_in_dataset_key_order(self):
        _materials(self.root, DATE)
        _write_pack(self.root, _pack(CONFIRMED))
        report, n = settle.settle_circuit('nar', [DATE], self.root)
        self.assertEqual(n, 1)
        self.assertEqual(report[DATE]['appended'], [RID])
        ds = self._dataset()
        self.assertEqual(len(ds), 1)
        rec = ds[0]
        self.assertEqual(list(rec.keys()),
                         ['date', 'feat', 'field', 'race_id',
                          'segment', 'signals', 'top3', 'winner'])
        self.assertEqual(rec['winner'], 2)
        self.assertEqual(rec['top3'], [1, 2, 3])
        # materials joined: the newspaper mark reached the record
        self.assertIsNotNone(rec['signals']['1']['press_all'])

    def test_rerun_is_a_noop(self):
        _materials(self.root, DATE)
        _write_pack(self.root, _pack(CONFIRMED))
        settle.settle_circuit('nar', [DATE], self.root)
        report, n = settle.settle_circuit('nar', [DATE], self.root)
        self.assertEqual(n, 0)
        self.assertEqual(report[DATE]['status'], 'already-settled')
        self.assertEqual(len(self._dataset()), 1)

    def test_gap_when_materials_missing(self):
        _write_pack(self.root, _pack(CONFIRMED))
        report, n = settle.settle_circuit('nar', [DATE], self.root)
        self.assertEqual(n, 0)
        self.assertEqual(report[DATE]['status'], 'gap-no-materials')
        self.assertEqual(report[DATE]['races'], [RID])
        self.assertEqual(self._dataset(), [])

    def test_unjoined_record_kept_out(self):
        _materials(self.root, DATE, joined=False)
        _write_pack(self.root, _pack(CONFIRMED))
        report, n = settle.settle_circuit('nar', [DATE], self.root)
        self.assertEqual(n, 0)
        self.assertEqual(report[DATE]['unjoined'], [RID])
        self.assertEqual(self._dataset(), [])

    def test_unconfirmed_result_stays_unsettled(self):
        _materials(self.root, DATE)
        _write_pack(self.root,
                    _pack(dict(CONFIRMED, status='速報')))
        report, n = settle.settle_circuit('nar', [DATE], self.root)
        self.assertEqual(n, 0)
        self.assertEqual(report[DATE]['no_result'], [RID])
        self.assertEqual(self._dataset(), [])


if __name__ == '__main__':
    unittest.main()
