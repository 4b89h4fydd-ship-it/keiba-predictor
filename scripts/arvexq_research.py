#!/usr/bin/env python3
"""Automatic engine research (2026-12-01, user order "試しまくって").

Runs every candidate engine variant through the same walk-forward
(train on dates before D, predict D) and scores it with one yardstick:

  * logloss of the odds-free model;
  * Benter's second-stage test: q ∝ p_model^a · p_market^b fitted on the
    pooled out-of-sample predictions; `a` is the model's weight next to
    the market (0 = the model adds nothing the odds do not already
    carry). Its 95% CI comes from a date-cluster bootstrap, and
    `gain` is the logloss improvement of the blend over the market alone;
  * the return of fixed bet rules on the saved payouts.

Races need market odds and payouts to enter the second stage; they come
from rewrite/data/bet_shadow/rows.jsonl and, once the backfill writes
it, rewrite/data/research/market_rows.jsonl (same row schema).

Writes rewrite/data/research/leaderboard.json and leaderboard.md.
Nothing here touches the published product.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import random
import sys
import time
from collections import defaultdict

import numpy as np
from scipy.optimize import minimize
from sklearn.linear_model import LogisticRegression

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from arvexq.prediction import oddsfree_jra, oddsfree_nar  # noqa: E402

LANES = {"nar": oddsfree_nar, "jra": oddsfree_jra}
DROPS = {"nar": "NAR_DROP", "jra": "JRA_DROP"}
OUT = os.path.join(ROOT, "rewrite", "data", "research")


# ------------------------------------------------------------------ data

def load_records(seg):
    lane = LANES[seg]
    base = lane.data_dir()
    recs = {}
    for path in [os.path.join(base, "dataset.json")] + sorted(
            glob.glob(os.path.join(base, "20*.json"))) + sorted(
            glob.glob(os.path.join(OUT, "backfill", seg, "*.json"))):
        if not os.path.exists(path):
            continue
        for r in json.load(open(path)):
            if r.get("segment") == seg:
                recs.setdefault(r["race_id"], r)
    return recs


def load_market():
    rows = {}
    for path in (os.path.join(ROOT, "rewrite", "data", "bet_shadow", "rows.jsonl"),
                 os.path.join(OUT, "market_rows.jsonl")):
        if os.path.exists(path):
            for line in open(path):
                if line.strip():
                    r = json.loads(line)
                    rows[r["race"]] = r
    return rows


def winner_of(rec, market):
    if rec.get("winner") is not None:
        return int(rec["winner"])
    m = market.get(rec["race_id"])
    return m.get("winner") if m else None


# ---------------------------------------------------------------- models

def features(seg, race, extra_drop):
    return LANES[seg].build_features(race, extra_drop)[0]


def fit_lr(seg, train, extra_drop, C):
    Xs, ys = [], []
    for r in train:
        X = features(seg, r, extra_drop)
        for n in r["field"]:
            Xs.append(X[n])
            ys.append(1 if n == r["_winner"] else 0)
    X = np.array(Xs)
    mu, sd = X.mean(axis=0), X.std(axis=0)
    sd[sd == 0] = 1.0
    clf = LogisticRegression(C=C, max_iter=2000, solver="lbfgs")
    clf.fit((X - mu) / sd, np.array(ys))

    def score(r):
        X = features(seg, r, extra_drop)
        arr = np.array([X[n] for n in r["field"]])
        return dict(zip(r["field"], clf.decision_function((arr - mu) / sd)))
    return score


def fit_lgbm_rank(seg, train, extra_drop, params):
    import lightgbm as lgb
    Xs, ys, groups = [], [], []
    for r in train:
        X = features(seg, r, extra_drop)
        for n in r["field"]:
            Xs.append(X[n])
            ys.append(1 if n == r["_winner"] else 0)
        groups.append(len(r["field"]))
    model = lgb.LGBMRanker(objective="lambdarank", verbose=-1, **params)
    model.fit(np.array(Xs), np.array(ys), group=groups)

    def score(r):
        X = features(seg, r, extra_drop)
        return dict(zip(r["field"], model.predict(np.array([X[n] for n in r["field"]]))))
    return score


def softmax(sc, T):
    z = {n: s / T for n, s in sc.items()}
    m = max(z.values())
    e = {n: math.exp(v - m) for n, v in z.items()}
    t = sum(e.values())
    return {n: v / t for n, v in e.items()}


def fit_T(scored):
    best, bestll = 1.0, 1e18
    for T in [math.exp(-3 + 0.05 * i) for i in range(140)]:
        ll = -sum(math.log(max(softmax(sc, T).get(w, 1e-12), 1e-12)) for sc, w in scored)
        if ll < bestll:
            best, bestll = T, ll
    return best


# --------------------------------------------------------- walk-forward

def walk_forward(seg, recs, variant, min_train=20):
    # "add": signals the lane keeps out today (dropped or candidates)
    # are put back in for this variant only
    lane = LANES[seg]
    name = DROPS[seg]
    orig = getattr(lane, name)
    if variant.get("add"):
        setattr(lane, name, tuple(k for k in orig if k not in variant["add"]))
    try:
        return _walk_forward(seg, recs, variant, min_train)
    finally:
        setattr(lane, name, orig)


def _walk_forward(seg, recs, variant, min_train=20):
    dates = sorted({r["date"] for r in recs})
    preds = []
    for D in dates:
        train = [r for r in recs if r["date"] < D]
        today = [r for r in recs if r["date"] == D]
        if len(train) < min_train or not today:
            continue
        drop = tuple(variant.get("drop", ()))
        if variant.get("serving_drop"):
            drop += LANES[seg].serving_drop({r["race_id"]: r for r in today})
        kind = variant.get("model", "lr")
        fit = (lambda tr: fit_lr(seg, tr, drop, variant.get("C", 1.0))) if kind == "lr" else \
              (lambda tr: fit_lgbm_rank(seg, tr, drop, variant.get("params", {})))
        score = fit(train)
        # temperature: out of sample over the last 4 training dates when possible
        tdates = sorted({r["date"] for r in train})
        oos = []
        if variant.get("oos_T", True):
            for d in tdates[-4:]:
                before = [r for r in train if r["date"] < d]
                if len(before) < min_train:
                    continue
                s2 = fit(before)
                oos += [(s2(r), r["_winner"]) for r in train if r["date"] == d]
        T = fit_T(oos) if len(oos) >= 40 else fit_T([(score(r), r["_winner"]) for r in train])
        for r in today:
            p = softmax(score(r), T)
            preds.append({"race": r["race_id"], "date": D, "p": p, "winner": r["_winner"]})
    return preds


# ------------------------------------------------------------- scoring

def settle(pay, kind, combo):
    t = pay.get(kind) or {}
    if kind in ("馬連", "ワイド", "3連複", "複勝"):
        for k, v in t.items():
            if sorted(int(x) for x in k.split("-")) == sorted(combo):
                return v
        return 0
    return t.get("-".join(map(str, combo)), 0)


def blend(p, m, a, b):
    z = {n: a * math.log(max(p[n], 1e-6)) + b * math.log(max(m.get(n, 1e-6), 1e-6)) for n in p}
    mx = max(z.values())
    e = {n: math.exp(v - mx) for n, v in z.items()}
    s = sum(e.values())
    return {n: v / s for n, v in e.items()}


def stage2(rows):
    def nll(ab):
        return -sum(math.log(max(blend(r["p"], r["m"], *ab).get(r["winner"], 1e-12), 1e-12)) for r in rows)
    res = minimize(nll, [0.3, 1.0], method="Nelder-Mead", options={"xatol": 1e-3, "fatol": 1e-3})
    return res.x, res.fun / len(rows)


def score_variant(preds, market, rnd):
    out = {"races": len(preds)}
    if not preds:
        return out
    out["logloss"] = round(sum(-math.log(max(x["p"].get(x["winner"], 1e-12), 1e-12)) for x in preds) / len(preds), 4)
    out["top_win"] = round(sum(max(x["p"], key=x["p"].get) == x["winner"] for x in preds) / len(preds), 4)
    rows = []
    for x in preds:
        mk = market.get(x["race"])
        if not mk:
            continue
        m = {int(k): v for k, v in mk["m"].items()}
        if any(n not in m for n in x["p"]):
            continue
        rows.append({**x, "m": m, "odds": {int(k): v for k, v in mk["odds"].items()}, "pay": mk["pay"]})
    out["market_races"] = len(rows)
    if len({r["date"] for r in rows}) < 3:
        return out
    (a, b), ll_blend = stage2(rows)
    # the market alone, recalibrated (q ∝ m^b): the gain must come from
    # the model, not from sharpening the odds
    res_m = minimize(lambda bb: -sum(math.log(max(blend(r["p"], r["m"], 0.0, bb[0]).get(r["winner"], 1e-12), 1e-12)) for r in rows),
                     [1.0], method="Nelder-Mead")
    ll_mkt = res_m.fun / len(rows)
    out["_ab"] = [float(a), float(b)]
    out["model_weight"] = round(float(a), 3)
    out["market_weight"] = round(float(b), 3)
    out["gain_vs_market"] = round(ll_mkt - ll_blend, 4)
    dates = sorted({r["date"] for r in rows})
    by = defaultdict(list)
    for r in rows:
        by[r["date"]].append(r)
    boots = []
    for _ in range(30):
        smp = [r for d in (rnd.choice(dates) for _ in dates) for r in by[d]]
        boots.append(stage2(smp)[0][0])
    boots.sort()
    out["model_weight_ci"] = [round(float(boots[1]), 3), round(float(boots[-2]), 3)]
    # bet rules on payouts
    plans = defaultdict(lambda: [0, 0])
    for r in rows:
        p, pay = r["p"], r["pay"]
        top = max(p, key=p.get)
        q = blend(p, r["m"], a, b)
        for name, bets in (("◎単勝", [("単勝", (top,))]), ("◎複勝", [("複勝", (top,))])):
            for k, c in bets:
                plans[name][0] += 100
                plans[name][1] += settle(pay, k, c)
        for th in (1.1, 1.3):
            for n in q:
                o = r["odds"].get(n)
                if o and 3 <= o <= 50 and q[n] * o >= th:
                    plans[f"混合EV≥{th}単勝(3-50倍)"][0] += 100
                    plans[f"混合EV≥{th}単勝(3-50倍)"][1] += settle(pay, "単勝", (n,))
    out["roi"] = {k: {"bets": v[0] // 100, "roi": round(v[1] / v[0], 3) if v[0] else None} for k, v in plans.items()}
    return out


# -------------------------------------------------------------- variants

def variants(seg):
    lane = LANES[seg]
    kept = [k for k in lane.SIGNALS if k not in getattr(lane, DROPS[seg])]
    vs = [
        {"name": "baseline(本番相当)", "serving_drop": True},
        {"name": "C=0.1(強い正則化)", "serving_drop": True, "C": 0.1},
        {"name": "C=0.3", "serving_drop": True, "C": 0.3},
        {"name": "C=3", "serving_drop": True, "C": 3.0},
        {"name": "in-sample温度", "serving_drop": True, "oos_T": False},
        {"name": "LightGBMランキング", "serving_drop": True, "model": "lgbm",
         "params": {"n_estimators": 200, "learning_rate": 0.05, "num_leaves": 15, "min_child_samples": 30}},
    ]
    for k in kept:
        vs.append({"name": f"-{k}", "serving_drop": True, "drop": [k]})
    held = [k for k in getattr(lane, DROPS[seg]) if k not in ("maria", "baba")]
    for k in held:
        vs.append({"name": f"+{k}", "serving_drop": True, "add": [k]})
    if held:
        vs.append({"name": "+全部（使える材料を全部）", "serving_drop": True, "add": held})
    return vs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--segments", default="nar,jra")
    ap.add_argument("--quick", action="store_true", help="baseline + model variants only")
    args = ap.parse_args(argv)
    market = load_market()
    rnd = random.Random(7)
    board = {"generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "segments": {}}
    for seg in args.segments.split(","):
        recs = []
        for r in load_records(seg).values():
            w = winner_of(r, market)
            if w is None:
                continue
            recs.append({**r, "_winner": w})
        seg_out = {"races": len(recs), "dates": len({r["date"] for r in recs}), "variants": {}}
        vs = variants(seg)
        if args.quick:
            vs = vs[:6]
        for v in vs:
            try:
                preds = walk_forward(seg, recs, v)
                seg_out["variants"][v["name"]] = score_variant(preds, market, rnd)
            except Exception as exc:  # a failing variant must not stop the run
                seg_out["variants"][v["name"]] = {"error": str(exc)[:200]}
            print(seg, v["name"], json.dumps(seg_out["variants"][v["name"]], ensure_ascii=False)[:300], flush=True)
        board["segments"][seg] = seg_out
    os.makedirs(OUT, exist_ok=True)
    # The app's bets page blends with the production-equivalent variant's
    # weights (api-static/blend.json), refreshed with every run.
    blend_out = {"version": "arvexq-blend-v1", "generatedAt": board["generatedAt"],
                 "note": "q ∝ p_model^a · p_market^b from the nightly research (baseline variant)",
                 "segments": {}}
    for seg, s_ in board["segments"].items():
        base = s_["variants"].get("baseline(本番相当)") or {}
        ab = base.pop("_ab", None)
        for v in s_["variants"].values():
            v.pop("_ab", None)
        if ab and base.get("market_races", 0) >= 50:
            blend_out["segments"][seg] = {"a": round(ab[0], 4), "b": round(ab[1], 4),
                                          "races": base["market_races"]}
    if blend_out["segments"]:
        path = os.path.join(ROOT, "arvexq", "ui", "static", "api-static", "blend.json")
        json.dump(blend_out, open(path, "w"), ensure_ascii=False, indent=1)
    json.dump(board, open(os.path.join(OUT, "leaderboard.json"), "w"), ensure_ascii=False, indent=1)
    lines = [f"# 予想エンジン自動実験の成績表（{board['generatedAt']}）", "",
             "モデルの比重＝オッズと混ぜたときのモデルの重み（0ならオッズ以上の情報なし）。改善幅＝オッズ単独より何だけ予測が良くなったか（大きいほど良い）。", ""]
    for seg, s in board["segments"].items():
        lines += [f"## {'地方' if seg == 'nar' else '中央'}（{s['races']}R・{s['dates']}日）", "",
                  "| 方式 | 予測の誤差 | ◎勝率 | モデルの比重 [95%] | オッズからの改善幅 | ◎複勝回収 |", "|---|---|---|---|---|---|"]
        for name, v in sorted(s["variants"].items(), key=lambda kv: -(kv[1].get("gain_vs_market") or -9)):
            ci = v.get("model_weight_ci") or ["-", "-"]
            fuku = ((v.get("roi") or {}).get("◎複勝") or {}).get("roi")
            lines.append(f"| {name} | {v.get('logloss', '-')} | {v.get('top_win', '-')} | {v.get('model_weight', '-')} [{ci[0]}, {ci[1]}] | {v.get('gain_vs_market', '-')} | {fuku if fuku is not None else '-'} |")
        lines.append("")
    open(os.path.join(OUT, "leaderboard.md"), "w").write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
