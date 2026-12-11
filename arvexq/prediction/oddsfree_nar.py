"""Odds-free NAR lane (oddsfree-nar-v2): the materials-only forecast.

Adopted 2026-11-29 by user order ("材料だけ方式を採用"), effective from
the 2026-11-30 issuance. For NAR races whose saved netkeiba materials
pass the completeness gate, the win probabilities come from a logistic
regression over within-race percentiles of the saved material signals
ONLY — no odds, no popularity, no forecast odds, no incumbent-lane
probabilities anywhere in the features (the feature-name audit in the
source measurement hit zero banned names).

Provenance: this is the oddsfree-model-v2 NAR configuration measured in
~/workspace/.scratch/oddsfree-model-v2 (newspaper marks + time index +
baba at the center; the no-contribution materials maria / best_time /
siblings_wr dropped), carried into production unchanged. As shadow
role 7 (hidden_files/shadow-validation) it beat the incumbent v5 lane
on every headline metric on 2026-11-29 (39 NAR races, same-race
comparison: logloss 1.534 vs 1.575, top-1 rate 0.538 vs 0.436, upset
capture 4/4 vs 1/4). The 2026-11-29 Kochi final (3-9-4) landed the
materials-only marks 1st-2nd-3rd, which is what the user cited when
adopting the lane.

Daily shape (walk-forward, exactly as measured):
  * training = every accumulated NAR record dated BEFORE the target
    date (rewrite/data/oddsfree_nar/dataset.json), refit each morning;
  * temperature calibration is fitted on the training side only;
  * the target date's race records (signals + rotation/venue feats,
    built pre-off from the saved materials by
    scripts/arvexq_oddsfree_nar_build.py into
    rewrite/data/oddsfree_nar/<date>.json) are scored with that model.

Per-race gate: for each core signal the model actually relies on
(GATE_CORE — the v2 completeness axes minus maria, which the v2 model
does not use), at least GATE_THRESHOLD of the field must carry a
value. A race that fails the gate keeps the incumbent forecast
(fallback) and the publish lane stamps that fact into the pack. A
runner in the published field that the materials record does not
cover at all gets NO probability from this lane: the lane reports it
as blocked, by number and name, and the publish lane stops that
race's issuance instead of publishing a partial field.

Proven debutants (主因B, 2026-12-03, user decision "騎手の勝率で
進める"): a runner with no past runs has almost no material of its
own, so the lane also reads the rider — jock_wr, the jockey's win
rate over the system's own results archive strictly before the
race date. The signal is stamped only for proven debutants (the
record builder, pack-side proof) and injected only for proven
debutants into the accumulated training records (archive-side
proof), so its missingness pattern is identical in training and
at serving, and every other runner's features are untouched.
"""
from __future__ import annotations

import glob
import json
import math
import os

import numpy as np
from sklearn.linear_model import LogisticRegression

LANE_VERSION = "oddsfree-nar-v2"
#: First issuance date on this lane (user decision, 2026-11-29).
CUTOVER_DATE = "2026-11-30"

#: All material signals in the source model's fixed order
#: (oddsfree-model run_model.SIGNALS).
SIGNALS = ['nk_recent5', 'nk_avg5', 'nk_best', 'nk_dist', 'nk_course',
           'maria', 'baba', 'press_all', 'press_cp', 'pace_start_pct',
           'pace_c3_pct', 'pace_c4_pct', 'stretch', 'form_dev',
           'best_time', 'siblings_wr', 'course_jockey', 'course_trainer',
           'ha_overall', 'ha_sections', 'grade', 'jock_wr',
           # candidates from the nk materials (2026-12-02); kept out of
           # the model (NAR_CANDIDATES) until the nightly research adopts them
           'sire_course_wr', 'style_ord',
           # last start's finish percentile (2026-12-10, see
           # scripts/arvexq_oddsfree_nar_build.py _prev_fin)
           'prev_fin',
           # keibabook materials (2026-12-11, user order): the
           # kb_forward collection's training marks / arrow /
           # stable talk / reporter marks, attached by the
           # builders as candidates (NAR_CANDIDATES) — recorded
           # and accumulated, never model inputs until a
           # validation adopts them.
           'kb_train_mark', 'kb_arrow', 'kb_danwa', 'kb_press']
#: Signals the v2 NAR model drops (measured no-contribution; baba
#: removed 2026-12-01 by user order with its collection — the pro
#: track-aptitude opinion is not collectable on the account).
NAR_CANDIDATES = ('sire_course_wr', 'style_ord',
                  'kb_train_mark', 'kb_arrow', 'kb_danwa', 'kb_press')
# form_dev / grade removed 2026-12-10 (owner order "いらんくない？邪魔やん"):
# netkeiba has no NAR source for either (the barometer page is JRA-only;
# NAR newspapers carry no 調教 column or workout table), so both were
# empty for every NAR runner. Walk-forward 12/02-12/09, 281 races: log
# loss 1.7739 -> 1.7739, ◎ 39.9% -> 39.9% (identical).
NAR_DROP = ('maria', 'baba', 'best_time', 'siblings_wr', 'form_dev',
            'grade') + NAR_CANDIDATES
#: Signals exempt from the serving-coverage drop: jock_wr is
#: present only for proven debutants by design (a few percent of
#: runners), in training exactly as at serving, so its sparsity is
#: the design — not the collection gap the drop exists to catch.
SERVING_DROP_EXEMPT = ('jock_wr',)
#: NAR-only raw features appended after the signal percentiles
#: (oddsfree-model run_model.NAR_FEATS).
NAR_FEATS = ['rot_cat', 'venue_top3s', 'venue_avgfinpct', 'jock_top3r',
             'trainer_wr']
#: Gate axes: the core signals among those the model actually uses.
#: (maria was a v1/v2-report completeness axis but is NOT a model
#: input in v2, so it is not a gate axis here.)
# 2026-12-02 (user order "ちゃんと印でるようにして"): nk_avg5 left the
# gate. Races heavy with 2-year-olds or transfers lack the speed index
# for many runners (2026-12-02: 24 of 36 races withheld); the model
# carries an explicit missing indicator for it, so those races are now
# issued on the newspaper and pace materials, which every race has.
GATE_CORE = ['press_all', 'pace_c3_pct']
GATE_THRESHOLD = 0.90
MIN_TRAIN_RACES = 20

_REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DATA_DIR = os.path.join(_REPO_ROOT, 'rewrite', 'data',
                                'oddsfree_nar')


def data_dir() -> str:
    return os.environ.get('ARVEXQ_ODDSFREE_NAR_DIR') or DEFAULT_DATA_DIR


# ---------------------------------------------------------------------
# Feature construction — ported verbatim in behaviour from
# oddsfree-model/work/run_model.py (pct_rank, nar_feat_raw) and
# oddsfree-model-v2/work/run_v2.py (build_features2 with NAR_DROP).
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


def nar_feat_raw(race, n):
    f = (race.get('feat') or {}).get(str(n)) or {}
    out = {}
    d = f.get('rot_days')
    out['rot_cat'] = None if d is None else (1.0 if d <= 14 else
                                             (0.0 if d >= 36 else 0.5))
    vs, vt = f.get('venue_starts'), f.get('venue_top3')
    out['venue_top3s'] = ((vt + 1) / (vs + 4)) if vs else None
    out['venue_avgfinpct'] = f.get('venue_avgfinpct')
    js, jt = f.get('jock_starts'), f.get('jock_top3')
    out['jock_top3r'] = ((jt + 3) / (js + 10)) if js and js >= 10 else None
    ts, tw = f.get('trainer_starts'), f.get('trainer_wins')
    out['trainer_wr'] = ((tw + 1) / (ts + 10)) if ts else None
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
    """{horse_number: [features]}, feature names — NAR v2 config."""
    sig = race['signals']
    field = race['field']
    kept = [k for k in SIGNALS if k not in NAR_DROP and k not in extra_drop]
    pcts = {k: pct_rank(race_signal_values(race, k)) for k in kept}
    names = []
    for k in kept:
        names += [k + '_pct', k + '_miss']
    raw = {k: {n: nar_feat_raw(race, n)[k] for n in field}
           for k in NAR_FEATS}
    nar_pcts = {}
    for k in NAR_FEATS:
        if k == 'venue_avgfinpct':
            nar_pcts[k] = pct_rank({n: (-v if v is not None else None)
                                    for n, v in raw[k].items()})
        elif k == 'rot_cat':
            nar_pcts[k] = raw[k]
        else:
            nar_pcts[k] = pct_rank(raw[k])
        names += [k, k + '_miss']
    X = {}
    for n in field:
        row = []
        for k in kept:
            v = pcts[k].get(n)
            row += [v if v is not None else 0.5,
                    0.0 if v is not None else 1.0]
        for k in NAR_FEATS:
            v = nar_pcts[k].get(n)
            row += [v if v is not None else 0.5,
                    0.0 if v is not None else 1.0]
        X[n] = row
    return X, names


def feature_names():
    return build_features({'signals': {}, 'field': [1], 'feat': {}})[1]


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


#: Out-of-sample temperature (2026-12-01, user order "全部やって"): the
#: in-sample temperature left the lane overconfident on its top pick
#: (walk-forward 2026-11-23..30: ◎ given >= 35% won 42% against 49%
#: predicted). The temperature is now fitted on the last OOS_DATES
#: training dates, each scored by a model trained only on the dates
#: before it; the in-sample fit is the fallback when there is too
#: little history.
OOS_DATES = 4


def _oos_scores(train_races, extra_drop=()):
    dates = sorted({r['date'] for r in train_races})
    scores, used = {}, []
    for d in dates[-OOS_DATES:]:
        before = [r for r in train_races if r['date'] < d]
        target = [r for r in train_races if r['date'] == d]
        if len(before) < MIN_TRAIN_RACES or not target:
            continue
        Xs, ys = [], []
        for r in before:
            X, _ = build_features(r, extra_drop)
            for n in r['field']:
                Xs.append(X[n])
                ys.append(1 if n == r['winner'] else 0)
        Xtr = np.array(Xs)
        mu, sd = Xtr.mean(axis=0), Xtr.std(axis=0)
        sd[sd == 0] = 1.0
        clf = LogisticRegression(C=1.0, max_iter=2000, solver='lbfgs')
        clf.fit((Xtr - mu) / sd, np.array(ys))
        for r in target:
            X, _ = build_features(r, extra_drop)
            arr = np.array([X[n] for n in r['field']])
            s = clf.decision_function((arr - mu) / sd)
            scores[r['race_id']] = {n: float(v) for n, v in zip(r['field'], s)}
            used.append(r)
    if len({r['date'] for r in used}) < 2:
        return None
    return scores, used


class DayModel:
    """The model for one target date: trained on all accumulated
    NAR records dated before it."""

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

        self.temperature_in_sample = _fit_temperature(score(train_races),
                                                      train_races)
        self.temperature = self.temperature_in_sample
        self.temperature_source = 'in-sample'
        oos = _oos_scores(train_races, self.extra_drop)
        if oos is not None:
            scores, races = oos
            self.temperature = _fit_temperature(scores, races)
            self.temperature_source = 'out-of-sample'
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
    kept = [k for k in SIGNALS if k not in NAR_DROP
            and k not in SERVING_DROP_EXEMPT]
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

#: Research backfill as training data (2026-12-02, user order "両方やなー"):
#: the lane trained on dataset.json alone (246 races, 11/19-11/29) and
#: served ◎ at 70-87% on thin fields. The research backfill holds the same
#: records (built by this lane's own builder) for earlier dates. Walk-forward
#: 2026-11-23..29 (210 races): logloss 1.875 -> 1.771, ◎ win 34.3 -> 38.1%,
#: mean ◎ probability 0.367 -> 0.387 (calibrated against 0.381).
BACKFILL_FROM = '2026-12-02'
BACKFILL_DIR = os.path.join(_REPO_ROOT, 'rewrite', 'data', 'research',
                            'backfill', 'nar')


def _inject_jock_wr(records, base=None):
    """Stamp jock_wr into accumulated records for proven debutants.

    Archive-side proof: the runner's first appearance in the
    results archive is this record's race (the pack-side proof the
    builder uses was verified to agree with this on NAR/JRA).
    Production accumulation only — test fixtures on a throwaway
    base are left alone, mirroring the backfill guard above.
    Fail-soft: no archive, no injection, the signal stays missing
    everywhere and the model is unchanged."""
    if os.environ.get('ARVEXQ_ODDSFREE_NAR_JOCKWR', '1') == '0':
        return
    base = base or data_dir()
    if os.path.abspath(base) != os.path.abspath(DEFAULT_DATA_DIR):
        return
    try:
        from arvexq.prediction.jockey_form import load as _load_form
        form = _load_form()
    except Exception:
        return
    if form is None:
        return
    for r in records:
        runners = form.race_runners(r.get('race_id'))
        if not runners:
            continue
        for n, sig in (r.get('signals') or {}).items():
            if not isinstance(sig, dict) \
                    or sig.get('jock_wr') is not None:
                continue
            try:
                info = runners.get(int(n))
            except (TypeError, ValueError):
                continue
            if info is None:
                continue
            name, jockey = info
            if form.debut_race_id(name) != r.get('race_id'):
                continue
            rate = form.win_rate(jockey, r.get('date'))
            if rate is not None:
                sig['jock_wr'] = rate


def training_records(date, base=None):
    """Settled NAR records dated before `date`: dataset.json plus the
    research backfill (dataset.json wins on a duplicate race_id)."""
    base = base or data_dir()
    by_id = {}
    # only alongside the production dataset (tests use their own base)
    # from 2026-12-02 on (user order "残りのレースからや": the day's races
    # not yet run are re-issued once on the larger model)
    if (date >= BACKFILL_FROM
            and os.path.abspath(base) == os.path.abspath(DEFAULT_DATA_DIR)
            and os.environ.get('ARVEXQ_ODDSFREE_NAR_BACKFILL', '1') != '0'):
        for path in sorted(glob.glob(os.path.join(BACKFILL_DIR, '*.json'))):
            try:
                for r in json.load(open(path)):
                    by_id[r['race_id']] = r
            except (OSError, ValueError):
                continue
    path = os.path.join(base, 'dataset.json')
    if os.path.exists(path):
        for r in json.load(open(path)):
            by_id[r['race_id']] = r
    records = [r for r in by_id.values()
               if r.get('segment', 'nar') == 'nar'
               and r.get('date', '9') < date
               and r.get('winner') is not None]
    _inject_jock_wr(records, base)
    return records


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
        train = training_records(date, base)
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

    Keibabook candidate signals (2026-12-11): None when no runner
    of the record carries a keibabook training mark (the
    collection did not reach this race); otherwise the covered
    share of the field being published. Coverage only — the
    signals are candidates and never enter the model until a
    validation adopts them.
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
            'temperature_source': model.temperature_source,
            'train_races': model.train_races,
            'train_source': ('dataset+backfill' if date >= BACKFILL_FROM
                             else 'dataset'),
            'train_dates': model.train_dates,
            'serving_drop': list(model.extra_drop)}
