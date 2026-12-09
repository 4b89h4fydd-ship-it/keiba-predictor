import json, glob, sys, itertools, numpy as np
from collections import defaultdict
sys.path.insert(0, '/home/claude/keiba-predictor/scripts')
import arvexq_owndata_features as F
U = {'3連複', 'ワイド', '馬連'}
R = []
for f in sorted(glob.glob(str(F.ARCHIVE / '*.json'))):
    d = json.load(open(f)); date = d.get('date') or f[-15:-5]
    rs = d.get('races') or {}
    for rid, r in (rs.items() if isinstance(rs, dict) else ((x.get('id'), x) for x in rs)):
        fin = [x for x in r.get('finishers') or [] if x.get('horseNumber')]
        if len(fin) < 5 or any(not x.get('winOdds') for x in fin): continue
        if not any(int(x.get('finish') or 0) == 1 for x in fin): continue
        p = r.get('payouts'); P = {}
        if isinstance(p, dict): P = {k: {str(a).replace(' ', ''): b for a, b in v.items()} for k, v in p.items() if isinstance(v, dict)}
        else:
            for x in p or []:
                if isinstance(x, dict) and x.get('type'): P.setdefault(x['type'], {})[str(x.get('combination')).replace(' ', '')] = int(x.get('amount') or 0)
        rid = str(rid); parts = rid.split('-')
        venue = parts[4] if len(parts) > 4 else r.get('track')
        q = {int(x['horseNumber']): 1 / float(x['winOdds']) for x in fin}; s = sum(q.values())
        q = {k: v / s for k, v in q.items()}
        win = next(int(x['horseNumber']) for x in fin if int(x.get('finish') or 0) == 1)
        o = sorted(q, key=lambda n: -q[n])
        R.append({'d': date, 'c': parts[0], 'v': venue, 'q': q, 'o': o, 'w': win, 'P': P, 'n': len(fin)})
dates = sorted({r['d'] for r in R}); CUT = dates[len(dates) // 2]
def pay(P, k, c): return (P.get(k) or {}).get('-'.join(map(str, sorted(c) if k in U else c)), 0) or 0
def stats(rs):
    n = len(rs)
    if not n: return None
    fav = [r for r in rs]
    st = {'n': n,
          'fav_win': np.mean([r['o'][0] == r['w'] for r in rs]),
          'fav_roi': np.mean([pay(r['P'], '単勝', [r['o'][0]]) for r in rs]) / 100,
          'logloss': -np.mean([np.log(r['q'][r['w']]) for r in rs]),
          'top3': np.mean([r['w'] in r['o'][:3] for r in rs]),
          'field': np.mean([r['n'] for r in rs])}
    for lab, lo, hi in (('1-3', 0, 3), ('4-6', 3, 6), ('7+', 6, 99)):
        b = [pay(r['P'], '単勝', [h]) for r in rs for h in r['o'][lo:hi]]
        st['roi' + lab] = np.mean(b) / 100 if b else None
    # log loss relative to a field-size-only baseline (uniform) to compare venues fairly
    st['ll_gain'] = np.mean([np.log(r['n']) + np.log(r['q'][r['w']]) for r in rs])
    return st
by = defaultdict(list)
for r in R: by[(r['c'], r['v'])].append(r)
rows = []
for (c, v), rs in sorted(by.items()):
    a = stats([r for r in rs if r['d'] < CUT]); b = stats([r for r in rs if r['d'] >= CUT]); t = stats(rs)
    rows.append((c, v, t, a, b))
print('期間', dates[0], '〜', dates[-1], '前半/後半の境', CUT, '場の数', len(rows))
print(f"{'場':8s} {'n':>5s} {'1人気勝率':>7s} {'1人気回収':>7s} {'logloss':>7s} {'対一様の情報量':>8s} {'上位3内':>6s} {'1-3回収':>6s} {'4-6回収':>6s} {'7+回収':>6s} | 前半1-3回収 後半1-3回収 (n前/後)")
for c, v, t, a, b in sorted(rows, key=lambda x: (x[0], -x[2]['n'])):
    small = (not a or not b or a['n'] < 300 or b['n'] < 300)
    print(f"{c}-{v:6s} {t['n']:5d} {t['fav_win']:7.1%} {t['fav_roi']:7.0%} {t['logloss']:7.3f} {t['ll_gain']:8.3f} {t['top3']:6.1%} {t['roi1-3']:6.0%} {t['roi4-6']:6.0%} {t['roi7+']:6.0%} | "
          + (f"{a['roi1-3']:6.0%} {b['roi1-3']:6.0%} ({a['n']}/{b['n']})" if a and b else '-') + ('  判定不能' if small else ''))
import pickle; pickle.dump((R, CUT), open('/tmp/exp/plan6_R.pkl', 'wb'))
