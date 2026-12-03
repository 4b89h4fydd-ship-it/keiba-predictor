#!/usr/bin/env python3
"""Ensemble shadow ledger (2026-12-04, user order).

Nightly, behind production and never touching it, this compares the
production odds-free NAR lane (oddsfree-nar-v2, logistic regression)
against an ensemble of alternative probability methods on the day's
settled races, using the exact protocol of the 2026-12-03 full-method
comparison (same materials, same walk-forward, same temperature
protocol). The comparison found every serious method within noise of
production on log-loss, but the all-method ensemble's top pick won
more often (◎1着率 38.8% vs 37.0%, 3着内率 70.7% vs 68.7% over
2,740 races, 2026-09-15..11-29). This ledger accumulates the forward
evidence for whether that gap reproduces on production materials in
daily operation. Production marks, probabilities and bet plans are
never read for modification and never written.

Per settled race date D (>= 2026-11-30, the lane's first issuance):

  * the day's pre-off records are rebuilt with the production
    builder (scripts/arvexq_oddsfree_nar_build.py) from the saved
    materials, or taken from the committed day file when one exists;
  * winner / top-3 are attached from the committed static packs
    (the research results archive ends 2026-11-29);
  * every method is trained on M.training_records(D) — the exact
    training set production serves from that morning — and scored
    with the serving_drop(D) production applies;
  * alternative methods carry a temperature fitted on their own
    out-of-sample scores over the last 21 scored dates (the store
    keeps those scores under days/, seeded from the comparison's
    own prediction files);
  * one row per race is appended to rows.jsonl and summary.json is
    rebuilt. Rows are forward-only: the comparison window itself is
    carried as a reference block in summary.json, never re-counted.

Ensembles tracked:
  * ensemble_all  — simple average of all 13 methods' probabilities
    (the comparison's headline ensemble), renormalised;
  * ensemble_top4 — simple average of the four methods that led the
    comparison (production LR, Plackett-Luce, random forest, small
    transformer); on the comparison window it scored log-loss
    1.765 / ◎ 1着 37.9% / 3着内 69.7%, ahead of production on all
    three. Kept as a secondary line so the nightly evidence covers
    both readings.

Method notes (faithful ports of the comparison code):
  * pace_sim parameters are frozen (k=1.0, sigma=0.4; tuned on
    August 2026 pool races by the comparison's prep, then frozen);
  * the results archive's finishers carry no jockey / trainer, so
    the empirical-Bayes jockey / trainer effects in bayes_lite are
    the constant prior 0.5 — exactly as they were in the comparison.
    Pack-derived days preserve that schema on purpose;
  * Elo is name-keyed and replays the results stream (archive to
    2026-11-29, then pack days) in chronological order; the replay
    state is persisted in state.json and advanced incrementally.

Failure shape: a date is scored only when its records AND all its
results are present; otherwise it is listed as pending in the
summary and retried on later nights. Any error aborts the run
before anything is written, so the ledger can never be half a date
ahead of itself. This lane's failure can only fail this workflow.
"""
from __future__ import annotations

import argparse
import copy
import glob
import hashlib
import importlib.util
import json
import math
import os
import sys
import time
from datetime import datetime, timezone

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from arvexq.prediction import oddsfree_nar as M  # noqa: E402

OUT = os.environ.get('ARVEXQ_ENSEMBLE_SHADOW_DIR') or os.path.join(
    ROOT, 'rewrite', 'data', 'ensemble_shadow')
PACKS_DIR = os.path.join(ROOT, 'arvexq', 'ui', 'static', 'api-static',
                         'race')
RESULTS_DIR = os.path.join(ROOT, 'rewrite', 'data', 'research',
                           'results')
NK_FORWARD = os.path.join(ROOT, 'rewrite', 'data', 'nk_forward')
FIRST_DATE = '2026-11-30'          # oddsfree-nar-v2 first issuance
ARCHIVE_LAST = '2026-11-29'        # research results archive coverage
BUFFER_DATES = 21                  # temperature window (comparison)
PACE_K, PACE_SIGMA = 1.0, 0.4      # frozen by the comparison's prep

METHODS = ['lr_current', 'gbm_pct', 'gbm_raw', 'rf_pct', 'mlp_pct',
           'lambdarank', 'elo', 'pace_sim', 'bench_recent5',
           'pl', 'time_pred', 'bayes_lite', 'transformer']
ALT = [m for m in METHODS if m != 'lr_current']
ENSEMBLES = {'ensemble_all': METHODS,
             'ensemble_top4': ['lr_current', 'pl', 'rf_pct',
                               'transformer']}
TRACKED = METHODS + list(ENSEMBLES)

# ------------------------------------------------------------------
# small shared helpers (ported from the comparison's common_mc)
# ------------------------------------------------------------------

T_GRID = [0.3 + 0.05 * i for i in range(51)]


def softmax_T(scores, T):
    z = {n: s / T for n, s in scores.items()}
    m = max(z.values())
    ex = {n: np.exp(v - m) for n, v in z.items()}
    tot = sum(ex.values())
    return {n: v / tot for n, v in ex.items()}


def fit_T(buffer):
    """buffer: list of (scores_by_race, winners) -> best temperature."""
    best_T, best_ll = 1.0, 1e18
    for T in T_GRID:
        lls = []
        for scores_by_race, winners in buffer:
            for rid, sc in scores_by_race.items():
                p = softmax_T(sc, T)
                w = winners[rid]
                if w not in p:
                    w = str(w)
                lls.append(-np.log(max(p[w], 1e-12)))
        ll = float(np.mean(lls))
        if ll < best_ll:
            best_ll, best_T = ll, T
    return best_T


def _kept_signals(drop=()):
    return [k for k in M.SIGNALS if k not in M.NAR_DROP and k not in drop]


def pct_matrix(race, drop=()):
    X, _ = M.build_features(race, drop)
    return X


def raw_matrix(race, drop=()):
    kept = _kept_signals(drop)
    out = {}
    for n in race['field']:
        sig = race['signals'].get(str(n)) or {}
        row = [float(sig[k]) if sig.get(k) is not None else np.nan
               for k in kept]
        nf = M.nar_feat_raw(race, n)
        row += [float(nf[k]) if nf.get(k) is not None else np.nan
                for k in M.NAR_FEATS]
        out[n] = row
    return out


def logp(p):
    return float(np.log(max(p, 1e-6)))


# ------------------------------------------------------------------
# results stream: archive files (<= 2026-11-29) + static packs after.
# One race dict shape everywhere:
#   {race_id, finishers: [{finish, horseNumber, name, timeSeconds}],
#    non_finishers: [{horseNumber, name}], distance}
# Archive finishers carry no jockey / trainer (schema fact), so the
# Bayes J/T tables stay at the prior — as in the comparison.
# ------------------------------------------------------------------

def archive_day(date):
    path = os.path.join(RESULTS_DIR, date + '.json')
    if not os.path.exists(path):
        return None
    d = json.load(open(path))
    races = []
    for rid, race in (d.get('races') or {}).items():
        fin = [{'finish': f.get('finish'),
                'horseNumber': f.get('horseNumber'),
                'name': f.get('name'),
                'timeSeconds': f.get('timeSeconds')}
               for f in race.get('finishers') or []]
        non = [{'horseNumber': f.get('horseNumber'),
                'name': f.get('name')}
               for f in race.get('nonFinishers') or []]
        races.append({'race_id': rid, 'finishers': fin,
                      'non_finishers': non,
                      'distance': race.get('distance')})
    return races


def pack_day(date):
    """All packs (both circuits) of one date, sorted by race_id."""
    races = []
    for path in sorted(glob.glob(os.path.join(
            PACKS_DIR, f'*-{date}-*.json'))):
        pack = json.load(open(path))
        det = pack.get('detail') or {}
        rid = det.get('id') or os.path.basename(path)[:-5]
        res = det.get('result') or {}
        names = {h.get('horseNumber'): h.get('name')
                 for h in det.get('horses') or []}
        fin = [{'finish': f.get('finish'),
                'horseNumber': f.get('horseNumber'),
                'name': f.get('name') or names.get(f.get('horseNumber')),
                'timeSeconds': f.get('timeSeconds')}
               for f in res.get('finishers') or []]
        non = [{'horseNumber': f.get('horseNumber'),
                'name': f.get('name') or names.get(f.get('horseNumber'))}
               for f in res.get('nonFinishers') or []]
        races.append({'race_id': rid, 'finishers': fin,
                      'non_finishers': non, 'distance': det.get('distance'),
                      'has_result': bool(fin)})
    return races


def results_day(date):
    """The day's result races in stream order, or None when the day
    has no usable results at all."""
    if date <= ARCHIVE_LAST:
        return archive_day(date)
    races = pack_day(date)
    return races or None


def pack_day_complete(date):
    races = pack_day(date)
    return bool(races) and all(r['has_result'] for r in races)


# ------------------------------------------------------------------
# replay state: Elo ratings + empirical-Bayes tables + the per-race
# time rows / effects the wave-2 methods train on.
# Ports of the comparison's prep_elo.py / prep_time.py.
# ------------------------------------------------------------------

A_H, A_J, A_T = 8.0, 12.0, 12.0
ELO_K = 24.0


def _shrunk(tab, key, a):
    s, n = tab.get(key, (0.0, 0))
    return (s + a * 0.5) / (n + a)


def _pool_race_ids():
    """Race ids of the accumulated corpus (backfill + dataset.json):
    the only archive-era races whose time rows / effects a future
    training set can ever contain."""
    ids = set()
    for path in glob.glob(os.path.join(M.BACKFILL_DIR, '*.json')):
        try:
            for r in json.load(open(path)):
                ids.add(r['race_id'])
        except (OSError, ValueError):
            continue
    path = os.path.join(M.data_dir(), 'dataset.json')
    if os.path.exists(path):
        for r in json.load(open(path)):
            ids.add(r['race_id'])
    return ids


class ReplayState:
    def __init__(self):
        self.as_of = None            # last date fully processed
        self.elo = {}                # name -> [rating, starts]
        self.H = {}                  # name -> [sum_pct, starts]
        self.J = {}
        self.T = {}
        self.time_rows = {}          # race_id -> {distance, behind}
        self.effects = {}            # race_id -> {num: [h, j, t]}
        self._pool_ids = None

    @property
    def pool_ids(self):
        if self._pool_ids is None:
            self._pool_ids = _pool_race_ids()
        return self._pool_ids

    def _snapshot_for(self, date, race_id):
        """Whether a race gets time rows / effects recorded: pool
        races in the archive era (as in the comparison's prep);
        every NAR race on forward (pack) days, whose races are the
        shadow's targets and may join the corpus later."""
        if date <= ARCHIVE_LAST:
            return race_id in self.pool_ids
        return race_id.startswith('nar-')

    # -- persistence ------------------------------------------------
    def save(self, path):
        blob = {'as_of': self.as_of, 'elo': self.elo,
                'H': self.H, 'J': self.J, 'T': self.T,
                'time_rows': self.time_rows, 'effects': self.effects}
        with open(path, 'w') as fh:
            json.dump(blob, fh, ensure_ascii=False)

    @classmethod
    def load(cls, path):
        st = cls()
        if os.path.exists(path):
            blob = json.load(open(path))
            st.as_of = blob.get('as_of')
            st.elo = blob.get('elo') or {}
            st.H = blob.get('H') or {}
            st.J = blob.get('J') or {}
            st.T = blob.get('T') or {}
            st.time_rows = blob.get('time_rows') or {}
            st.effects = blob.get('effects') or {}
        return st

    # -- one race of the stream -------------------------------------
    def _process_race(self, race, date):
        """Apply one settled race. For snapshot races (see
        _snapshot_for), record the time row and the pre-race Bayes
        effects before the tables absorb the race."""
        rid = race['race_id']
        fin = [f for f in race['finishers']
               if isinstance(f.get('finish'), int) and f['finish'] > 0]
        if fin and self._snapshot_for(date, rid):
            wt = next((f['timeSeconds'] for f in fin
                       if f['finish'] == 1), None)
            if wt is not None:
                behind = {f['horseNumber']: round(f['timeSeconds'] - wt, 3)
                          for f in fin if f.get('timeSeconds') is not None}
                self.time_rows[rid] = {'distance': race.get('distance'),
                                       'behind': {str(k): v
                                                  for k, v in behind.items()}}
            eff = {}
            for f in fin:
                eff[f['horseNumber']] = [
                    round(_shrunk(self.H, f.get('name'), A_H), 6),
                    round(_shrunk(self.J, f.get('jockey'), A_J), 6),
                    round(_shrunk(self.T, f.get('trainer'), A_T), 6)]
            for f in race['non_finishers']:
                num = f.get('horseNumber')
                if num is not None and num not in eff:
                    eff[num] = [round(_shrunk(self.H, f.get('name'), A_H), 6),
                                0.5, 0.5]
            self.effects[rid] = {str(k): v for k, v in eff.items()}
        n = len(fin)
        if n >= 3:
            for f in fin:
                pct = (n - f['finish']) / (n - 1)
                for tab, key in ((self.H, f.get('name')),
                                 (self.J, f.get('jockey')),
                                 (self.T, f.get('trainer'))):
                    if key:
                        s, c = tab.get(key, (0.0, 0))
                        tab[key] = [s + pct, c + 1]
        # Elo: NAR only, names required (prep_elo).
        if rid.startswith('nar-'):
            named = [(f['finish'], f['name']) for f in fin if f.get('name')]
            if len(named) >= 3:
                named.sort()
                names = [nm for _, nm in named]
                order = np.array([f for f, _ in named], dtype=float)
                R = np.array([self.elo.get(nm, [1500.0, 0])[0]
                              for nm in names])
                nn = len(names)
                diff = (R[:, None] - R[None, :]) / 400.0
                E = 1.0 / (1.0 + 10.0 ** (-diff))
                np.fill_diagonal(E, 0.0)
                exp_wins = E.sum(axis=1)
                less = (order[None, :] > order[:, None]).astype(float)
                eq = (order[:, None] == order[None, :]).astype(float)
                np.fill_diagonal(eq, 0.0)
                act_wins = less.sum(axis=1) + 0.5 * eq.sum(axis=1)
                delta = ELO_K * (act_wins - exp_wins) / (nn - 1)
                for i, nm in enumerate(names):
                    cur = self.elo.get(nm, [1500.0, 0])
                    self.elo[nm] = [cur[0] + float(delta[i]), cur[1] + 1]

    def advance_to(self, date):
        """Process every results day in (as_of, date] in order."""
        days = self._stream_days(date)
        for d in days:
            races = results_day(d)
            if races is None:
                continue
            for race in races:
                self._process_race(race, d)
            self.as_of = d

    def _stream_days(self, upto):
        days = set()
        for path in glob.glob(os.path.join(RESULTS_DIR, '*.json')):
            d = os.path.basename(path)[:-5]
            if (self.as_of is None or d > self.as_of) and d <= upto:
                days.add(d)
        for path in glob.glob(os.path.join(PACKS_DIR, '*-*.json')):
            base = os.path.basename(path)[:-5]
            parts = base.split('-')
            # <circuit>-<yyyy>-<mm>-<dd>-<venue>-<nn>
            if len(parts) >= 6:
                d = '-'.join(parts[1:4])
                if d > ARCHIVE_LAST and \
                        (self.as_of is None or d > self.as_of) \
                        and d <= upto:
                    days.add(d)
        return sorted(days)


# ------------------------------------------------------------------
# day records (production builder) + result attachment
# ------------------------------------------------------------------

def build_day_records(date):
    """Pre-off records for `date`: the committed day file when one
    exists, else the production builder over the saved materials."""
    committed = os.path.join(M.data_dir(), date + '.json')
    if os.path.exists(committed):
        return json.load(open(committed))
    materials = os.path.join(NK_FORWARD, date, 'nar')
    packs = os.path.join(NK_FORWARD, date, 'race-details')
    if not (os.path.isdir(materials) and os.path.isdir(packs)):
        return None
    spec = importlib.util.spec_from_file_location(
        'arvexq_oddsfree_nar_build',
        os.path.join(ROOT, 'scripts', 'arvexq_oddsfree_nar_build.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    records, _stats = mod.build_records(date, materials, packs)
    return records


def attach_results(records, races):
    """winner / top3 onto record dicts from the day's result races.
    Returns (settled_records, missing_race_ids)."""
    by_id = {r['race_id']: r for r in races}
    settled, missing = [], []
    for rec in records:
        race = by_id.get(rec['race_id'])
        fin = []
        if race:
            fin = [f for f in race['finishers']
                   if isinstance(f.get('finish'), int) and f['finish'] > 0
                   and f.get('horseNumber') in rec['field']]
        if not fin:
            missing.append(rec['race_id'])
            continue
        winners = [f['horseNumber'] for f in fin if f['finish'] == 1]
        top3 = [f['horseNumber'] for f in fin if f['finish'] <= 3]
        if not winners or not top3:
            missing.append(rec['race_id'])
            continue
        rec = dict(rec)
        rec['winner'] = min(winners)   # dead heat: lowest number
        rec['top3'] = top3
        settled.append(rec)
    return settled, missing


# ------------------------------------------------------------------
# the methods (ports of the comparison's run_eval / run_eval2 /
# run_eval3; identical hyperparameters and training inputs)
# ------------------------------------------------------------------

def _train_matrices(train, drop):
    Xtr_p, Xtr_r, ytr, rel, groups = [], [], [], [], []
    for r in train:
        X = pct_matrix(r, drop)
        Xr = raw_matrix(r, drop)
        for n in r['field']:
            Xtr_p.append(X[n])
            Xtr_r.append(Xr[n])
            ytr.append(1 if n == r['winner'] else 0)
            rel.append(2 if n == r['winner']
                       else (1 if n in r['top3'] else 0))
        groups.append(len(r['field']))
    return (np.array(Xtr_p), np.array(Xtr_r), np.array(ytr),
            np.array(rel), groups)


def _wave1(train, target, drop, elo_snapshot, day_results):
    import lightgbm as lgb
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.neural_network import MLPClassifier
    Xtr_p, Xtr_r, ytr, rel, groups = _train_matrices(train, drop)
    tgt_p = {r['race_id']: pct_matrix(r, drop) for r in target}
    tgt_r = {r['race_id']: raw_matrix(r, drop) for r in target}
    scores = {m: {} for m in
              ('gbm_pct', 'gbm_raw', 'rf_pct', 'mlp_pct', 'lambdarank',
               'elo', 'pace_sim', 'bench_recent5')}

    def clf_scores(clf, mats, key):
        ci = list(clf.classes_).index(1)
        for r in target:
            arr = np.array([mats[r['race_id']][n] for n in r['field']])
            pp = clf.predict_proba(arr)[:, ci]
            scores[key][r['race_id']] = {n: logp(p)
                                         for n, p in zip(r['field'], pp)}

    clf = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05,
                             num_leaves=31, n_jobs=2,
                             verbose=-1).fit(Xtr_p, ytr)
    clf_scores(clf, tgt_p, 'gbm_pct')
    clf = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05,
                             num_leaves=31, n_jobs=2,
                             verbose=-1).fit(Xtr_r, ytr)
    clf_scores(clf, tgt_r, 'gbm_raw')
    rf = RandomForestClassifier(n_estimators=150, n_jobs=2,
                                min_samples_leaf=20,
                                random_state=0).fit(Xtr_p, ytr)
    clf_scores(rf, tgt_p, 'rf_pct')
    mu, sd = Xtr_p.mean(0), Xtr_p.std(0)
    sd[sd == 0] = 1
    mlp = MLPClassifier(hidden_layer_sizes=(64, 32), max_iter=200,
                        random_state=0).fit((Xtr_p - mu) / sd, ytr)
    ci = list(mlp.classes_).index(1)
    for r in target:
        arr = np.array([tgt_p[r['race_id']][n] for n in r['field']])
        pp = mlp.predict_proba((arr - mu) / sd)[:, ci]
        scores['mlp_pct'][r['race_id']] = {n: logp(p)
                                           for n, p in zip(r['field'], pp)}
    rk = lgb.LGBMRanker(objective='lambdarank', n_estimators=300,
                        learning_rate=0.05, num_leaves=31, n_jobs=2,
                        verbose=-1).fit(Xtr_p, rel, group=groups)
    for r in target:
        arr = np.array([tgt_p[r['race_id']][n] for n in r['field']])
        ss = rk.predict(arr)
        scores['lambdarank'][r['race_id']] = {n: float(s)
                                              for n, s in zip(r['field'], ss)}
    # Elo: name-keyed snapshot from the day's own result finishers
    names_by_race = {}
    for race in day_results:
        names_by_race[race['race_id']] = {
            f['horseNumber']: f['name'] for f in race['finishers']
            if f.get('horseNumber') is not None}
    for r in target:
        names = names_by_race.get(r['race_id']) or {}
        sc = {}
        for n in r['field']:
            nm = names.get(n)
            rt = elo_snapshot.get(nm, [1500.0, 0])[0] if nm else 1500.0
            sc[n] = (rt - 1500.0) / 100.0
        scores['elo'][r['race_id']] = sc
    # pace simulation (frozen parameters)
    for r in target:
        sig = r['signals']
        p1 = M.pct_rank({n: (sig.get(str(n)) or {}).get('nk_recent5')
                         for n in r['field']})
        p2 = M.pct_rank({n: (sig.get(str(n)) or {}).get('nk_avg5')
                         for n in r['field']})
        forms, styles = [], []
        for n in r['field']:
            vals = [p[n] for p in (p1, p2) if n in p]
            forms.append(float(np.mean(vals)) if vals else 0.5)
            st = (sig.get(str(n)) or {}).get('pace_start_pct')
            styles.append(float(st) if st is not None else 0.5)
        forms = np.array(forms)
        styles = np.array(styles)
        C = styles.mean()
        base = forms + (0.5 - styles) * (C - 0.5) * PACE_K
        seed = int(hashlib.md5(r['race_id'].encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)
        noise = rng.normal(0, PACE_SIGMA, size=(1000, len(forms)))
        win_idx = np.argmax(base[None, :] + noise, axis=1)
        wins = np.bincount(win_idx, minlength=len(forms))
        freq = (wins + 1.0) / (1000 + len(forms))
        scores['pace_sim'][r['race_id']] = {
            n: float(np.log(f)) for n, f in zip(r['field'], freq)}
    # simple benchmark: nk_recent5 percentile alone
    for r in target:
        p1 = M.pct_rank({n: (r['signals'].get(str(n)) or {}).get('nk_recent5')
                         for n in r['field']})
        scores['bench_recent5'][r['race_id']] = {
            n: float(p1.get(n, 0.5)) for n in r['field']}
    return scores


def _pl_fit(races_X, races_stages, d, lam=1e-3):
    from scipy.optimize import minimize

    def nll_grad(beta):
        nll = 0.5 * lam * float(beta @ beta)
        grad = lam * beta.copy()
        for X, stages in zip(races_X, races_stages):
            u = X @ beta
            alive = np.ones(len(u), dtype=bool)
            for idx in stages:
                ua = u[alive]
                mx = ua.max()
                e = np.exp(ua - mx)
                p = e / e.sum()
                nll += -(u[idx] - (mx + np.log(e.sum())))
                Xa = X[alive]
                g = -(X[idx] - p @ Xa)
                grad += g
                alive[idx] = False
        return nll, grad

    res = minimize(nll_grad, np.zeros(d), jac=True, method='L-BFGS-B',
                   options={'maxiter': 60})
    return res.x


def _wave2(train, target, drop, state):
    import lightgbm as lgb
    from sklearn.linear_model import LogisticRegression
    tgt_p = {r['race_id']: pct_matrix(r, drop) for r in target}
    scores = {m: {} for m in ('pl', 'time_pred', 'bayes_lite')}
    # Plackett-Luce on partial rankings (top-3 stages)
    races_X, races_stages = [], []
    for r in train:
        X = pct_matrix(r, drop)
        arr = np.array([X[n] for n in r['field']])
        pos = {n: i for i, n in enumerate(r['field'])}
        stages = [pos[r['winner']]] + [pos[x] for x in r['top3']
                                        if x != r['winner'] and x in pos]
        races_X.append(arr)
        races_stages.append(stages)
    beta = _pl_fit(races_X, races_stages, races_X[0].shape[1])
    for r in target:
        arr = np.array([tgt_p[r['race_id']][n] for n in r['field']])
        u = arr @ beta
        scores['pl'][r['race_id']] = {n: float(s)
                                      for n, s in zip(r['field'], u)}
    # time prediction (seconds behind winner, LGBM regressor)
    Xrows, yrows = [], []
    for r in train:
        tr = state.time_rows.get(r['race_id'])
        if not tr:
            continue
        X = pct_matrix(r, drop)
        dist = tr['distance'] if tr['distance'] is not None else np.nan
        for n in r['field']:
            if str(n) in tr['behind']:
                Xrows.append(list(X[n]) + [float(dist)])
                yrows.append(tr['behind'][str(n)])
    reg = lgb.LGBMRegressor(n_estimators=300, learning_rate=0.05,
                            num_leaves=31, n_jobs=2, verbose=-1)
    reg.fit(np.array(Xrows), np.array(yrows))
    for r in target:
        tr = state.time_rows.get(r['race_id'])
        dist = float(tr['distance']) if tr and tr['distance'] is not None \
            else np.nan
        arr = np.array([list(tgt_p[r['race_id']][n]) + [dist]
                        for n in r['field']])
        pred = reg.predict(arr)
        scores['time_pred'][r['race_id']] = {n: float(-s)
                                             for n, s in zip(r['field'], pred)}
    # empirical-Bayes hierarchical (simplified partial pooling)
    def eff_rows(races):
        Xs, ys = [], []
        for r in races:
            eff = state.effects.get(r['race_id'], {})
            for n in r['field']:
                Xs.append(eff.get(str(n)) or eff.get(n) or [0.5, 0.5, 0.5])
                ys.append(1 if n == r['winner'] else 0)
        return np.array(Xs), np.array(ys)

    Xb, yb = eff_rows(train)
    blr = LogisticRegression(C=1.0, max_iter=1000).fit(Xb, yb)
    for r in target:
        eff = state.effects.get(r['race_id'], {})
        arr = np.array([eff.get(str(n)) or eff.get(n)
                        or [0.5, 0.5, 0.5] for n in r['field']])
        s = blr.decision_function(arr)
        scores['bayes_lite'][r['race_id']] = {n: float(v)
                                              for n, v in zip(r['field'], s)}
    return scores


def _wave3(train, target, drop):
    import torch
    import torch.nn as nn
    torch.set_num_threads(2)

    class RaceTransformer(nn.Module):
        def __init__(self, d_in, d_model=32):
            super().__init__()
            self.emb = nn.Linear(d_in, d_model)
            layer = nn.TransformerEncoderLayer(
                d_model=d_model, nhead=4, dim_feedforward=64,
                batch_first=True, dropout=0.1)
            self.enc = nn.TransformerEncoder(layer, num_layers=1)
            self.head = nn.Linear(d_model, 1)

        def forward(self, x, mask):
            h = self.emb(x)
            h = self.enc(h, src_key_padding_mask=~mask)
            return self.head(h).squeeze(-1)

    def batch_tensors(races_X, winners_idx):
        maxn = max(len(x) for x in races_X)
        d = races_X[0].shape[1]
        X = np.zeros((len(races_X), maxn, d), dtype=np.float32)
        Mk = np.zeros((len(races_X), maxn), dtype=bool)
        for i, x in enumerate(races_X):
            X[i, :len(x)] = x
            Mk[i, :len(x)] = True
        return (torch.tensor(X), torch.tensor(Mk),
                torch.tensor(winners_idx))

    rX, wi = [], []
    for r in train:
        X = pct_matrix(r, drop)
        rX.append(np.array([X[n] for n in r['field']], dtype=np.float32))
        wi.append(r['field'].index(r['winner']))
    torch.manual_seed(0)
    model = RaceTransformer(rX[0].shape[1])
    opt = torch.optim.Adam(model.parameters(), lr=1e-3)
    X, Mk, W = batch_tensors(rX, wi)
    n = len(rX)
    for _ep in range(3):
        perm = torch.randperm(n)
        for i in range(0, n, 64):
            idx = perm[i:i + 64]
            logits = model(X[idx], Mk[idx])
            logits = logits.masked_fill(~Mk[idx], -1e9)
            loss = nn.functional.cross_entropy(logits, W[idx])
            opt.zero_grad()
            loss.backward()
            opt.step()
    model.eval()
    out = {}
    with torch.no_grad():
        for r in target:
            X = pct_matrix(r, drop)
            arr = np.array([X[nn] for nn in r['field']], dtype=np.float32)
            Xt = torch.tensor(arr[None], dtype=torch.float32)
            Mt = torch.ones(1, len(arr), dtype=bool)
            s = model(Xt, Mt).numpy()[0]
            out[r['race_id']] = {nn: float(v)
                                 for nn, v in zip(r['field'], s)}
    return {'transformer': out}


# ------------------------------------------------------------------
# store
# ------------------------------------------------------------------

def _day_path(date):
    return os.path.join(OUT, 'days', date + '.json')


def load_day_files():
    days = {}
    for path in sorted(glob.glob(os.path.join(OUT, 'days', '*.json'))):
        d = json.load(open(path))
        days[d['date']] = d
    return days


def buffers_from(days, before_date):
    """{method: [(scores_by_race, winners)]} over the last
    BUFFER_DATES scored dates before `before_date`."""
    dates = [d for d in sorted(days) if d < before_date][-BUFFER_DATES:]
    buf = {m: [] for m in ALT}
    for d in dates:
        races = days[d]['races']
        winners = {rid: row['winner'] for rid, row in races.items()}
        for m in ALT:
            sb = {rid: row['scores'][m] for rid, row in races.items()
                  if m in row.get('scores', {})}
            if sb:
                buf[m].append((sb, winners))
    return buf


def score_date(date, records, settled, day_results, train, state,
               elo_before, days):
    """All methods' probabilities for one settled date."""
    drop = M.serving_drop({r['race_id']: r for r in records})
    dm = M.DayModel(date, train, drop)
    probs = {'lr_current': {}}
    for r in settled:
        probs['lr_current'][r['race_id']] = {
            k: float(v) for k, v in dm.predict(r).items()}
    scores = {}
    scores.update(_wave1(train, settled, drop, elo_before, day_results))
    scores.update(_wave2(train, settled, drop, state))
    scores.update(_wave3(train, settled, drop))
    buffers = buffers_from(days, date)
    temps = {}
    for m in ALT:
        T = fit_T(buffers[m]) if len(buffers[m]) >= 3 else 1.0
        temps[m] = T
        probs[m] = {}
        for r in settled:
            pp = softmax_T(scores[m][r['race_id']], T)
            probs[m][r['race_id']] = {str(k): float(v)
                                      for k, v in pp.items()}
    for name, members in ENSEMBLES.items():
        probs[name] = {}
        for r in settled:
            acc = {str(n): float(np.mean(
                [probs[m][r['race_id']][str(n)] for m in members]))
                for n in r['field']}
            tot = sum(acc.values())
            probs[name][r['race_id']] = {k: v / tot
                                         for k, v in acc.items()}
    return probs, scores, temps


def race_row(date, rec, probs):
    w = str(rec['winner'])
    top3 = {str(x) for x in rec['top3']}
    methods = {}
    for m in TRACKED:
        pr = probs[m][rec['race_id']]
        top1 = max(pr, key=pr.get)
        methods[m] = {'p': round(float(pr[w]), 6), 'top1': int(top1),
                      'win': 1 if top1 == w else 0,
                      'in3': 1 if top1 in top3 else 0}
    return {'date': date, 'race_id': rec['race_id'], 'winner': rec['winner'],
            'top3': rec['top3'], 'field_size': len(rec['field']),
            'methods': methods}


def _agg(rows):
    out = {}
    for m in TRACKED:
        if not rows:
            out[m] = {'races': 0, 'logloss': None, 'top1_rate': None,
                      'top3_rate': None}
            continue
        ll = float(np.mean([-math.log(max(r['methods'][m]['p'], 1e-12))
                            for r in rows]))
        out[m] = {'races': len(rows), 'logloss': round(ll, 4),
                  'top1_rate': round(float(np.mean(
                      [r['methods'][m]['win'] for r in rows])), 4),
                  'top3_rate': round(float(np.mean(
                      [r['methods'][m]['in3'] for r in rows])), 4)}
    return out


def rebuild_summary(rows, pending, skipped):
    prev = {}
    path = os.path.join(OUT, 'summary.json')
    if os.path.exists(path):
        prev = json.load(open(path))
    by_date = {}
    for r in rows:
        by_date.setdefault(r['date'], []).append(r)
    summary = {
        'kind': 'ensemble-shadow-ledger',
        'lane': 'oddsfree-nar-v2 (production) vs ensembles (shadow)',
        'composition': {
            'ensemble_all': 'simple average of all 13 methods '
                            '(production LR + 12 alternatives), '
                            'renormalised — the 2026-12-03 comparison '
                            'headline ensemble',
            'ensemble_top4': 'simple average of production LR, '
                             'Plackett-Luce, random forest and the '
                             'small transformer (the comparison\'s '
                             'leading group)',
            'methods': METHODS,
        },
        'protocol': 'walk-forward; train = production '
                    'training_records(date); serving_drop as '
                    'production; alternative temperatures fitted '
                    'on own out-of-sample scores, last 21 scored '
                    'dates; no completeness gate (as in the '
                    'comparison); production marks never modified',
        'updated_at': datetime.now(timezone.utc).isoformat(),
        'forward': {
            'dates': sorted(by_date),
            'race_days': len(by_date),
            'races': len(rows),
            'cumulative': _agg(rows),
            'by_date': {d: _agg(rs) for d, rs in sorted(by_date.items())},
        },
        'pending_results': pending,
        'skipped_no_materials': skipped,
    }
    if prev.get('verification_reference'):
        summary['verification_reference'] = prev['verification_reference']
    with open(path, 'w') as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    return summary


# ------------------------------------------------------------------
# date discovery
# ------------------------------------------------------------------

def candidate_dates(scored):
    dates = set()
    for path in glob.glob(os.path.join(NK_FORWARD, '20*')):
        d = os.path.basename(path)
        if d >= FIRST_DATE and os.path.isdir(path):
            dates.add(d)
    for path in glob.glob(os.path.join(M.data_dir(), '20*.json')):
        d = os.path.basename(path)[:-5]
        if d >= FIRST_DATE:
            dates.add(d)
    return sorted(d for d in dates if d not in scored)


def pack_dates():
    out = set()
    for path in glob.glob(os.path.join(PACKS_DIR, '*-*.json')):
        parts = os.path.basename(path)[:-5].split('-')
        if len(parts) >= 6:
            out.add('-'.join(parts[1:4]))
    return sorted(d for d in out if d >= FIRST_DATE)


# ------------------------------------------------------------------
# main run
# ------------------------------------------------------------------

def run(max_dates):
    os.makedirs(os.path.join(OUT, 'days'), exist_ok=True)
    state = ReplayState.load(os.path.join(OUT, 'state.json'))
    if state.as_of is None:
        print('no replay state; building from the results archive '
              '(one-off, slow)')
        state.advance_to(ARCHIVE_LAST)
    days = load_day_files()
    scored = {d for d, v in days.items() if v.get('origin') == 'shadow'}
    rows = []
    rows_path = os.path.join(OUT, 'rows.jsonl')
    if os.path.exists(rows_path):
        rows = [json.loads(l) for l in open(rows_path) if l.strip()]
    have_rows = {r['race_id'] for r in rows}
    pending, skipped = [], []
    cands = candidate_dates(scored)
    done = 0
    for date in cands:
        if done >= max_dates:
            break
        records = build_day_records(date)
        if records is None:
            skipped.append(date)
            continue
        races = results_day(date)
        if races is None:
            pending.append(date)
            continue
        settled, missing = attach_results(records, races)
        if missing:
            pending.append(date)
            print(f'{date}: {len(missing)} races without results; '
                  'pending')
            continue
        # replay state: advance to just before `date`, capture the
        # Elo snapshot, then process the target day itself so its
        # races carry effects / time rows for the wave-2 methods.
        state.advance_to(_prev_day(date))
        elo_before = {k: list(v) for k, v in state.elo.items()}
        state.advance_to(date)
        train = M.training_records(date)
        t0 = time.time()
        probs, scores, temps = score_date(date, records, settled,
                                          races, train, state,
                                          elo_before, days)
        day = {'date': date, 'origin': 'shadow', 'temps': temps,
               'races': {}}
        for r in settled:
            if r['race_id'] in have_rows:
                continue
            rows.append(race_row(date, r, probs))
            have_rows.add(r['race_id'])
            day['races'][r['race_id']] = {
                'winner': r['winner'], 'top3': r['top3'],
                'field': r['field'],
                'scores': {m: {str(k): float(v)
                               for k, v in scores[m][r['race_id']].items()}
                           for m in ALT}}
        with open(_day_path(date), 'w') as fh:
            json.dump(day, fh, ensure_ascii=False)
        days[date] = day
        done += 1
        print(f'{date}: {len(settled)} races scored '
              f'({time.time() - t0:.0f}s)', flush=True)
    # dates with results but no materials at all (e.g. 2026-12-01,
    # whose collection was never committed) can never be scored
    mat_dates = set(cands) | scored | set(pending)
    for d in pack_dates():
        if d not in mat_dates and d not in skipped:
            skipped.append(d)
    # persist: state, rows, pruned day files, summary
    state.save(os.path.join(OUT, 'state.json'))
    with open(rows_path, 'w') as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    keep = sorted(days)[-BUFFER_DATES:]
    for d, v in list(days.items()):
        if d not in keep and v.get('origin') == 'seed':
            os.remove(_day_path(d))
            del days[d]
    summary = rebuild_summary(rows, sorted(set(pending)),
                              sorted(set(skipped)))
    fwd = summary['forward']
    print(f"forward: {fwd['races']} races over {fwd['race_days']} days; "
          f"production logloss {fwd['cumulative']['lr_current']['logloss']} "
          f"vs ensemble_all "
          f"{fwd['cumulative']['ensemble_all']['logloss']}")
    return 0


def _prev_day(date):
    """The day before `date` as an ISO string (for advance_to's
    inclusive bound)."""
    from datetime import date as _d, timedelta
    y, m, dd = (int(x) for x in date.split('-'))
    return (_d(y, m, dd) - timedelta(days=1)).isoformat()


def init_state():
    os.makedirs(os.path.join(OUT, 'days'), exist_ok=True)
    state = ReplayState()
    state.advance_to(ARCHIVE_LAST)
    state.save(os.path.join(OUT, 'state.json'))
    print(f'state built: as_of={state.as_of}, elo horses={len(state.elo)}, '
          f'time_rows={len(state.time_rows)}, effects={len(state.effects)}')


def seed_days(preds_dir):
    """Import the comparison's own prediction files as buffer seed
    (scores only; the window's metrics live in summary.json's
    verification_reference, not in rows.jsonl)."""
    os.makedirs(os.path.join(OUT, 'days'), exist_ok=True)
    merged = {}
    for pat in ('preds/*.json', 'preds2/*.json', 'preds3/*.json'):
        for path in sorted(glob.glob(os.path.join(preds_dir, pat))):
            d = json.load(open(path))
            slot = merged.setdefault(d['date'], {'date': d['date'],
                                                 'origin': 'seed',
                                                 'races': {}})
            for rid, row in d['races'].items():
                cur = slot['races'].setdefault(
                    rid, {'winner': row['winner'], 'top3': row['top3'],
                          'field': row['field'], 'scores': {}})
                cur['scores'].update(row.get('scores') or {})
    for date, day in merged.items():
        with open(_day_path(date), 'w') as fh:
            json.dump(day, fh, ensure_ascii=False)
    print(f'seeded {len(merged)} day files '
          f'({min(merged)}..{max(merged)})')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-dates', type=int, default=4)
    ap.add_argument('--init-state', action='store_true')
    ap.add_argument('--seed-days', metavar='DIR')
    args = ap.parse_args()
    if args.init_state:
        init_state()
        return 0
    if args.seed_days:
        seed_days(args.seed_days)
        return 0
    return run(args.max_dates)


if __name__ == '__main__':
    sys.exit(main())
