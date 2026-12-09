import pickle, numpy as np, sys
from collections import defaultdict
exec(open('scripts/arvexq_plan6_venue_market.py').read().split("dates = sorted")[0].split("R = []")[0])
R, CUT = pickle.load(open('/tmp/exp/plan6_R.pkl', 'rb'))
def pay(P, k, c): return (P.get(k) or {}).get('-'.join(map(str, sorted(c) if k in U else c)), 0) or 0
def shape(q):
    v = sorted(q.values(), reverse=True)
    if v[0] >= .40 and v[0] - v[1] >= .15: return 'A'
    if v[0] + v[1] >= .55 and v[1] - v[2] >= .08: return 'B'
    return 'C'
def tk(sh, o):
    a, b, c = o[:3]
    if sh == 'A': return [('単勝', [a], 3000), ('複勝', [a], 3000), ('ワイド', [a, b], 1000), ('ワイド', [a, c], 1000), ('馬連', [a, b], 1000), ('3連複', [a, b, c], 1000)]
    return [('単勝', [a], 2000), ('複勝', [a], 2000), ('ワイド', [a, b], 3000), ('馬連', [a, b], 3000)]
def sim(rs):
    w = np.mean([pay(r['P'], '単勝', [r['o'][0]]) for r in rs]) / 100
    p = np.mean([pay(r['P'], '複勝', [r['o'][0]]) for r in rs]) / 100
    st = bk = 0
    for r in rs:
        sh = shape(r['q'])
        if sh == 'C': continue
        for k, c, a in tk(sh, r['o']): st += a; bk += pay(r['P'], k, c) * a / 100
    return w, p, (bk / st if st else None), len(rs)
by = defaultdict(list)
for r in R: by[(r['c'], r['v'])].append(r)
first = {k: [r for r in v if r['d'] < CUT] for k, v in by.items()}
second = {k: [r for r in v if r['d'] >= CUT] for k, v in by.items()}
ok = [k for k in by if len(first[k]) >= 300 and len(second[k]) >= 300 and k[1] != 'code65']
def roi13(rs): return np.mean([pay(r['P'], '単勝', [h]) for r in rs for h in r['o'][:3]]) / 100
def llg(rs): return np.mean([np.log(r['n']) + np.log(r['q'][r['w']]) for r in rs])
print('判定できる場', len(ok), '（ばんえいcode65は除外）')
for lab, key in (('前半の1〜3番人気回収率が高い順', lambda k: -roi13(first[k])), ('前半の市場精度が低い順(甘い)', lambda k: llg(first[k]))):
    pick = sorted(ok, key=key)[:3]
    print('==', lab, '→ 選んだ場', [k[1] for k in pick])
    for k in pick:
        a = sim(first[k]); b = sim(second[k])
        print(f'   {k[0]}-{k[1]} 前半 単{a[0]:.0%} 複{a[1]:.0%} 混戦見送り{a[2]:.0%} | 後半 単{b[0]:.0%} 複{b[1]:.0%} 混戦見送り{b[2]:.0%} (n{b[3]})')
for c in ('jra', 'nar'):
    rs = [r for k in ok if k[0] == c for r in second[k]]
    s = sim(rs); print(f'   参考 {c} 判定できる場すべて 後半 単{s[0]:.0%} 複{s[1]:.0%} 混戦見送り{s[2]:.0%} (n{s[3]})')
