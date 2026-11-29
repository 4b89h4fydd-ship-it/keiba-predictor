"""Unit tests for the odds-free JRA lane (oddsfree-jra-v2).

The lane (arvexq/prediction/oddsfree_jra.py) replaces the JRA flat
probability vector with a materials-only logistic regression when
the saved materials pass the per-race completeness gate. These
tests pin, on synthetic records:

* the feature contract (16 columns — the v2 JRA kept signals only,
  no odds-derived names: the source measurement's banned-name
  audit),
* the gate (core-signal coverage per race, including the
  pace_start_pct axis),
* the four lane outcomes the publish hook acts on: applied /
  fallback (gate, missing record) / blocked (a published runner
  the materials record does not cover, named) / unavailable
  (no records file for the date — the lane is not armed),
* walk-forward hygiene: the target date's own records never enter
  the training set,
* the shipped training accumulation: the 2026-11-21..26 fold the
  adoption measurement stood on is exactly what a 2026-11-28 model
  trains on.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from arvexq.prediction import oddsfree_jra as lane


def _record(race_id, date, field, winner=None, strong=None,
            blank_core=None):
    signals = {}
    for n in field:
        s = {k: None for k in lane.SIGNALS}
        s['press_all'] = 30 if n == strong else n
        s['press_cp'] = 5 if n == strong else 0
        s['pace_start_pct'] = 0.3
        s['pace_c3_pct'] = 0.4
        s['course_jockey'] = 0.10 + 0.01 * n
        s['course_trainer'] = 0.08
        if blank_core is not None:
            s[blank_core] = None
        signals[str(n)] = s
    rec = {'race_id': race_id, 'date': date, 'segment': 'jra',
           'field': list(field), 'signals': signals, 'feat': {}}
    if winner is not None:
        rec['winner'] = winner
    return rec


class OddsFreeJraLaneTest(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix='oddsfree-jra-test-')
        train = []
        for d in range(20, 27):
            date = f'2026-11-{d:02d}'
            for r in range(1, 5):
                field = list(range(1, 9))
                train.append(_record(
                    f'jra-{date}-東京-{r:02d}', date, field,
                    winner=field[r % len(field)],
                    strong=field[r % len(field)]))
        json.dump(train, open(os.path.join(
            self.base, 'dataset.json'), 'w'), ensure_ascii=False)
        self.date = '2026-11-30'
        self.rid = f'jra-{self.date}-東京-01'
        day = [_record(self.rid, self.date, list(range(1, 9)),
                       strong=3)]
        json.dump(day, open(os.path.join(
            self.base, self.date + '.json'), 'w'), ensure_ascii=False)

    def test_feature_contract(self):
        names = lane.feature_names()
        kept = [k for k in lane.SIGNALS if k not in lane.JRA_DROP]
        expect = [x for k in kept
                  for x in (k + '_pct', k + '_miss')]
        self.assertEqual(names, expect)
        self.assertEqual(len(names), 16)
        banned = ('odds', 'pop', 'v5', 'market')
        self.assertEqual([x for x in names
                          if any(b in x.lower() for b in banned)], [])
        # The measured JRA drops stay dropped.
        for dropped in ('nk_avg5', 'form_dev', 'grade', 'maria',
                        'pace_c4_pct'):
            self.assertNotIn(dropped + '_pct', names)

    def test_pct_rank_and_missing_pattern(self):
        self.assertEqual(lane.pct_rank({1: 10.0, 2: 20.0, 3: None}),
                         {1: 0.25, 2: 0.75})
        race = _record('jra-2026-11-30-東京-02', self.date, [1, 2],
                       blank_core='press_all')
        X, _ = lane.build_features(race)
        # press_all missing for both -> neutral pct + miss flag set.
        idx = lane.feature_names().index('press_all_pct')
        self.assertEqual(X[1][idx], 0.5)
        self.assertEqual(X[1][idx + 1], 1.0)

    def test_gate_axes(self):
        ok = _record('x', self.date, list(range(1, 11)))
        passed, cov = lane.race_gate(ok)
        self.assertTrue(passed)
        self.assertEqual(cov, {'press_all': 1.0, 'pace_start_pct': 1.0,
                               'pace_c3_pct': 1.0})
        # The 2026-11-29 Tokyo failure shape: no start positions at
        # all -> the race must NOT be issued from this lane.
        bad = _record('x', self.date, list(range(1, 11)),
                      blank_core='pace_start_pct')
        passed, cov = lane.race_gate(bad)
        self.assertFalse(passed)
        self.assertEqual(cov['pace_start_pct'], 0.0)

    def test_applied(self):
        out = lane.predict_race(
            self.date, self.rid,
            {n: f'馬{n}' for n in range(1, 9)}, base=self.base)
        self.assertEqual(out['status'], 'applied')
        self.assertEqual(out['version'], lane.LANE_VERSION)
        self.assertAlmostEqual(sum(out['probs'].values()), 1.0,
                               places=9)
        # The synthetic strong horse (press top) is the favourite.
        self.assertEqual(max(out['probs'], key=out['probs'].get), 3)
        self.assertEqual(out['train_races'], 28)

    def test_fallback_when_gate_fails(self):
        day = [_record(self.rid, self.date, list(range(1, 9)),
                       blank_core='pace_c3_pct')]
        json.dump(day, open(os.path.join(
            self.base, self.date + '.json'), 'w'), ensure_ascii=False)
        out = lane.predict_race(
            self.date, self.rid,
            {n: f'馬{n}' for n in range(1, 9)}, base=self.base)
        self.assertEqual(out['status'], 'fallback')
        self.assertEqual(out['reason'], 'materials-gate')
        self.assertEqual(out['coverage']['pace_c3_pct'], 0.0)

    def test_fallback_when_no_record(self):
        out = lane.predict_race(
            self.date, 'jra-2026-11-30-京都-99',
            {n: f'馬{n}' for n in range(1, 9)}, base=self.base)
        self.assertEqual(out['status'], 'fallback')
        self.assertEqual(out['reason'], 'no-materials-record')

    def test_blocked_names_the_uncovered_runner(self):
        field = {n: f'馬{n}' for n in range(1, 10)}  # 9 not in record
        out = lane.predict_race(self.date, self.rid, field,
                                base=self.base)
        self.assertEqual(out['status'], 'blocked')
        self.assertEqual(out['unevaluated'],
                         [{'number': 9, 'name': '馬9'}])

    def test_unavailable_without_day_file(self):
        out = lane.predict_race(
            '2026-12-01', 'jra-2026-12-01-東京-01',
            {1: '馬1'}, base=self.base)
        self.assertEqual(out['status'], 'unavailable')

    def test_walk_forward_hygiene(self):
        model = lane.day_model(self.date, base=self.base)
        self.assertIsNotNone(model)
        self.assertTrue(all(d < self.date for d in model.train_dates))
        self.assertEqual(model.train_races, 28)


class ShippedAccumulationTest(unittest.TestCase):
    def test_shipped_dataset_fold(self):
        base = lane.data_dir()
        path = os.path.join(base, 'dataset.json')
        self.assertTrue(os.path.exists(path))
        records = json.load(open(path))
        self.assertTrue(all(r['segment'] == 'jra' for r in records))
        self.assertTrue(all(r['winner'] is not None for r in records))
        # The adoption fold: a 2026-11-28 model trains on exactly
        # the 68 races of 2026-11-21..23 the re-measurement used.
        model = lane.day_model('2026-11-28', base=base)
        self.assertIsNotNone(model)
        self.assertEqual(model.train_races, 68)
        self.assertEqual(model.train_dates,
                         ['2026-11-21', '2026-11-22', '2026-11-23'])
        # By the cutover date the whole accumulation is available.
        model = lane.day_model(lane.CUTOVER_DATE, base=base)
        self.assertIsNotNone(model)
        self.assertEqual(model.train_races, 111)


if __name__ == '__main__':
    unittest.main()
