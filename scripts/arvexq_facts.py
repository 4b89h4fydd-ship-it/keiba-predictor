#!/usr/bin/env python3
"""自前の事実モデル（2026-12-12, owner: 「データを土台に」「結果の事実だけ」）.

Every feature comes from the results archive only
(rewrite/data/research/results/<date>.json: finish, time, margin by
time, corner positions, last 3F, frame, carried weight, jockey,
trainer, going) - no newspaper marks, no third-party indices, no
odds. The same code builds the research dataset and the morning
prediction, so what was validated is what runs.

State is built day by day and only updated after a day is complete,
so a race never sees its own day's results.

Morning use: body weight is announced about an hour before the off,
so the morning model never uses it (FEATS_MORNING).
"""
from __future__ import annotations

import collections
import glob
import json
import math
import os
import re
from datetime import date as _date

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVE = os.path.join(ROOT, "rewrite", "data", "research", "results")
HEAVY = {"重", "不良"}

FEATS = ['runs', 'debut', 'gap', 'fig_last', 'fig_avg3', 'fig_best5', 'fig_best_all', 'fig_vs_field',
         'fin_last', 'fin_avg3', 'behind_last', 'behind_avg3', 'resid_last', 'resid_avg3', 'hidden_avg3',
         'l3_last', 'l3_avg3', 'early', 'early_x_fronts', 'fronts', 'class_last', 'class_chg', 'same_n',
         'same_fig', 'same_fin', 'track_fig', 'heavy_adv', 'surf_chg', 'dist_chg', 'dist_from_best',
         'frame_adv', 'jock_wr', 'jock_trk_wr', 'trn_wr', 'jock_upgrade', 'jock_chg', 'cw_rel', 'cw_chg',
         'bw_chg', 'bw_abs', 'h2h', 'h2h_n', 'field']
FEATS_MORNING = [f for f in FEATS if f not in ("bw_chg", "bw_abs")]


def _dnum(s: str) -> int:
    return _date.fromisoformat(s).toordinal()


def _pct(r, n):
    return (r - 1) / (n - 1) if n > 1 else 0.5


def _med(L):
    return float(np.median(L[-80:])) if len(L) >= 5 else None


def _fb(f, n):
    return min(int((f - 1) / max(n, 1) * 4), 3)


def archive_days(before: str | None = None) -> list[str]:
    days = sorted(os.path.basename(f)[:10] for f in glob.glob(os.path.join(ARCHIVE, "*.json")))
    return [d for d in days if before is None or d < before]


def load_day(day: str) -> dict:
    try:
        with open(os.path.join(ARCHIVE, f"{day}.json"), encoding="utf-8") as f:
            return json.load(f).get("races") or {}
    except (OSError, ValueError):
        return {}


def usable_race(rid: str, r: dict) -> bool:
    return "帯広" not in rid and r.get("surface") not in (None, "障害") and bool(r.get("distance"))


class FactsState:
    """Running history built from the archive, one complete day at a time."""

    def __init__(self):
        self.hist = collections.defaultdict(list)
        self.jock = collections.defaultdict(lambda: [0, 0])
        self.jtr = collections.defaultdict(lambda: [0, 0])
        self.trn = collections.defaultdict(lambda: [0, 0])
        self.parT = collections.defaultdict(list)
        self.parE = collections.defaultdict(list)
        self.frame = collections.defaultdict(lambda: [0, 0])
        self.expfin = collections.defaultdict(lambda: [0.0, 0])
        self.through = None

    # ---------------------------------------------------------- features
    def race_features(self, rid: str, race: dict, runners: list[dict], day: str) -> np.ndarray:
        """Rows in `runners` order. A runner needs name, horseNumber,
        frameNumber, carriedWeight, jockey, trainer (archive spelling)
        and, if known, bodyWeightChange."""
        dn = _dnum(day)
        circ = rid[:3]
        trk = race.get("track")
        surf = race.get("surface")
        dist = race.get("distance")
        cond = race.get("condition")
        n = len(runners)
        hist = self.hist
        names = [x["name"] for x in runners]

        def early_avg(nm):
            v = [h['c1'] for h in hist.get(nm, [])[-5:] if h['c1'] is not None]
            return np.mean(v) if v else None
        ea = [early_avg(nm) for nm in names]
        fronts = sum(1 for v in ea if v is not None and v < 0.25)
        cws = [x.get('carriedWeight') for x in runners if isinstance(x.get('carriedWeight'), (int, float))]
        cwm = np.mean(cws) if cws else None

        def bestfig(nm):
            v = [h['fig'] for h in hist.get(nm, [])[-6:] if h['fig'] is not None]
            return max(v) if v else None
        bf = [bestfig(nm) for nm in names]
        bfs = sorted([v for v in bf if v is not None], reverse=True)
        fieldstr = np.mean(bfs[:3]) if bfs else np.nan
        rows = []
        for x, eav, bfi in zip(runners, ea, bf):
            H = hist.get(x['name'], [])
            last = H[-1] if H else None
            L3 = H[-3:]
            L5 = H[-5:]

            def avg(k, L):
                v = [h[k] for h in L if h.get(k) is not None]
                return float(np.mean(v)) if v else np.nan

            def mx(k, L):
                v = [h[k] for h in L if h.get(k) is not None]
                return float(max(v)) if v else np.nan
            d = {}
            d['runs'] = min(len(H), 40)
            d['debut'] = float(not H)
            d['gap'] = math.log1p(dn - last['dn']) if last else np.nan
            d['fig_last'] = last['fig'] if last and last['fig'] is not None else np.nan
            d['fig_avg3'] = avg('fig', L3)
            d['fig_best5'] = mx('fig', L5)
            d['fig_best_all'] = mx('fig', H[-15:])
            d['fig_vs_field'] = (bfi - fieldstr) if bfi is not None and not np.isnan(fieldstr) else np.nan
            d['fin_last'] = last['fp'] if last else np.nan
            d['fin_avg3'] = avg('fp', L3)
            d['behind_last'] = last['behind'] if last else np.nan
            d['behind_avg3'] = avg('behind', L3)
            d['resid_last'] = last['resid'] if last and last['resid'] is not None else np.nan
            d['resid_avg3'] = avg('resid', L3)
            d['hidden_avg3'] = avg('hidden', L5)
            d['l3_last'] = last['l3r'] if last and last['l3r'] is not None else np.nan
            d['l3_avg3'] = avg('l3r', L3)
            d['early'] = eav if eav is not None else np.nan
            d['early_x_fronts'] = (eav * fronts) if eav is not None else np.nan
            d['fronts'] = fronts
            d['class_last'] = last['fstr'] if last and last.get('fstr') is not None else np.nan
            d['class_chg'] = (fieldstr - last['fstr']) if last and last.get('fstr') is not None and not np.isnan(fieldstr) else np.nan
            same = [h for h in H if h['surf'] == surf and dist and abs(h['dist'] - dist) <= 200]
            d['same_n'] = min(len(same), 20)
            d['same_fig'] = avg('fig', same[-5:])
            d['same_fin'] = avg('fp', same[-5:])
            st = [h for h in H if h['trk'] == trk and h['surf'] == surf]
            d['track_fig'] = avg('fig', st[-5:])
            if cond in HEAVY:
                hv = [h for h in H if h['cond'] in HEAVY]
                d['heavy_adv'] = (avg('fig', hv[-5:]) - avg('fig', H[-8:])) if hv else np.nan
            else:
                d['heavy_adv'] = np.nan
            d['surf_chg'] = float(last['surf'] != surf) if last else np.nan
            d['dist_chg'] = (dist - last['dist']) / 400 if last and dist else np.nan
            bestrun = max([h for h in H[-10:] if h['fig'] is not None], key=lambda h: h['fig'], default=None)
            d['dist_from_best'] = abs(dist - bestrun['dist']) / 400 if bestrun and dist else np.nan
            fr = self.frame[(trk, surf, dist, _fb(x.get('frameNumber') or 1, 8))]
            d['frame_adv'] = (fr[1] + 0.3 * 20) / (fr[0] + 20)
            j = self.jock[(circ, x.get('jockey'))]
            d['jock_wr'] = (j[1] + 0.08 * 40) / (j[0] + 40)
            jt = self.jtr[(trk, x.get('jockey'))]
            d['jock_trk_wr'] = (jt[1] + 0.08 * 30) / (jt[0] + 30)
            t = self.trn[(circ, x.get('trainer'))]
            d['trn_wr'] = (t[1] + 0.08 * 40) / (t[0] + 40)
            if last:
                jo = self.jock[(circ, last['jockey'])]
                d['jock_upgrade'] = d['jock_wr'] - (jo[1] + 0.08 * 40) / (jo[0] + 40)
                d['jock_chg'] = float(last['jockey'] != x.get('jockey'))
            else:
                d['jock_upgrade'] = np.nan
                d['jock_chg'] = np.nan
            cw = x.get('carriedWeight')
            d['cw_rel'] = (cw - cwm) if isinstance(cw, (int, float)) and cwm else np.nan
            d['cw_chg'] = (cw - last['cw']) if last and isinstance(cw, (int, float)) and last.get('cw') else np.nan
            bw = x.get('bodyWeightChange')
            d['bw_chg'] = bw if isinstance(bw, (int, float)) else np.nan
            d['bw_abs'] = abs(bw) if isinstance(bw, (int, float)) else np.nan
            ah = tot = 0
            for h in H[-12:]:
                for o, of in h['others'].items():
                    if o in names:
                        tot += 1
                        ah += h['fin'] < of
            d['h2h'] = (ah + 1) / (tot + 2) if tot else np.nan
            d['h2h_n'] = tot
            d['field'] = n
            rows.append([d[k] for k in FEATS])
        return np.array(rows, float)

    # ------------------------------------------------------------ update
    def update_day(self, day: str, races: dict):
        todays = []
        for rid, r in sorted(races.items()):
            if not usable_race(rid, r):
                continue
            fins = [x for x in r.get('finishers') or [] if isinstance(x, dict) and x.get('name') and x.get('horseNumber')]
            valid = [x for x in fins if isinstance(x.get('finish'), int) and x['finish'] > 0]
            if len(valid) < 5 or len(fins) < 5:
                continue
            todays.append((rid, r, fins, valid, rid[:3], (r.get('track'), r['surface'], r['distance']), r.get('condition')))
        devs = collections.defaultdict(list)
        racefacts = []
        for rid, r, fins, valid, circ, key, cond in todays:
            trk, surf, dist = key
            w = [x for x in valid if x['finish'] == 1]
            if not w or not isinstance(w[0].get('timeSeconds'), (int, float)):
                racefacts.append(None)
                continue
            wt = w[0]['timeSeconds'] / dist * 1000
            p = _med(self.parT[key])
            if p is not None:
                devs[(trk, surf)].append(wt - p)
            racefacts.append(wt)
        variant = {k: float(np.median(v)) for k, v in devs.items() if len(v) >= 2}
        for (rid, r, fins, valid, circ, key, cond), wt in zip(todays, racefacts):
            trk, surf, dist = key
            nv = len(valid)
            p = _med(self.parT[key])
            var = variant.get((trk, surf), 0.0)
            ws = [x for x in valid if x['finish'] == 1]
            if not ws:
                continue
            w = ws[0]
            wl3 = w.get('last3FSeconds')
            early_w = ((w['timeSeconds'] - wl3) / (dist - 600) * 1000) if isinstance(wl3, (int, float)) and dist > 700 and isinstance(w.get('timeSeconds'), (int, float)) else None
            pe = _med(self.parE[key])
            pace = (pe - early_w) if (pe is not None and early_w is not None) else None
            pb = 0 if pace is None else (2 if pace > 0.3 else (0 if pace < -0.3 else 1))
            l3 = [x.get('last3FSeconds') if isinstance(x.get('last3FSeconds'), (int, float)) else None for x in valid]
            l3s = sorted(v for v in l3 if v)
            bfs = sorted([max([h['fig'] for h in self.hist[x['name']][-6:] if h['fig'] is not None], default=-999) for x in valid], reverse=True)
            bfs = [b for b in bfs if b > -999]
            fstr = float(np.mean(bfs[:3])) if bfs else None
            others = {x['name']: x['finish'] for x in valid}
            for x, lv in zip(valid, l3):
                t = x.get('timeSeconds')
                fig = None
                behind = None
                if isinstance(t, (int, float)):
                    behind = (t - w['timeSeconds']) / dist * 1000 if isinstance(w.get('timeSeconds'), (int, float)) else None
                    if p is not None:
                        fig = -((t / dist * 1000) - p - var) * 10
                cp = x.get('cornerPositions') or []
                c1 = _pct(cp[0], nv) if cp and isinstance(cp[0], int) else None
                fp = _pct(x['finish'], nv)
                l3r = (l3s.index(lv) / (len(l3s) - 1)) if lv and len(l3s) > 1 else None
                posb = None if c1 is None else min(int(c1 * 4), 3)
                e = self.expfin[(posb, pb)] if posb is not None else None
                resid = ((e[0] / e[1]) - fp) if e and e[1] >= 30 else None
                hidden = float(l3r is not None and l3r <= 0.2 and fp >= 0.4) if l3r is not None else None
                self.hist[x['name']].append(dict(dn=_dnum(day), fin=x['finish'], fp=fp, fig=fig, behind=behind, resid=resid, hidden=hidden,
                                                 l3r=l3r, c1=c1, dist=dist, surf=surf, trk=trk, cond=cond, jockey=x.get('jockey'), trainer=x.get('trainer'), cw=x.get('carriedWeight'), fstr=fstr,
                                                 others={k: v for k, v in others.items() if k != x['name']}))
                if posb is not None:
                    e = self.expfin[(posb, pb)]
                    e[0] += fp
                    e[1] += 1
                fr = self.frame[(trk, surf, dist, _fb(x.get('frameNumber') or 1, 8))]
                fr[0] += 1
                fr[1] += x['finish'] <= 3
                j = self.jock[(circ, x.get('jockey'))]
                j[0] += 1
                j[1] += x['finish'] == 1
                jt = self.jtr[(trk, x.get('jockey'))]
                jt[0] += 1
                jt[1] += x['finish'] == 1
                tr = self.trn[(circ, x.get('trainer'))]
                tr[0] += 1
                tr[1] += x['finish'] == 1
            if wt is not None:
                self.parT[key].append(wt - var)
            if early_w is not None:
                self.parE[key].append(early_w)
        self.through = day


def build_dataset(before: str | None = None, keep_odds: bool = True):
    """(races, state): every archived race before `before` with its
    feature rows, winner flags and (for evaluation only) odds/payouts;
    the state is complete through the last archived day < before."""
    st = FactsState()
    out = []
    for day in archive_days(before):
        rs = load_day(day)
        for rid, r in sorted(rs.items()):
            if not usable_race(rid, r):
                continue
            fins = [x for x in r.get('finishers') or [] if isinstance(x, dict) and x.get('name') and x.get('horseNumber')]
            valid = [x for x in fins if isinstance(x.get('finish'), int) and x['finish'] > 0]
            if len(valid) < 5 or len(fins) < 5:
                continue
            win = np.array([x.get('finish') == 1 for x in fins], float)
            if win.sum() != 1:
                continue
            X = st.race_features(rid, r, fins, day)
            rec = dict(rid=rid, date=day, circ=rid[:3], X=X, win=win,
                       top3=np.array([isinstance(x.get('finish'), int) and 1 <= x['finish'] <= 3 for x in fins], float),
                       nums=np.array([int(x['horseNumber']) for x in fins]))
            if keep_odds:
                o = [x.get('winOdds') for x in fins]
                rec['odds'] = np.array([v if isinstance(v, (int, float)) else np.nan for v in o], float)
                pay = {(p['type'], p['combination']): p['amount'] for p in r.get('payouts') or []}
                rec['plpay'] = np.array([pay.get(('複勝', str(x['horseNumber'])), 0) for x in fins], float)
            out.append(rec)
        st.update_day(day, rs)
    return out, st


# --------------------------------------------------------------- names

_REGION = re.compile(r"^(美浦|栗東|地方|海外|[^\s]{1,3})\s+")


def _squeeze(s) -> str:
    """NFKC, no spaces, no leading initial such as 「R.」「C.」「Ｍ．」."""
    import unicodedata
    t = unicodedata.normalize("NFKC", str(s or ""))
    t = re.sub(r"^[A-Za-z]\s*[.．]\s*", "", t)
    return re.sub(r"[\s　]", "", t)


class NameMap:
    """Race-card spelling -> archive spelling for jockeys and trainers.

    Cards write 「武藤 雅」「武藤 善則」, the archive 「武藤」「美浦 武藤」;
    NAR cards 「栗原大」, the archive 「栗原大河」. Learned from cards and
    results of the same races (majority, so a late jockey change does
    not poison it); an unseen card name falls back to the unique archive
    name whose squeezed form starts with, or is a prefix of, the card's
    surname+initials. No unique match -> None (treated as unknown)."""

    def __init__(self):
        self.learned = {"jockey": collections.defaultdict(collections.Counter),
                        "trainer": collections.defaultdict(collections.Counter)}
        self.known = {"jockey": collections.defaultdict(set), "trainer": collections.defaultdict(set)}

    def observe(self, circ, role, card_name, arch_name):
        if card_name and arch_name:
            self.learned[role][(circ, card_name)][arch_name] += 1

    def know(self, circ, role, arch_name):
        if arch_name:
            self.known[role][circ].add(arch_name)

    def map(self, circ, role, card_name):
        if not card_name:
            return None
        c = self.learned[role].get((circ, card_name))
        if c:
            top, cnt = c.most_common(1)[0]
            if cnt >= 2 and cnt >= 0.6 * sum(c.values()):
                return top
        known = self.known[role][circ]
        if card_name in known:
            return card_name
        sq = _squeeze(card_name)
        for a in known:
            if _squeeze(a) == sq:
                return a
        parts = str(card_name).split()
        # surname + first letter of given name, the archive's usual short form
        short = _squeeze(parts[0] + (parts[1][:1] if len(parts) > 1 else "")) if parts else sq
        cands = set()
        for a in known:
            core = _squeeze(_REGION.sub("", a)) if role == "trainer" else _squeeze(a)
            if core and (core == sq or core.startswith(sq) or sq.startswith(core) or core == short
                         or (parts and core == _squeeze(parts[0]))):
                cands.add(a)
        if len(cands) == 1:
            return next(iter(cands))
        # prefer the exact surname+initial form when several share a surname
        exact = [a for a in cands if (_squeeze(_REGION.sub("", a)) if role == "trainer" else _squeeze(a)) == short]
        return exact[0] if len(exact) == 1 else None
