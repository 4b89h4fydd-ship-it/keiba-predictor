"""Unit tests for the odds-free NAR lane (oddsfree-nar-v2).

The lane (arvexq/prediction/oddsfree_nar.py) replaces the NAR
probability vector with a materials-only logistic regression when
the saved materials pass the per-race completeness gate. These
tests pin, on synthetic records:

* the feature contract (46 columns, no odds-derived names — the
  source measurement's banned-name audit),
* the gate (core-signal coverage per race),
* the four lane outcomes the publish hook acts on: applied /
  fallback (gate, missing record) / blocked (a published runner
  the materials record does not cover, named) / unavailable
  (no records file for the date — the lane is not armed),
* walk-forward hygiene: the target date's own records never enter
  the training set.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from arvexq.prediction import oddsfree_nar as lane


def _record(race_id, date, field, winner=None, strong=None,
            blank_core=False):
    signals = {}
    for n in field:
        s = {k: None for k in lane.SIGNALS}
        s['nk_avg5'] = -10.0 - n
        s['nk_best'] = -5.0 - n
        s['nk_recent5'] = -12.0 - n
        s['nk_dist'] = -9.0 - n
        s['nk_course'] = -8.0 - n
        s['press_all'] = 30 if n == strong else n
        s['press_cp'] = 5 if n == strong else 0
        s['pace_start_pct'] = 0.3
        s['pace_c3_pct'] = 0.4
        s['pace_c4_pct'] = 0.5
        s['baba'] = 50.0
        if blank_core:
            s['press_all'] = None
        signals[str(n)] = s
    rec = {'race_id': race_id, 'date': date, 'segment': 'nar',
           'field': list(field), 'signals': signals,
           'feat': {str(n): {'rot_days': 14, 'venue_starts': 3,
                             'venue_top3': 1, 'venue_avgfinpct': 0.5}
                    for n in field}}
    if winner is not None:
        rec['winner'] = winner
    return rec


class OddsFreeNarLaneTest(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix='oddsfree-nar-test-')
        train = []
        for i in range(24):
            date = '2026-11-27' if i < 12 else '2026-11-28'
            field = list(range(1, 7))
            train.append(_record(f'nar-{date}-test-{i:02d}', date,
                                 field, winner=3, strong=3))
        # A record ON the target date, with a winner: walk-forward
        # hygiene forbids it from the training set.
        train.append(_record('nar-2026-11-29-test-99', '2026-11-29',
                             list(range(1, 7)), winner=3, strong=3))
        with open(os.path.join(self.base, 'dataset.json'), 'w') as f:
            json.dump(train, f)

    def _write_day(self, records, date='2026-11-29'):
        with open(os.path.join(self.base, date + '.json'), 'w') as f:
            json.dump(records, f)

    def test_feature_contract(self):
        X, names = lane.build_features(
            _record('x', '2026-11-29', [1, 2, 3], strong=1))
        self.assertEqual(len(names), 46)
        self.assertEqual(len(X[1]), 46)
        banned = ('odds', 'pop', 'v5', 'market')
        hits = [n for n in names
                if any(b in n.lower() for b in banned)]
        self.assertEqual(hits, [])
        for dropped in lane.NAR_DROP:
            self.assertFalse(any(n.startswith(dropped)
                                 for n in names))

    def test_pct_rank(self):
        out = lane.pct_rank({1: 10.0, 2: 20.0, 3: None, 4: 20.0})
        self.assertNotIn(3, out)
        self.assertAlmostEqual(out[1], 0.5 / 3)
        self.assertAlmostEqual(out[2], 2.0 / 3)

    def test_gate(self):
        rec = _record('x', '2026-11-29', list(range(1, 11)), strong=1)
        passed, cov = lane.race_gate(rec)
        self.assertTrue(passed)
        self.assertEqual(cov['press_all'], 1.0)
        rec2 = _record('x', '2026-11-29', list(range(1, 11)),
                       strong=1, blank_core=True)
        passed2, cov2 = lane.race_gate(rec2)
        self.assertFalse(passed2)
        self.assertEqual(cov2['press_all'], 0.0)

    def test_applied_and_walk_forward(self):
        rid = 'nar-2026-11-29-テスト-01'
        self._write_day([_record(rid, '2026-11-29',
                                 list(range(1, 7)), strong=3)])
        res = lane.predict_race(
            '2026-11-29', rid, {n: f'馬{n}' for n in range(1, 7)},
            base=self.base)
        self.assertEqual(res['status'], 'applied')
        self.assertAlmostEqual(sum(res['probs'].values()), 1.0,
                               places=9)
        top = max(res['probs'], key=lambda n: res['probs'][n])
        self.assertEqual(top, 3)
        self.assertEqual(res['train_races'], 24)
        self.assertNotIn('2026-11-29', res['train_dates'])

    def test_fallback_on_gate_failure(self):
        rid = 'nar-2026-11-29-テスト-02'
        self._write_day([_record(rid, '2026-11-29',
                                 list(range(1, 7)), strong=3,
                                 blank_core=True)])
        res = lane.predict_race(
            '2026-11-29', rid, {n: f'馬{n}' for n in range(1, 7)},
            base=self.base)
        self.assertEqual(res['status'], 'fallback')
        self.assertEqual(res['reason'], 'materials-gate')
        self.assertEqual(res['coverage']['press_all'], 0.0)

    def test_fallback_on_missing_record(self):
        self._write_day([])
        res = lane.predict_race(
            '2026-11-29', 'nar-2026-11-29-テスト-03',
            {1: '馬1'}, base=self.base)
        self.assertEqual(res['status'], 'fallback')
        self.assertEqual(res['reason'], 'no-materials-record')

    def test_blocked_names_unevaluated_runner(self):
        rid = 'nar-2026-11-29-テスト-04'
        self._write_day([_record(rid, '2026-11-29',
                                 list(range(1, 7)), strong=3)])
        field = {n: f'馬{n}' for n in range(1, 8)}
        res = lane.predict_race('2026-11-29', rid, field,
                                base=self.base)
        self.assertEqual(res['status'], 'blocked')
        self.assertEqual(res['unevaluated'],
                         [{'number': 7, 'name': '馬7'}])

    def test_unavailable_without_day_file(self):
        res = lane.predict_race('2026-12-01',
                                'nar-2026-12-01-テスト-01',
                                {1: '馬1'}, base=self.base)
        self.assertEqual(res['status'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
