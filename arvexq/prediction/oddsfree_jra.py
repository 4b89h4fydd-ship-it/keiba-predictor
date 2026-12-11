"""Odds-free JRA lane (oddsfree-jra-v2): the materials-only forecast.

Adopted 2026-11-29 by user order ("材料だけ方式を採用"), effective from
the 2026-11-30 issuance. For JRA flat races whose saved netkeiba
materials pass the completeness gate, the win probabilities come from
a logistic regression over within-race percentiles of the saved
material signals ONLY — no odds, no popularity, no forecast odds, no
incumbent-lane probabilities anywhere in the features (the feature
audit in the source measurements hit zero banned names).

Provenance: this is the oddsfree-model-v2 JRA configuration
(~/workspace/.scratch/oddsfree-model-v2) re-measured on the recovered
materials (~/workspace/.scratch/oddsfree-jra-remeasure): newspaper
marks (press_all / press_cp) at the center, pace percentiles and the
course person win rates (course_jockey / course_trainer, recovered
2026-11-29 by the normalised name join) kept; the whole time-index
group, form_dev, the data-analysis grade class, maria, best_time,
siblings_wr and pace_c4_pct dropped as measured noise. On the
measured fold (train 2026-11-21..26 -> eval 11-27..29, 43 JRA races)
it scored logloss 1.991, top-1 rate 0.302, winner capture 0.884,
upset capture 6/7 and top-1 win ROI 1.070 — level or better than the
incumbent v5 lane on every "does it hit" metric (top-1 rate, capture,
upset capture, ROI); only probability sharpness (logloss) trails,
because the day-of information odds aggregate is not in any saved
material. The user adopted it on those metrics.

Daily shape (walk-forward, exactly as measured):
  * training = every accumulated JRA record dated BEFORE the target
    date (rewrite/data/oddsfree_jra/dataset.json), refit each
    morning;
  * temperature calibration is fitted on the training side only;
  * the target date's race records (signals built pre-off from the
    saved materials by scripts/arvexq_oddsfree_jra_build.py into
    rewrite/data/oddsfree_jra/<date>.json) are scored with that
    model.

Per-race gate: for each core signal the model actually relies on
(GATE_CORE — the v2 completeness axes for JRA, all of which are
model inputs), at least GATE_THRESHOLD of the field must carry a
value. A race that fails the gate keeps the incumbent forecast
(fallback) and the publish lane stamps that fact into the pack. A
runner in the published field that the materials record does not
cover at all gets NO probability from this lane: the lane reports
it as blocked, by number and name, and the publish lane stops that
race's issuance instead of publishing a partial field.

Scope: JRA flat races only (segment "jra_flat" in the publish
lane). Debut races keep their dedicated lane and jumps races stay
excluded, exactly as before this lane existed.
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
from sklearn.linear_model import LogisticRegression

LANE_VERSION = "oddsfree-jra-v2"
#: First issuance date on this lane (user decision, 2026-11-29).
CUTOVER_DATE = "2026-11-30"

#: All material signals in the source model's fixed order
#: (oddsfree-model run_model.SIGNALS).
SIGNALS = ['nk_recent5', 'nk_avg5', 'nk_best', 'nk_dist', 'nk_course',
           'maria', 'baba', 'press_all', 'press_cp', 'pace_start_pct',
           'pace_c3_pct', 'pace_c4_pct', 'stretch', 'form_dev',
           'best_time', 'siblings_wr', 'course_jockey', 'course_trainer',
           'ha_overall', 'ha_sections', 'grade',
           # keibabook materials (2026-12-11, user order): the
           # kb_forward collection's training marks / arrow /
           # stable talk / reporter marks / CPU rating, attached
           # by the builders as candidates (in JRA_DROP below) —
           # recorded and accumulated, never model inputs until
           # a validation adopts them.
           'kb_train_mark', 'kb_arrow', 'kb_danwa', 'kb_press',
           'kb_cpu_rating']
#: Signals the v2 JRA model drops (measured noise on the JRA fold):
#: the whole time-index group, form_dev, the data-analysis grade
#: class (grade / ha_overall / ha_sections), maria, best_time,
#: siblings_wr and pace_c4_pct (oddsfree-model-v2 run_v2.JRA_DROP).
JRA_DROP = ('nk_recent5', 'nk_avg5', 'nk_best', 'nk_dist', 'nk_course',
            'form_dev', 'grade', 'ha_overall', 'ha_sections', 'maria',
            'baba',
            'best_time', 'siblings_wr', 'pace_c4_pct',
            # keibabook candidates (2026-12-11): recorded only.
            'kb_train_mark', 'kb_arrow', 'kb_danwa', 'kb_press',
            'kb_cpu_rating')
#: Gate axes: the v2 completeness axes for JRA (run_v2.COMPLETE_CORE
#: ['jra']). All three are model inputs, so the gate judges exactly
#: the materials the model stands on — nothing it does not use.
GATE_CORE = ['press_all', 'pace_start_pct', 'pace_c3_pct']
GATE_THRESHOLD = 0.90
MIN_TRAIN_RACES = 20

_REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DATA_DIR = os.path.join(_REPO_ROOT, 'rewrite', 'data',
                                'oddsfree_jra')


def data_dir() -> str:
    return os.environ.get('ARVEXQ_ODDSFREE_JRA_DIR') or DEFAULT_DATA_DIR


# ---------------------------------------------------------------------
# Feature construction — ported verbatim in behaviour from
# oddsfree-model/work/run_model.py (pct_rank) and
# oddsfree-model-v2/work/run_v2.py (build_features2, JRA branch with
# JRA_DROP, no duplicated signals).
# ---------------------------------------------------------------------

def pct_rank(vals):
    """vals {n: float|None} -> {n: percentile in (0,1]}, avg ties."""
    present = {n: v for n, v in vals.items() if v is not None}
    if not present:
        return {}
    total = len(present)
    out = {}
    for n, v in present.items():
        less = sum(1 for u in present.values() if u < v)
        eq = sum(1 for u in present.values() if u == v)
        out[n] = (less + 0.5 * eq) / total
    return out


def race_signal_values(race, k):
    """{horse_number: value} for one signal over the race's field,
    with one coverage repair applied identically to training and
    serving records (material coverage survey, 2026-12-10):

    * press_cp — the CP予想 column marks only the few horses it
      picks, so an unmarked runner was stored as missing (about 37%
      of NAR runners carried a value). When the race carries a CP
      mark for any runner, an unmarked runner is 0 (no mark), the
      same rule press_all already follows.

    nk_avg5 is left as collected: the page leaves it blank for about
    one runner in six (12/02 on), but it is the rounded mean of the
    last five figures, which nk_recent5 already carries. Filling it
    from nk_recent5 was tried (walk-forward 12/02-12/07, 186 NAR
    races: log loss 1.7538 -> 1.7552, ◎ hit 39.2% -> 38.7%) and
    dropped; press_cp alone: 1.7538 -> 1.7541, ◎ unchanged.
    """
    sig = race.get('signals') or {}
    field = race['field']
    vals = {n: (sig.get(str(n)) or {}).get(k) for n in field}
    if k == 'press_cp':
        if any(v is not None for v in vals.values()):
            vals = {n: (0.0 if v is None else v) for n, v in vals.items()}
    return vals


def build_features(race, extra_drop=()):
    """{horse_number: [features]}, feature names — JRA v2 config."""
    sig = race['signals']
    field = race['field']
    kept = [k for k in SIGNALS if k not in JRA_DROP and k not in extra_drop]
    pcts = {k: pct_rank(race_signal_values(race, k)) for k in kept}
    names = []
    for k in kept:
        names += [k + '_pct', k + '_miss']
    X = {}
    for n in field:
        row = []
        for k in kept:
            v = pcts[k].get(n)
            row += [v if v is not None else 0.5,
                    0.0 if v is not None else 1.0]
        X[n] = row
    return X, names


def feature_names():
    return build_features({'signals': {}, 'field': [1]})[1]


# ---------------------------------------------------------------------
# Model — ported from oddsfree-model-v2 train_predict2 (LR branch):
# standardize, LogisticRegression(C=1.0, lbfgs), temperature fitted on
# the training side only, within-race softmax.
# ---------------------------------------------------------------------

def _softmax_probs(scores_by_race, T):
    out = {}
    for rid, sc in scores_by_race.items():
        z = {n: s / T for n, s in sc.items()}
        m = max(z.values())
        ex = {n: math.exp(v - m) for n, v in z.items()}
        tot = sum(ex.values())
        out[rid] = {str(n): v / tot for n, v in ex.items()}
    return out


def _fit_temperature(scores_by_race, races):
    win = {r['race_id']: r['winner'] for r in races}
    best_T, best_ll = 1.0, 1e18
    for T in [0.3 + 0.05 * i for i in range(51)]:
        probs = _softmax_probs(scores_by_race, T)
        ll = -np.mean([math.log(max(probs[r][str(win[r])], 1e-12))
                       for r in probs])
        if ll < best_ll:
            best_ll, best_T = ll, T
    return best_T


class DayModel:
    """The model for one target date: trained on all accumulated
    JRA records dated before it."""

    def __init__(self, date, train_races, extra_drop=()):
        self.extra_drop = tuple(extra_drop)
        self.date = date
        self.train_races = len(train_races)
        self.train_dates = sorted({r['date'] for r in train_races})
        Xs, ys = [], []
        for r in train_races:
            X, _ = build_features(r, self.extra_drop)
            for n in r['field']:
                Xs.append(X[n])
                ys.append(1 if n == r['winner'] else 0)
        Xtr = np.array(Xs)
        self.mu = Xtr.mean(axis=0)
        self.sd = Xtr.std(axis=0)
        self.sd[self.sd == 0] = 1.0
        self.clf = LogisticRegression(C=1.0, max_iter=2000,
                                      solver='lbfgs')
        self.clf.fit((Xtr - self.mu) / self.sd, np.array(ys))

        def score(races):
            out = {}
            for r in races:
                X, _ = build_features(r, self.extra_drop)
                arr = np.array([X[n] for n in r['field']])
                s = self.clf.decision_function((arr - self.mu) / self.sd)
                out[r['race_id']] = {n: float(v) for n, v in
                                     zip(r['field'], s)}
            return out

        self.temperature = _fit_temperature(score(train_races),
                                            train_races)
        self._score = score

    def predict(self, race):
        """{str(horse_number): win probability} for one race record."""
        probs = _softmax_probs(self._score([race]), self.temperature)
        return probs[race['race_id']]


#: Serving-consistency drop (2026-12-01, user order "予想エンジンも直そう"):
#: a signal that the target date's own records carry for fewer than
#: SERVING_MIN_COVERAGE of runners is dropped from BOTH training and
#: serving for that date, so the model never leans on a material it
#: will not see. Walk-forward over 2026-11-22..11-30 (bet_shadow races):
#: NAR logloss 1.873 -> 1.844 (6 of 8 dates better), ◎ win 34.8 -> 36.1%;
#: JRA 2.285 -> 2.256 (80R).
SERVING_MIN_COVERAGE = 0.30


def serving_drop(day_records):
    """Signals (among those the lane keeps) the date's records carry
    for fewer than SERVING_MIN_COVERAGE of runners."""
    if not day_records:
        return ()
    kept = [k for k in SIGNALS if k not in JRA_DROP]
    tot = 0
    have = {k: 0 for k in kept}
    for rec in day_records.values():
        for n in rec.get('field') or []:
            tot += 1
            sig = rec['signals'].get(str(n)) or {}
            for k in kept:
                have[k] += sig.get(k) is not None
    if not tot:
        return ()
    return tuple(k for k in kept if have[k] / tot < SERVING_MIN_COVERAGE)


_MODEL_CACHE: dict = {}


def day_model(date, base=None):
    """Cached DayModel for `date`, or None when the accumulation is
    missing / too small to train on."""
    base = base or data_dir()
    key = (base, date)
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]
    path = os.path.join(base, 'dataset.json')
    model = None
    if os.path.exists(path):
        records = json.load(open(path))
        train = [r for r in records
                 if r.get('segment') == 'jra' and r['date'] < date
                 and r.get('winner') is not None]
        if len(train) >= MIN_TRAIN_RACES:
            model = DayModel(date, train,
                             serving_drop(load_day_records(date, base)))
    _MODEL_CACHE[key] = model
    return model


# ---------------------------------------------------------------------
# Records and gate
# ---------------------------------------------------------------------

def load_day_records(date, base=None):
    """{race_id: record} for the target date, or None when the date's
    records file does not exist (the lane is not armed for the date)."""
    base = base or data_dir()
    path = os.path.join(base, date + '.json')
    if not os.path.exists(path):
        return None
    records = json.load(open(path))
    return {r['race_id']: r for r in records}


def race_gate(record):
    """(passed, coverage) — per-race completeness over GATE_CORE."""
    field = record['field']
    coverage = {}
    for k in GATE_CORE:
        have = sum(1 for n in field
                   if (record['signals'].get(str(n)) or {}).get(k)
                   is not None)
        coverage[k] = round(have / len(field), 4) if field else 0.0
    return all(v >= GATE_THRESHOLD for v in coverage.values()), coverage


def kb_coverage(record, field):
    """Share of the field carrying keibabook signals, or None.

    The JRA twin of oddsfree_nar.kb_coverage (2026-12-11): None
    when no runner carries a keibabook training mark; otherwise
    the covered share of the field being published. Coverage
    only — the signals are candidates and never enter the model
    until a validation adopts them.
    """
    signals = record.get('signals') or {}
    vals = [(signals.get(str(n)) or {}).get('kb_train_mark')
            for n in field]
    if not vals or all(v is None for v in vals):
        return None
    return round(sum(1 for v in vals if v is not None) / len(vals), 4)


def predict_race(date, race_id, field_names, base=None):
    """Lane decision for one race.

    field_names: {horse_number: name} of the field about to be
    published (the publish lane's active roster).

    Returns a dict with 'status':
      'unavailable' — no records file for the date (lane not armed);
                      the caller proceeds on the incumbent lane and
                      stamps nothing.
      'fallback'    — the incumbent forecast stands; 'reason' and
                      'coverage' say why, for the pack stamp.
      'blocked'     — 'unevaluated' lists {number, name} runners the
                      materials record does not cover; the caller
                      must NOT publish this race from any lane mix.
      'applied'     — 'probs' {horse_number: win probability} from
                      this lane, plus gate/temperature/train info.
    """
    records = load_day_records(date, base)
    if records is None:
        return {'status': 'unavailable', 'version': LANE_VERSION}
    record = records.get(race_id)
    if record is None:
        return {'status': 'fallback', 'version': LANE_VERSION,
                'reason': 'no-materials-record',
                'coverage': None}
    missing = [n for n in sorted(field_names)
               if n not in record['field']]
    if missing:
        return {'status': 'blocked', 'version': LANE_VERSION,
                'reason': 'runners-not-in-materials-record',
                'unevaluated': [{'number': n, 'name': field_names[n]}
                                 for n in missing]}
    passed, coverage = race_gate(record)
    if not passed:
        return {'status': 'fallback', 'version': LANE_VERSION,
                'reason': 'materials-gate', 'coverage': coverage}
    model = day_model(date, base)
    if model is None:
        return {'status': 'fallback', 'version': LANE_VERSION,
                'reason': 'train-accumulation-unavailable',
                'coverage': coverage}
    # Score exactly the published field: record rows for runners no
    # longer in the field (late scratches) are dropped first, so the
    # percentiles and the softmax stand on the field being published.
    sub = dict(record)
    sub['field'] = [n for n in record['field'] if n in field_names]
    probs = model.predict(sub)
    return {'status': 'applied', 'version': LANE_VERSION,
            'probs': {int(n): p for n, p in probs.items()},
            'coverage': coverage,
            'kb_coverage': kb_coverage(record, sub['field']),
            'temperature': model.temperature,
            'train_races': model.train_races,
            'train_dates': model.train_dates,
            'serving_drop': list(model.extra_drop)}
