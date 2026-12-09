import json, glob, sys, itertools, numpy as np
from collections import defaultdict
sys.path.insert(0, '/home/claude/keiba-predictor/scripts')
import arvexq_owndata_features as F
U = {'3連複', 'ワイド', '馬連'}
RACES = {}
for f in sorted(glob.glob(str(F.ARCHIVE / '*.json'))):
    d = json.load(open(f)); date = d.get('date') or f[-15:-5]
    if date >= '2026-12-07': continue
    rs = d.get('races') or {}
    for rid, r in (rs.items() if isinstance(rs, dict) else ((x.get('id'), x) for x in rs)):
        fin = [x for x in r.get('finishers') or [] if x.get('horseNumber')]
        if len(fin) < 5 or any(not x.get('winOdds') for x in fin): continue
        p = r.get('payouts'); P = {}
        if isinstance(p, dict): P = {k: {str(a).replace(' ', ''): b for a, b in v.items()} for k, v in p.items() if isinstance(v, dict)}
        else:
            for x in p or []:
                if isinstance(x, dict) and x.get('type'): P.setdefault(x['type'], {})[str(x.get('combination')).replace(' ', '')] = int(x.get('amount') or 0)
        if not P.get('単勝'): continue
        q = {int(x['horseNumber']): 1 / float(x['winOdds']) for x in fin}
        s = sum(q.values())
        RACES[str(rid)] = {'date': date, 'c': 'jra' if str(rid).startswith('jra') else 'nar',
                           'mkt': {n: v / s for n, v in q.items()}, 'pay': P}
orig = {}
for d, rid, field, p in json.load(open('' + __import__('os').environ.get('ORIG_PROBS', '/tmp/exp/big_out.json') + '')):
    s = sum(p); orig[rid] = {int(n): v / s for n, v in zip(field, p)}
def pay(P, kind, c):
    return (P.get(kind) or {}).get('-'.join(map(str, sorted(c) if kind in U else c)), 0) or 0
def shape(pr):
    v = sorted(pr.values(), reverse=True) + [0, 0, 0]
    if v[0] >= .40 and v[0] - v[1] >= .15: return 'A'
    if v[0] + v[1] >= .55 and v[1] - v[2] >= .08: return 'B'
    return 'C'
def tickets(sh, o):
    a, b, c = o[0], o[1], o[2]
    if sh == 'A':
        return [('単勝', [a], 3000), ('複勝', [a], 3000), ('ワイド', [a, b], 1000), ('ワイド', [a, c], 1000), ('馬連', [a, b], 1000), ('3連複', [a, b, c], 1000)]
    if sh == 'B':
        return [('単勝', [a], 2000), ('複勝', [a], 2000), ('ワイド', [a, b], 3000), ('馬連', [a, b], 3000)]
    return [('3連複', list(t), 1000) for t in itertools.combinations(o[:5], 3)]
def run(src, circ, plan):
    """plan: 'rule' / 'rule_skipC' / 'control'"""
    rows = []
    for rid, r in RACES.items():
        if r['c'] != circ: continue
        pr = r['mkt'] if src == 'mkt' else orig.get(rid)
        if not pr or len(pr) < 5: continue
        o = sorted(pr, key=lambda n: -pr[n]); sh = shape(pr)
        use = 'A' if plan == 'control' else sh
        if plan == 'rule_skipC' and sh == 'C': continue
        tk = tickets(use, o)
        by = defaultdict(lambda: [0, 0])
        for k, c, amt in tk:
            by[k][0] += amt; by[k][1] += pay(r['pay'], k, c) * amt / 100
        st = sum(v[0] for v in by.values()); bk = sum(v[1] for v in by.values())
        rows.append({'d': r['date'], 'sh': sh, 'st': st, 'bk': bk, 'by': dict(by)})
    rows.sort(key=lambda x: x['d'])
    return rows
def summ(rows):
    if not rows: return None
    st = sum(x['st'] for x in rows); bk = sum(x['bk'] for x in rows)
    zero = np.mean([x['bk'] == 0 for x in rows])
    streak = mx = 0
    for x in rows:
        streak = streak + 1 if x['bk'] == 0 else 0; mx = max(mx, streak)
    bal = np.cumsum([x['bk'] - x['st'] for x in rows]); low = bal.min()
    by = defaultdict(lambda: [0, 0])
    for x in rows:
        for k, (a, b) in x['by'].items(): by[k][0] += a; by[k][1] += b
    return {'n': len(rows), 'roi': bk / st, 'zero': zero, 'streak': mx, 'low': low,
            'by': {k: round(b / a, 3) for k, (a, b) in by.items()}}
out = {}
for src in ('mkt', 'orig'):
    for circ in ('jra', 'nar'):
        base = run(src, circ, 'control')
        if not base: continue
        dates = sorted({x['d'] for x in base}); cut = dates[len(dates) // 2]
        for plan in ('control', 'rule', 'rule_skipC'):
            rows = base if plan == 'control' else run(src, circ, plan)
            res = {'all': summ(rows), '前半': summ([x for x in rows if x['d'] < cut]), '後半': summ([x for x in rows if x['d'] >= cut])}
            if plan != 'control':
                for s in 'ABC': res['形' + s] = summ([x for x in rows if x['sh'] == s])
            out[(src, circ, plan)] = res
        out[(src, circ, 'range')] = (dates[0], dates[-1], cut)
import pickle; pickle.dump(out, open('/tmp/exp/plan4_out.pkl', 'wb'))
for k, v in out.items():
    if k[2] == 'range': print(k, v); continue
    print(k)
    for kk, s in v.items():
        if s: print(f"   {kk:6s} n{s['n']:6d} 回収{s['roi']:.1%} 全滅{s['zero']:.1%} 最長連敗{s['streak']} 残高最低{s['low']:,.0f} 券種{s['by']}")
