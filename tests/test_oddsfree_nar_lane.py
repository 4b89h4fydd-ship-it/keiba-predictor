"""Unit tests for the odds-free NAR lane (oddsfree-nar-v2).

The lane (arvexq/prediction/oddsfree_nar.py) replaces the NAR
probability vector with a materials-only logistic regression when
the saved materials pass the per-race completeness gate. These
tests pin, on synthetic records:

* the feature contract (46 columns, no odds-derived names — the
  source measurement's banned-name audit),
* the gate (core-signal coverage per race),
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
        # 44 + jock_wr pct/miss for proven debutants (主因B, 2026-12-03),
        # minus form_dev / grade pct/miss (no NAR source, 2026-12-10),
        # plus prev_fin pct/miss (last-start finish, 2026-12-10)
        self.assertEqual(len(names), 44)
        self.assertEqual(len(X[1]), 44)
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


# --- Publish hook: the no-fallback contract ---------------------
# Since 2026-11-30 (user order) the publish lane issues a NAR race
# ONLY when the materials lane applies. The fixtures below drive
# build_publish_detail with the upstream forecast machinery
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
_PUB_RID = 'nar-2026-12-05-高知-12'
_PUB_NOW = datetime(2026, 12, 5, 18, 0, tzinfo=_JST)
_PUB_NAMES = {n: f'馬{n}' for n in range(1, 7)}
_PUB_ODDS = {1: 2.0, 2: 3.5, 3: 5.0, 4: 8.0, 5: 15.0, 6: 30.0}


def _pub_race(segment=Segment.NAR, date=_PUB_DATE, rid=_PUB_RID):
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
        race_id=rid, date=date, circuit=obs('地方', 'test'),
        track='高知', race_number=obs(12, 'test'),
        title=obs('テストS', 'test'),
        start_time=obs('20:50', 'test'),
        distance=obs(1600, 'test'), surface=obs('ダート', 'test'),
        weather=missing, condition=missing, updated_at=missing,
        segment=segment, source='test', runners=tuple(runners))


def _pub_forecast():
    runners = tuple(
        RunnerForecast(
            number=n, name=_PUB_NAMES[n], ability_score=1500.0,
            strength=1.0 / 6, pace_adjustment=0.0, pace_reasons=(),
            p_win=1.0 / 6, p_top2=1.0 / 3, p_top3=0.5, mark='',
            status='ok')
        for n in range(1, 7))
    return RaceForecast(_PUB_RID, 3.0, 'calibrated', runners, 'ok')


def _pub_detail(date=_PUB_DATE, rid=_PUB_RID):
    horses = [{'horseNumber': n, 'name': _PUB_NAMES[n],
               'winOdds': _PUB_ODDS[n]} for n in range(1, 7)]
    return {'id': rid, 'date': date,
            'scheduledStartTime': '20:50', 'title': 'テストS',
            'circuit': '地方', 'track': '高知', 'horses': horses}


def _pub_build(predict, race=None, detail=None, now=None):
    race = _pub_race() if race is None else race
    detail = _pub_detail() if detail is None else detail
    now = _PUB_NOW if now is None else now
    forecast = _pub_forecast()
    extras = {race.race_id: {'segment': 'nar',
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
            'arvexq.prediction.oddsfree_nar.predict_race',
            side_effect=predict))
    else:
        patches.append(patch(
            'arvexq.prediction.oddsfree_nar.predict_race',
            return_value=predict))
    for p in patches:
        p.start()
    try:
        return build_publish_detail(
            detail, {'race_id': race.race_id, 'id': race.race_id},
            now)
    finally:
        for p in reversed(patches):
            p.stop()


class OddsFreeNarPublishGateTest(unittest.TestCase):
    def test_gate_failure_is_not_published(self):
        new, reason = _pub_build({
            'status': 'fallback', 'version': lane.LANE_VERSION,
            'reason': 'materials-gate',
            'coverage': {'press_all': 0.0, 'nk_avg5': 1.0,
                         'pace_c3_pct': 1.0}})
        self.assertIsNone(new)
        self.assertIn('oddsfree-nar: not publishing', reason)
        self.assertIn('materials-gate', reason)
        self.assertIn('press_all=0.0', reason)

    def test_missing_record_is_not_published(self):
        new, reason = _pub_build({
            'status': 'fallback', 'version': lane.LANE_VERSION,
            'reason': 'no-materials-record', 'coverage': None})
        self.assertIsNone(new)
        self.assertIn('oddsfree-nar: not publishing', reason)
        self.assertIn('no-materials-record', reason)

    def test_unavailable_is_not_published(self):
        new, reason = _pub_build({
            'status': 'unavailable', 'version': lane.LANE_VERSION})
        self.assertIsNone(new)
        self.assertIn('oddsfree-nar: not publishing', reason)
        self.assertIn('no materials records file', reason)

    def test_lane_error_is_not_published(self):
        new, reason = _pub_build(RuntimeError('boom'))
        self.assertIsNone(new)
        self.assertIn('oddsfree-nar: not publishing', reason)
        self.assertIn('RuntimeError', reason)

    def test_applied_publishes_with_stamp(self):
        new, receipt = _pub_build({
            'status': 'applied', 'version': lane.LANE_VERSION,
            'probs': {1: 0.30, 2: 0.25, 3: 0.20, 4: 0.12,
                      5: 0.08, 6: 0.05},
            'coverage': {'press_all': 1.0, 'nk_avg5': 1.0,
                         'pace_c3_pct': 1.0},
            'temperature': 1.1, 'train_races': 210,
            'train_dates': ['2026-11-29']})
        self.assertIsNotNone(new, receipt)
        stamp = new['preparedMeta']['rewritePublish']['oddsfreeNar']
        self.assertTrue(stamp['applied'])
        self.assertEqual(stamp['coverage']['press_all'], 1.0)
        self.assertNotIn('fallbackReason', stamp)
        marks = {m['horseNumber']: m['mark']
                 for m in new['predictionMarks']}
        self.assertEqual(marks[1], '◎')


if __name__ == '__main__':
    unittest.main()


# --- Old-route removal (2026-11-30) ------------------------------
# The clean-forecast composition (netkeiba forecast odds as the
# base + market blend + popularity-band calibration, reached via
# the v9b post-processing and the nk foundation) is deleted from
# the publish build: the materials lane is the only route that
# can set a NAR race's probabilities, and its publications carry
# none of the retired stamps.


class OldRouteRemovalNarTest(unittest.TestCase):
    def _applied(self):
        return _pub_build({
            'status': 'applied', 'version': lane.LANE_VERSION,
            'probs': {1: 0.30, 2: 0.25, 3: 0.20, 4: 0.12,
                      5: 0.08, 6: 0.05},
            'coverage': {'press_all': 1.0, 'nk_avg5': 1.0,
                         'pace_c3_pct': 1.0},
            'temperature': 1.1, 'train_races': 210,
            'train_dates': ['2026-11-29']})

    def test_applied_publication_carries_no_old_method_stamps(self):
        new, receipt = self._applied()
        self.assertIsNotNone(new, receipt)
        marker = new['preparedMeta']['rewritePublish']
        self.assertTrue(marker['oddsfreeNar']['applied'])
        for key in ('cleanForecast', 'nkMaterials', 'overrideGuard',
                    'v9bPassthrough', 'postProcessing', 'temperature',
                    'blendApplied'):
            self.assertNotIn(key, marker)
        self.assertEqual(
            new['prediction']['methodologyStatus'],
            'rewrite-engine-probability-uncalibrated')
        self.assertEqual(
            new['prediction']['calibrationMethod'],
            'none-probabilities-uncalibrated')

    def test_pre_cutover_nar_race_is_not_published(self):
        # Before the lane's cutover no materials lane exists for
        # the segment, and the retired routes are deleted: the
        # race is not published on any vector.
        race = _pub_race(date='2026-11-29',
                         rid='nar-2026-11-29-高知-12')
        detail = _pub_detail(date='2026-11-29',
                             rid='nar-2026-11-29-高知-12')
        now = datetime(2026, 11, 29, 18, 0, tzinfo=_JST)
        new, reason = _pub_build(
            {'status': 'applied', 'version': lane.LANE_VERSION,
             'probs': {n: 1.0 / 6 for n in range(1, 7)}},
            race=race, detail=detail, now=now)
        self.assertIsNone(new)
        self.assertIn('oddsfree-nar: not publishing', reason)
        self.assertIn('no other forecast route remains', reason)


class ServingDropTest(unittest.TestCase):
    def test_low_coverage_signal_is_dropped_for_the_date(self):
        recs = {'r1': {'field': [1, 2, 3, 4],
                       'signals': {str(n): {'press_all': 1.0, 'nk_avg5': 50,
                                            'course_jockey': (0.2 if n == 1 else None)}
                                   for n in (1, 2, 3, 4)}}}
        drop = lane.serving_drop(recs)
        self.assertIn('course_jockey', drop)  # 25% < 30%
        self.assertNotIn('press_all', drop)
        self.assertNotIn('nk_avg5', drop)
        X, names = lane.build_features(
            {'signals': recs['r1']['signals'], 'field': [1, 2, 3, 4], 'feat': {}},
            drop)
        self.assertNotIn('course_jockey_pct', names)
        self.assertEqual(len(X[1]), len(names))

    def test_no_day_records_drops_nothing(self):
        self.assertEqual(lane.serving_drop(None), ())
