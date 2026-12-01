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
* the four lane outcomes: applied / fallback (gate, missing
  record) / blocked (a published runner the materials record
  does not cover, named) / unavailable (no records file for
  the date),
* the publish hook's no-fallback contract (2026-11-30, user
  order): a fallback or unavailable outcome — and a lane
  error — means the race is NOT published at all (the build
  returns no detail; the gate reason and coverage are the
  run's SKIP record), never issued on the incumbent lane,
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
        self.assertEqual(len(names), 14)
        banned = ('odds', 'pop', 'v5', 'market')
        self.assertEqual([x for x in names
                          if any(b in x.lower() for b in banned)], [])
        # The measured JRA drops stay dropped.
        for dropped in ('nk_avg5', 'form_dev', 'grade', 'maria', 'baba',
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


# --- Publish hook: the no-fallback contract ---------------------
# Since 2026-11-30 (user order) the publish lane issues a JRA flat
# race ONLY when the materials lane applies. The fixtures below
# drive build_publish_detail with the upstream forecast machinery
# stubbed at the same seams the debut-lane publish tests use, and
# the lane's predict_race stubbed at the module the publish hook
# imports it from.

from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from rewrite.analysis.forecast import RaceForecast, RunnerForecast
from rewrite.data.normalize import Obs, RaceRecord, RunnerRecord, obs
from rewrite.safety.contracts import Segment
from scripts.arvexq_rewrite_publish import build_publish_detail

_JST = ZoneInfo('Asia/Tokyo')
_PUB_DATE = '2026-12-05'
_PUB_RID = 'jra-2026-12-05-東京-04'
_PUB_NOW = datetime(2026, 12, 5, 9, 0, tzinfo=_JST)
_PUB_NAMES = {n: f'馬{n}' for n in range(1, 7)}
_PUB_ODDS = {1: 2.0, 2: 3.5, 3: 5.0, 4: 8.0, 5: 15.0, 6: 30.0}


def _pub_race(segment=Segment.JRA_FLAT):
    missing = Obs(None, 'test', 'not_captured')
    runners = []
    for number in range(1, 7):
        runners.append(RunnerRecord(
            number=number, horse_id=missing,
            name=obs(_PUB_NAMES[number], 'test'),
            frame_number=missing, age=missing, sex=missing,
            jockey=missing, trainer=missing, carried_weight=missing,
            body_weight=missing, body_weight_change=missing,
            win_odds=obs(_PUB_ODDS[number], 'test'),
            scratched=False, past_runs=()))
    return RaceRecord(
        race_id=_PUB_RID, date=_PUB_DATE, circuit=obs('中央', 'test'),
        track='東京', race_number=obs(4, 'test'),
        title=obs('テストS', 'test'),
        start_time=obs('11:20', 'test'),
        distance=obs(1600, 'test'), surface=obs('芝', 'test'),
        weather=missing, condition=missing, updated_at=missing,
        segment=segment, source='test',
        runners=tuple(runners))


def _pub_forecast():
    runners = tuple(
        RunnerForecast(
            number=n, name=_PUB_NAMES[n], ability_score=1500.0,
            strength=1.0 / 6, pace_adjustment=0.0, pace_reasons=(),
            p_win=1.0 / 6, p_top2=1.0 / 3, p_top3=0.5, mark='',
            status='ok')
        for n in range(1, 7))
    return RaceForecast(_PUB_RID, 3.0, 'calibrated', runners, 'ok')


def _pub_detail():
    horses = [{'horseNumber': n, 'name': _PUB_NAMES[n],
               'winOdds': _PUB_ODDS[n]} for n in range(1, 7)]
    return {'id': _PUB_RID, 'date': _PUB_DATE,
            'scheduledStartTime': '11:20', 'title': 'テストS',
            'circuit': '中央', 'track': '東京', 'horses': horses}


def _pub_build(predict, race=None):
    race = _pub_race() if race is None else race
    forecast = _pub_forecast()
    extras = {_PUB_RID: {'segment': 'jra_flat',
                         'extras': {str(n): {'elo': 1500.0,
                                             'spd2': 100.0}
                                    for n in range(1, 7)}}}
    patches = [
        patch('scripts.arvexq_rewrite_publish.normalize_race',
              return_value=race),
        patch('scripts.arvexq_rewrite_publish._load_v8_extras',
              return_value=extras),
        patch('scripts.arvexq_rewrite_publish.forecast_race_v8',
              return_value=forecast),
    ]
    if isinstance(predict, Exception):
        patches.append(patch(
            'arvexq.prediction.oddsfree_jra.predict_race',
            side_effect=predict))
    else:
        patches.append(patch(
            'arvexq.prediction.oddsfree_jra.predict_race',
            return_value=predict))
    for p in patches:
        p.start()
    try:
        return build_publish_detail(
            _pub_detail(), {'race_id': _PUB_RID, 'id': _PUB_RID},
            _PUB_NOW)
    finally:
        for p in reversed(patches):
            p.stop()


class OddsFreeJraPublishGateTest(unittest.TestCase):
    def test_gate_failure_is_not_published(self):
        new, reason = _pub_build({
            'status': 'fallback', 'version': lane.LANE_VERSION,
            'reason': 'materials-gate',
            'coverage': {'press_all': 1.0, 'pace_start_pct': 0.0,
                         'pace_c3_pct': 1.0}})
        self.assertIsNone(new)
        self.assertIn('oddsfree-jra: not publishing', reason)
        self.assertIn('materials-gate', reason)
        self.assertIn('pace_start_pct=0.0', reason)

    def test_missing_record_is_not_published(self):
        new, reason = _pub_build({
            'status': 'fallback', 'version': lane.LANE_VERSION,
            'reason': 'no-materials-record', 'coverage': None})
        self.assertIsNone(new)
        self.assertIn('oddsfree-jra: not publishing', reason)
        self.assertIn('no-materials-record', reason)

    def test_unavailable_is_not_published(self):
        new, reason = _pub_build({
            'status': 'unavailable', 'version': lane.LANE_VERSION})
        self.assertIsNone(new)
        self.assertIn('oddsfree-jra: not publishing', reason)
        self.assertIn('no materials records file', reason)

    def test_lane_error_is_not_published(self):
        new, reason = _pub_build(RuntimeError('boom'))
        self.assertIsNone(new)
        self.assertIn('oddsfree-jra: not publishing', reason)
        self.assertIn('RuntimeError', reason)

    def test_applied_publishes_with_stamp(self):
        new, receipt = _pub_build({
            'status': 'applied', 'version': lane.LANE_VERSION,
            'probs': {1: 0.30, 2: 0.25, 3: 0.20, 4: 0.12,
                      5: 0.08, 6: 0.05},
            'coverage': {'press_all': 1.0, 'pace_start_pct': 1.0,
                         'pace_c3_pct': 1.0},
            'temperature': 1.1, 'train_races': 111,
            'train_dates': ['2026-11-26']})
        self.assertIsNotNone(new, receipt)
        stamp = new['preparedMeta']['rewritePublish']['oddsfreeJra']
        self.assertTrue(stamp['applied'])
        self.assertEqual(stamp['coverage']['press_all'], 1.0)
        self.assertNotIn('fallbackReason', stamp)
        marks = {m['horseNumber']: m['mark']
                 for m in new['predictionMarks']}
        self.assertEqual(marks[1], '◎')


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


# --- Old-route removal (2026-11-30) ------------------------------
# The clean-forecast composition is deleted from the publish
# build (see the NAR twin's note): a JRA flat publication carries
# none of the retired stamps, and a jumps race — which the
# retired path used to issue on a v1 vector — is not published
# at all, matching the standing exclusion.


class OldRouteRemovalJraTest(unittest.TestCase):
    def test_applied_publication_carries_no_old_method_stamps(self):
        new, receipt = _pub_build({
            'status': 'applied', 'version': lane.LANE_VERSION,
            'probs': {1: 0.30, 2: 0.25, 3: 0.20, 4: 0.12,
                      5: 0.08, 6: 0.05},
            'coverage': {'press_all': 1.0, 'pace_start_pct': 1.0,
                         'pace_c3_pct': 1.0},
            'temperature': 1.1, 'train_races': 111,
            'train_dates': ['2026-11-26']})
        self.assertIsNotNone(new, receipt)
        marker = new['preparedMeta']['rewritePublish']
        self.assertTrue(marker['oddsfreeJra']['applied'])
        for key in ('cleanForecast', 'nkMaterials', 'overrideGuard',
                    'v9bPassthrough', 'postProcessing', 'temperature',
                    'blendApplied'):
            self.assertNotIn(key, marker)

    def test_jumps_race_is_not_published(self):
        new, reason = _pub_build(
            {'status': 'applied', 'version': lane.LANE_VERSION,
             'probs': {n: 1.0 / 6 for n in range(1, 7)}},
            race=_pub_race(segment=Segment.JUMPS))
        self.assertIsNone(new)
        self.assertIn('jumps races are not published', reason)
