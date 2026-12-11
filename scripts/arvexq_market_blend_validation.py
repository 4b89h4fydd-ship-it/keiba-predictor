#!/usr/bin/env python3
"""Validate the market-blend stage (odds-marks-v3) on issued packs.

Question (owner order 2026-12-11): the issued probability should
stand on the materials lanes' own vector (netkeiba materials, and
keibabook materials once they exist) BLENDED with the market,
instead of the pure market vector odds-marks-v2 issues today.
Before any blend may be armed in production, this script measures
— on the publications already issued — whether a blend would
have beaten the market alone.

Method (fixed before any result was looked at; do not retune
after seeing the second half):

  * Universe: every race pack of 2026-12-06..2026-12-10 whose
    detail carries an applied oddsMarks stamp with BOTH the
    consumed market odds (marketOdds) and the preserved
    materials vector (engineProbabilities), and a settled result.
    These are exactly the two vectors the blend would combine,
    recorded at publication time (chain-audit F4).
  * Market vector m: inverse win odds, normalised.
    Model vector e: engineProbabilities winProbability,
    normalised. Blend (geometric / log-opinion pool):
        b_i(w) ∝ m_i ** (1 - w) * e_i ** w,   w in 0, .05, ..., 1
    w = 0 is the market alone (today's issuance), w = 1 the
    materials lane alone.
  * Split by date: first half 2026-12-06..08 fits the weight,
    second half 2026-12-09..10 is the untouched evaluation.
    Circuits (jra / nar) are fitted and judged separately —
    never pooled.
  * Fit: per circuit, w* minimises the mean log loss
    (-ln p(winner)) over the first half.
  * Gate (declared here, before the run): a circuit's blend may
    be armed only when, on the second half, the blend's log loss
    is strictly better than the market's AND its top-pick win
    return is not worse than the market's. Anything else leaves
    the circuit on the pure market vector.
  * Top-pick return: 100 yen win bet on each vector's first
    choice in every race, paid at the settled win odds recorded
    in the result finishers.

Keibabook arm: keibabook collection only began on 2026-12-10
and its data lives in the private repo, so NO race in this
window carries keibabook materials; a with/without-keibabook
comparison is impossible on saved data and is reported as such.
It becomes measurable only prospectively, once kb-covered races
accumulate in the oddsfree records.

Usage:
  python3 scripts/arvexq_market_blend_validation.py \
      --packs-dir <dir of race pack jsons> [--out REPORT.md]
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
from collections import defaultdict

FIRST_HALF = ("2026-12-06", "2026-12-07", "2026-12-08")
SECOND_HALF = ("2026-12-09", "2026-12-10")
WEIGHTS = [round(0.05 * i, 2) for i in range(21)]


def load_races(packs_dir: str) -> list[dict]:
    races = []
    for path in sorted(glob.glob(os.path.join(packs_dir, "*.json"))):
        try:
            pack = json.load(open(path))
        except Exception:
            continue
        det = pack.get("detail") or pack
        if det.get("_summaryOnly"):
            continue
        rid = det.get("id") or os.path.basename(path)[:-5]
        date = det.get("date") or ""
        stamp = ((det.get("preparedMeta") or {}).get("rewritePublish")
                 or {}).get("oddsMarks") or {}
        if not stamp.get("applied"):
            continue
        market_odds = {e["horseNumber"]: e["winOdds"]
                       for e in stamp.get("marketOdds") or []}
        engine = {e["horseNumber"]: e["winProbability"]
                  for e in stamp.get("engineProbabilities") or []}
        fins = (det.get("result") or {}).get("finishers") or []
        if not market_odds or not engine or not fins:
            continue
        winner = next((f["horseNumber"] for f in fins
                       if f.get("finish") == 1), None)
        final_odds = {f["horseNumber"]: f.get("winOdds") for f in fins}
        if winner is None or winner not in market_odds \
                or winner not in engine:
            continue
        if set(market_odds) != set(engine):
            continue
        races.append({
            "race_id": rid, "date": date,
            "circuit": "jra" if rid.startswith("jra-") else "nar",
            "market_odds": market_odds, "engine": engine,
            "winner": winner, "final_win_odds": final_odds.get(winner),
        })
    return races


def market_vector(odds: dict[int, float]) -> dict[int, float]:
    inv = {n: 1.0 / o for n, o in odds.items()}
    total = sum(inv.values())
    return {n: v / total for n, v in inv.items()}


def normalised(vec: dict[int, float]) -> dict[int, float]:
    total = sum(vec.values())
    return {n: v / total for n, v in vec.items()}


def blend(market: dict[int, float], model: dict[int, float],
          w: float) -> dict[int, float]:
    out = {}
    for n in market:
        out[n] = (market[n] ** (1.0 - w)) * (max(model[n], 1e-12) ** w)
    return normalised(out)


def evaluate(races: list[dict], w: float) -> dict:
    """Log loss, top-pick hit rate and top-pick win return at w."""
    if not races:
        return {"n": 0}
    ll = 0.0
    hits = 0
    returned = 0.0
    for r in races:
        m = market_vector(r["market_odds"])
        e = normalised(r["engine"])
        b = blend(m, e, w) if w > 0 else m
        ll += -math.log(max(b[r["winner"]], 1e-12))
        top = max(b, key=lambda n: (b[n], -n))
        if top == r["winner"]:
            hits += 1
            if r["final_win_odds"]:
                returned += 100.0 * r["final_win_odds"]
    n = len(races)
    return {"n": n, "logloss": ll / n, "top1": hits / n,
            "roi": returned / (100.0 * n)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--packs-dir", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()

    races = load_races(args.packs_dir)
    lines = []
    lines.append("# 市場ブレンド検証（odds-marks-v3 事前検証）")
    lines.append("")
    lines.append("方法はスクリプト冒頭に固定済み：幾何ブレンド "
                 "b ∝ market^(1-w)・model^w、重みは前半"
                 "（2026-12-06..08）のログロス最小で回路別に決め、"
                 "後半（2026-12-09..10）で未使用のまま評価する。"
                 "合格条件は後半で「ログロスが市場のみより良い」かつ"
                 "「◎単勝回収率が市場のみより悪くない」こと。")
    lines.append("")
    lines.append(f"対象レース（刻印に両ベクトルと結果が揃ったもの）: "
                 f"{len(races)}")
    lines.append("")
    by_day = defaultdict(int)
    for r in races:
        by_day[(r["date"], r["circuit"])] += 1
    lines.append("日別・回路別の対象数:")
    lines.append("")
    for (date, circuit) in sorted(by_day):
        lines.append(f"- {date} {circuit.upper()}: "
                     f"{by_day[(date, circuit)]}")
    lines.append("")
    config = {"version": "market-blend-config-v1", "circuits": {}}
    verdicts = {}
    for circuit in ("jra", "nar"):
        sub = [r for r in races if r["circuit"] == circuit]
        first = [r for r in sub if r["date"] in FIRST_HALF]
        second = [r for r in sub if r["date"] in SECOND_HALF]
        lines.append(f"## {circuit.upper()}（全{len(sub)}レース、"
                     f"前半{len(first)}／後半{len(second)}）")
        lines.append("")
        if len(first) < 20 or len(second) < 20:
            lines.append("材料不足（前半・後半とも20レース未満）。"
                         "この回路は判定不能とし、ブレンドは武装しない。")
            lines.append("")
            verdicts[circuit] = ("insufficient", None)
            continue
        fit = {w: evaluate(first, w) for w in WEIGHTS}
        w_star = min(WEIGHTS, key=lambda w: fit[w]["logloss"])
        m_first = fit[0.0]
        b_first = fit[w_star]
        e_first = fit[1.0]
        m_second = evaluate(second, 0.0)
        b_second = evaluate(second, w_star)
        e_second = evaluate(second, 1.0)
        lines.append("| 対象 | ログロス | ◎1着率 | ◎単勝回収率 |")
        lines.append("|---|---|---|---|")
        for label, ev in (
                ("前半・市場のみ (w=0)", m_first),
                (f"前半・ブレンド (w={w_star})", b_first),
                ("前半・材料のみ (w=1)", e_first),
                ("後半・市場のみ (w=0)", m_second),
                (f"後半・ブレンド (w={w_star})", b_second),
                ("後半・材料のみ (w=1)", e_second)):
            lines.append(
                f"| {label} | {ev['logloss']:.4f} | "
                f"{ev['top1']:.3f} | {ev['roi']:.3f} |")
        lines.append("")
        lines.append("注：後半の標本は小さく、ブレンドと市場の差も"
                     "小さい。合格は事前に固定した条件による判定で、"
                     "差の大きさの保証ではない。")
        lines.append("")
        passed = (b_second["logloss"] < m_second["logloss"]
                  and b_second["roi"] >= m_second["roi"])
        verdicts[circuit] = ("pass" if passed else "fail", w_star)
        if passed:
            lines.append(f"判定: **合格**（w={w_star} をこの回路の"
                         "ブレンド重みとして設定ファイルに記録する）")
            config["circuits"][circuit] = {
                "weight": w_star,
                "fittedOn": "2026-12-06..2026-12-08 issued packs",
                "evaluatedOn": "2026-12-09..2026-12-10 issued packs",
                "validation": "scripts/arvexq_market_blend_validation.py",
            }
        else:
            lines.append(f"判定: **不合格**（前半の最適は w={w_star} "
                         "だったが、後半で合格条件を満たさない。"
                         "この回路は純市場のままにする）")
        lines.append("")
    lines.append("## 競馬ブック材料の有無の比較")
    lines.append("")
    lines.append("比較不能。競馬ブックの収集は2026-12-10に始まった"
                 "ばかりで、保存先も私有リポジトリであり、この"
                 "検証期間（2026-12-06..10）の発行パックには競馬"
                 "ブック材料が1件も含まれていない。材料あり／なし"
                 "の比較は、kb_forward の材料が oddsfree レコードに"
                 "蓄積されてから前方で測る。")
    lines.append("")
    lines.append("## 設定ファイル")
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps(config, ensure_ascii=False, indent=2))
    lines.append("```")
    report = "\n".join(lines) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(report)
        cfg_path = os.path.join(os.path.dirname(
            os.path.abspath(args.out)), "market_blend_config.json")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump(config, fh, ensure_ascii=False, indent=2)
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
