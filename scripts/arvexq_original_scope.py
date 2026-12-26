#!/usr/bin/env python3
"""Original (オリジナル) target scope — which races get a researched
original, and which races are the day's 厳選 (seisen).

Owner decision (2026-12-07): the original is generated ONLY for
the races the operation actually publishes / bets:

    JRA (中央): 厳選 / 重賞 / WIN5 target races
    NAR (地方): 厳選 / 高知ファイナル / 重賞 / トリプル馬単 target
                races (every day the triple product is on sale)

This replaces the previous rule that the reading must cover every
race of the day ("オリジナルは全レース分そろうのが当然").  The
market view and the day summary keep covering every race; only
the original's generation scope narrows.  The build-side gate is
in arvexq_researched_original.py: when a scope file exists for a
date, researched blocks for out-of-scope races are not attached.

Category determination (all from data the packs already carry):

    graded     — the pack's raceGrade when it carries the
                 collected form: netkeiba's own notation, read by
                 the collector off the race-card page title and
                 grafted onto the pack by the static build, is the
                 source of truth (an upstream lane's raceGrade was
                 once unreliable — ordinary JRA specials carried
                 "G1" — so the graft owns the field and strips any
                 value it did not collect).  Without it, the
                 title-based gradeOf() of the posting lane
                 (arvexq-auto-publish/src/race-data.mjs), mirrored
                 here verbatim in behaviour, decides — G/Jpn markers,
                 a 重賞 title, or an editioned (第N回) title with no
                 class marker.  準重賞 is excluded.
    kochiFinal — track 高知 and the title carries ファイナルレース
                 (the same test the posting lane uses).
    win5       — the race id is listed in the published WIN5 file
                 (api-static/win5/<date>.json), which the WIN5 lane
                 builds from netkeiba's WIN5 page.
    triple     — the race id is listed in the published
                 triple-umantan file.  This was originally gated
                 on a carryover config flag (the packs carry no
                 carryover field); the owner withdrew the gate
                 later the same day (2026-12-07, "キャリーオーバー
                 は関係なしで出す"): a day the triple product is
                 on sale always scopes its races.  The config
                 file's tripleCarryoverDates and the
                 ARVEXQ_TRIPLE_CARRYOVER_DATES env var are no
                 longer read.
    seisen     — since 2026-12-21 (owner: 厳選も組み直し), the
                 new-format original's standout (see
                 evaluate_original_model): the original's ◎ is
                 graded S (top-3 probability >= 60%) and leads the
                 ○ by a clear top-3 probability gap.  The judgment
                 before that rested on the researched / old-model
                 block: the owner's selection procedure
                 (~/workspace/original-trial/SELECTION.md, 2026-12-07
                 "手順どおり全部入れる") and its 2026-12-09 refits
                 (the open race, the short NAR race).  Those
                 evaluators remain in this file for reference but
                 are no longer wired.  The 鉄板 file, when the
                 morning lane produces one, still replaces the NAR
                 candidates (owner 2026-12-09/10).
    pinning    — since 2026-12-26 (owner order, the 水沢3R miss):
                 a race that entered the 厳選 on any earlier
                 generation of the same date never drops out again
                 and its entry is never rewritten; regeneration
                 may only add new picks (see _pin_previous_seisen).
                 Callers pass the previous generation's scope as
                 `previous` (the CLI loads it from the out file
                 before overwriting it).

WIN5 and the triple themselves are NOT seisen-judged: their bet
construction stays exactly as the jushoshiki lane builds it.

Usage:
    python scripts/arvexq_original_scope.py --date 2026-12-07 \
        [--packs arvexq/ui/static/api-static] \
        [--researched rewrite/data/original_researched] \
        [--model rewrite/data/original_model] \
        [--config rewrite/data/original_scope/config.json] \
        [--out rewrite/data/original_scope/2026-12-07.json]

Fail-soft in spirit: a race whose inputs are missing simply gets
fewer categories; the CLI fails only when the day pack itself is
absent.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import re
from pathlib import Path
from typing import Any

SCOPE_VERSION = "original-scope-v1"
# 2026-12-09 (owner: おすすめ = 2〜3 per circuit): the 厳選 is now the
# open race (see evaluate_open_race); up to three per circuit.
MAX_SEISEN_PER_CIRCUIT = 3
OPEN_P_MIN, OPEN_P_MAX = 0.22, 0.32
MAX_PLAN_POINTS = 20          # 見送り: 買い目が多くないと当たらない
TRACK_SPEED_MIN_EVIDENCE = 0.3  # 見送り: 当日の馬場傾向がつかめない
LAYOFF_DAYS = 180               # 長期休み明けの目安

ZEN = "０１２３４５６７８９"
GRADE_RANK = {"G1": 0, "Jpn1": 1, "G2": 2, "Jpn2": 3,
              "G3": 4, "Jpn3": 5, "重賞": 6, "地方重賞": 7}


def _to_han(s: str) -> str:
    return "".join(str(ZEN.index(c)) if c in ZEN else c for c in s or "")


def grade_of(race: dict) -> str | None:
    """Grade of a race.

    The pack's raceGrade — netkeiba's own notation, read by the
    collector off the race-card page title and grafted onto the
    pack by the static build — is the source of truth when present
    in its strict collected form.  The title-based judgment below
    (mirroring the posting lane's gradeOf()) is only the fallback
    for packs built before the grade was collected: abbreviated
    titles like 「阪神JF」「カペラS」 carry no grade marker and
    slip through it.
    """
    g = str(race.get("raceGrade") or "").strip()
    if re.fullmatch(r"(G|Jpn|JG)[123]", g):
        return g
    t = _to_han(str(race.get("title") or ""))
    if "準重賞" in t:
        return None
    m = re.search(r"(?:G|Ｇ)\s*(Ⅰ|Ⅱ|Ⅲ|III|II|I|[123])", t)
    if m:
        n = {"Ⅰ": 1, "I": 1, "1": 1, "Ⅱ": 2, "II": 2, "2": 2,
             "Ⅲ": 3, "III": 3, "3": 3}[m.group(1)]
        return f"G{n}"
    m = re.search(r"Jpn\s*(III|II|I|[123])", t, re.I)
    if m:
        return "Jpn" + str({"I": 1, "II": 2, "III": 3}.get(
            m.group(1).upper(), m.group(1)))
    if "重賞" in t:
        return "重賞"
    if re.match(r"第\s*\d+\s*回", t.strip()):
        z = str(race.get("title") or "")
        if re.search(r"[ＡＢＣA-C][０-９0-9]|[ＡＢＣA-C][－-]|[ＡＢＣ]級|未勝利|新馬", z):
            return None
        circuit = race.get("circuit")
        return "重賞" if circuit in ("中央", "jra") else "地方重賞"
    return None


def is_kochi_final(race: dict) -> bool:
    return race.get("track") == "高知" and "ファイナルレース" in str(
        race.get("title") or "")


# ------------------------------------------------------------ seisen
# NOTE (2026-12-21): the wired 厳選 judgment is
# evaluate_original_model (the new-format original's standout,
# further below).  The owner's selection procedure (SELECTION.md)
# described in this section, and the 2026-12-09 refits
# (evaluate_open_race / evaluate_short_nar), are kept for
# reference only; classify_day no longer calls them.
#
# The owner's selection procedure (SELECTION.md).  Inputs: the pack
# detail (market: horses' winOdds / popularity, predictionMarks)
# and the self view — the researched original block (horses with
# abilityRank / mark / probability), taken from the researched
# file or, failing that, the detail's own fourPillar.
#
# Buy shapes (どれか1つ):
#   A 堅いレース      — the self view's top horse stands clear
#                       (probability >= 0.35, gap to #2 >= 0.12).
#                       Ticket: 単勝・複勝 1点ずつ on that horse.
#   B 危ない人気馬    — the market favourite is at 4.0+ and the
#                       self view ranks it 4th or lower (根拠:
#                       自前分析で人気馬が割れている).
#                       Ticket: the favourite removed — 馬連・
#                       ワイド pairs and 単勝 on the self view's
#                       top group.
#   C 狙っている馬    — a self top-3 horse whose last run carries
#                       a trouble / wrong-condition shape and
#                       whose conditions turn favourable today.
#                       Production data has no explicit 不利
#                       field, so the trouble shape is the
#                       documented proxy in _trouble_proxy().
#                       Ticket: 単勝・複勝 on the horse, 馬連 to
#                       the self view's other top horses.
#
# Skip (見送り) conditions, all evaluated before a shape is
# accepted: jump race; thin data (a debut-heavy field, or a field
# half full of long-layoff horses); no divergence to buy (shape A
# requires the market to price the self view's standout at
# better than the self view's fair price — a 1.x favourite the
# self view also tops is "安すぎて儲からない", the procedure's
# agreement skip); a plan that needs more than MAX_PLAN_POINTS
# points; and a same-day going trend that cannot be read.  The
# going-trend check uses the pack's trackSpeed evidence where
# the pack carries one; NAR packs carry no trackSpeed block at
# all, so for those races the check is recorded as not-applicable
# rather than silently vetoing every NAR pick (see the PR note).

def _market_order(detail: dict) -> list[int]:
    """Horse numbers in market order: popularity when the pack
    carries it (JRA), else win odds ascending (NAR packs carry no
    popularity)."""
    horses = [h for h in detail.get("horses") or []
              if isinstance(h, dict) and not h.get("scratched")]
    def key(h):
        pop = h.get("popularity")
        if pop:
            return (0, float(pop), 0.0)
        odds = h.get("winOdds")
        return (1, 0.0, float(odds) if odds else 9999.0)
    return [int(h["horseNumber"]) for h in sorted(horses, key=key)]


def _fav_odds(detail: dict) -> float | None:
    for h in detail.get("horses") or []:
        if isinstance(h, dict) and not h.get("scratched") \
                and _market_order(detail)[:1] == [h.get("horseNumber")]:
            o = h.get("winOdds")
            return float(o) if o else None
    return None


def _last_run(horse: dict) -> dict | None:
    runs = [r for r in horse.get("recentRaces") or [] if isinstance(r, dict)]
    if not runs:
        return None
    return sorted(runs, key=lambda r: str(r.get("date") or ""))[-1]


def _trouble_proxy(horse: dict, detail: dict) -> str | None:
    """前走不利 → 今回好転, as far as pack data can show it.
    Returns a short reason or None."""
    runs = [r for r in horse.get("recentRaces") or [] if isinstance(r, dict)]
    if not runs:
        return None
    runs = sorted(runs, key=lambda r: str(r.get("date") or ""), reverse=True)
    last = runs[0]
    surface = detail.get("surface")
    distance = detail.get("distance") or 0
    # (i) the legs were there but the position was not: a top-class
    # last-3F rank with a poor finish (JRA runs carry last3fRank;
    # NAR runs do not, so this arm simply never fires there).
    rank = last.get("last3fRank")
    if rank is not None and rank <= 2 and (last.get("finish") or 99) >= 6:
        return "前走は上がり上位なのに着順が悪く、位置取りの不利があった形。今回は好位が取れれば巻き返せる条件"
    # (ii) last run on the wrong surface; a placed run on today's
    # surface sits in the record behind it.
    if surface and last.get("surface") and last["surface"] != surface:
        for r in runs[1:5]:
            if r.get("surface") == surface and (r.get("finish") or 99) <= 3:
                return "前走は馬場替わりで合わず。実績のある今日の馬場に戻る"
    # (iii) last run at the wrong distance; a placed run near
    # today's distance sits behind it.
    if distance and last.get("distance") \
            and abs(int(last["distance"]) - int(distance)) >= 300:
        for r in runs[1:5]:
            if r.get("distance") and abs(int(r["distance"]) - int(distance)) <= 100 \
                    and (r.get("finish") or 99) <= 3:
                return "前走は距離が合わず。実績のある今日の距離に戻る"
    return None


def _plan_points(plan: list[dict]) -> int:
    return sum(len(b.get("combos") or []) for b in plan)


def _honmei(hs: list[dict]) -> dict:
    """The block's actual ◎ horse — the mark the published single
    carries.  In researched blocks the ◎ is the reader's pick and
    need NOT be abilityRank 1 (2026-12-19 中山11R: ◎12番 at 33%
    against ability 1位 2番 at 22%).  Reason text that calls the
    ability / probability leader ◎ contradicts the marks on the
    page, so verdict text and the fallback plan axis are built on
    this horse, never on hs[0] (fix 2026-12-19, owner order).
    Falls back to hs[0] when the block carries no ◎ mark."""
    for h in hs:
        if h.get("mark") == "◎":
            return h
    return hs[0]


def _horse_name(detail: dict, num: int) -> str:
    for h in detail.get("horses") or []:
        if isinstance(h, dict) and str(h.get("horseNumber")) == str(num):
            return h.get("name") or ""
    return ""



def evaluate_open_race(detail: dict, block: dict | None) -> dict | None:
    """厳選 since 2026-12-09: the open race.

    Measured on the settled payouts of 508 races (11/19-12/08, walk-
    forward original probabilities): the old procedure's picks
    (evaluate_seisen, kept below for reference) returned 98% on NAR
    against 117% for the races it did not pick, and 68% on its own
    bets.  The races where the original's ◎ has a 22-32% win
    probability, bought as 馬連 ◎ to the 2nd-5th, returned 130% on NAR
    (110% / 149% by half) and 108% on JRA (112% / 106%) — the only shape
    above 100% in both halves on both circuits.
    """
    if not isinstance(block, dict) or block.get("oddsUsed") is not False:
        return None
    if detail.get("surface") == "障害":
        return None
    hs = [h for h in block.get("horses") or []
          if isinstance(h, dict) and h.get("abilityRank")
          and h.get("probability") is not None]
    if len(hs) < 5:
        return None
    hs.sort(key=lambda h: h["abilityRank"])
    p0 = float(hs[0]["probability"])
    if not (OPEN_P_MIN <= p0 < OPEN_P_MAX):
        return None
    # Selection stays on the ability leader's probability (the
    # measured shape above); the TEXT and the fallback plan axis
    # name the actual ◎ with the ◎'s own probability (2026-12-19
    # fix — the 中山11R single read 「◎2番の勝率22%」 although the
    # published ◎ was 12番 at 33%).
    honmei = _honmei(hs)
    top = int(honmei["horseNumber"])
    p_top = float(honmei["probability"])
    partners = [int(h["horseNumber"]) for h in hs
                if int(h["horseNumber"]) != top][:4]
    return {"category": "混戦",
            "reason": f"◎{top}番{_horse_name(detail, top)}の勝率{p_top:.0%}（未校正）の混戦レース。",
            "plan": ([{"kind": l["kind"], "label": l.get("label"), "combos": l["combos"]}
                      for l in (block.get("ticketPlan") or {}).get("legs") or []]
                     or [{"kind": "馬連", "combos": [[top, x] for x in partners]}]),
            "score": p0}


SHORT_NAR_MAX_DISTANCE = 1400


def evaluate_short_nar(detail: dict, block: dict | None) -> dict | None:
    """厳選 (NAR) since 2026-12-09: the short race with a 穴 leg.

    Walk-forward over 3,650 settled races (Aug-Nov): the 穴 leg
    (3連複 ◎・○・穴 1点) in NAR races under 1400m returned 115 / 157 /
    157 / 105% by month (n=1,171) — the only condition above 100% in
    every month.  Without the five biggest payouts it is 86%, so the
    scorecard keeps watching it.  Ranked by the 穴 horse's expected
    value (original win probability x win odds): over 901 candidates
    on 77 days, the top 3 per day by that order returned 188 / 227 /
    398 / 149% by month, against 90 / 233 / 412 / 20% ranked by the
    穴 horse's probability alone.  Both still lean on two big payouts.
    """
    if not isinstance(block, dict) or block.get("oddsUsed") is not False:
        return None
    if detail.get("surface") == "障害":
        return None
    try:
        distance = int(detail.get("distance") or 0)
    except (TypeError, ValueError):
        return None
    if not (0 < distance < SHORT_NAR_MAX_DISTANCE):
        return None
    hs = [h for h in block.get("horses") or []
          if isinstance(h, dict) and h.get("abilityRank")
          and h.get("probability") is not None]
    if len(hs) < 6:
        return None
    legs = (block.get("ticketPlan") or {}).get("legs") or []
    ana_leg = next((l for l in legs if l.get("label") == "穴"), None)
    if not ana_leg:
        return None
    hs.sort(key=lambda h: h["abilityRank"])
    top = int(_honmei(hs)["horseNumber"])
    ana = int(ana_leg.get("ana") or 0)
    p_ana = next((float(h["probability"]) for h in hs
                  if int(h["horseNumber"]) == ana), 0.0)
    odds_ana = next((float(h.get("winOdds") or 0) for h in detail.get("horses") or []
                     if isinstance(h, dict) and str(h.get("horseNumber")) == str(ana)), 0.0)
    return {"category": "短距離",
            "reason": f"{distance}mの短距離戦。◎{top}番{_horse_name(detail, top)}と穴{ana}番の組み合わせ。",
            "plan": [{"kind": l["kind"], "label": l.get("label"),
                      "combos": l["combos"]} for l in legs],
            "score": p_ana * (odds_ana or 10.0)}


# ------------------------------------------------ seisen (model)
# 2026-12-21 (owner: 厳選も組み直し): the 厳選 judgment moves off
# the researched / old-model blocks onto the new-format original
# (originalModel, scripts/arvexq_netkeiba_original.py) — netkeiba
# materials only, every horse graded S/A/B/C by its top-3
# probability, marks re-adjusted for the day's weather / going.
# A race is 厳選 when the original's ◎ stands clear of the field:
#   * the ◎'s grade is S (top-3 probability >= 60%), and
#   * the ◎ leads the ○ by at least MODEL_GAP_MIN of top-3
#     probability.
# The gap floor was set on the day's own distribution (2026-12-21,
# the 46 races the model covered): the ◎-○ top-3 gaps ran
# 0.55 .. -0.03 with a median near 0.15, so 0.20 keeps roughly the
# top quarter — a ◎ at least 20 points clear is the day's
# outstanding shape.  Candidates are ranked by the gap (then the
# ◎'s top-3 probability) under the existing per-circuit cap
# (MAX_SEISEN_PER_CIRCUIT).  The plan is the standout's 単勝・複勝
# (the old procedure's shape-A ticket policy), and the pick
# carries horseNumber so the app's 厳選 pick displays follow it,
# as they do for 鉄板.  WIN5 / triple races are still never
# judged here.

MODEL_GAP_MIN = 0.20          # ◎と○の3着内率の差 (2026-12-21 分布)
MODEL_TOP3_MIN = 0.60         # S評価の下限 (gradeRule と同じ)


def evaluate_original_model(detail: dict, model: dict | None) -> dict | None:
    """厳選 since 2026-12-21: the new-format original's standout.
    Returns {category, reason, plan, score, horseNumber, ...} or
    None.  The ◎ / ○ are the model's marks (already re-adjusted
    for the day's weather / going); the gap is measured on the
    horses' top3Probability values."""
    if not isinstance(model, dict):
        return None
    if detail.get("surface") == "障害":
        return None
    hs = [h for h in model.get("horses") or []
          if isinstance(h, dict) and h.get("top3Probability") is not None]
    if len(hs) < 3:
        return None
    hon = next((h for h in hs if h.get("mark") == "◎"), None)
    ni = next((h for h in hs if h.get("mark") == "○"), None)
    if hon is None or ni is None:
        return None
    try:
        t3 = float(hon["top3Probability"])
        t3_2 = float(ni["top3Probability"])
        top = int(hon["horseNumber"])
    except (KeyError, TypeError, ValueError):
        return None
    grade = hon.get("grade")
    if grade is not None:
        if grade != "S":
            return None
    elif t3 < MODEL_TOP3_MIN:
        return None
    gap = t3 - t3_2
    if gap < MODEL_GAP_MIN:
        return None
    name = _horse_name(detail, top)
    return {"category": "堅い",
            "reason": f"新形式の◎{top}番{name}は3着内率{t3:.0%}のS評価で、"
                      f"2番手に{gap:.0%}の差をつけた抜けた形。",
            "plan": [{"kind": "単勝", "combos": [[top]]},
                     {"kind": "複勝", "combos": [[top]]}],
            "score": gap, "top3": t3,
            "horseNumber": top, "horseName": name}


def evaluate_seisen(detail: dict, block: dict | None) -> dict | None:
    """SELECTION.md judgement for one race.  Returns
    {category: A|B|C, reason, plan, score} or None (見送り)."""
    if not isinstance(block, dict):
        return None  # no self view — divergence cannot be judged
    self_horses = [h for h in block.get("horses") or []
                   if isinstance(h, dict) and h.get("abilityRank")]
    if len(self_horses) < 3:
        return None
    self_horses.sort(key=lambda h: h["abilityRank"])
    self_rank = {int(h["horseNumber"]): h["abilityRank"] for h in self_horses}
    self_top = self_horses[0]
    self_top3 = [int(h["horseNumber"]) for h in self_horses[:3]]

    horses = [h for h in detail.get("horses") or []
              if isinstance(h, dict) and not h.get("scratched")]
    if len(horses) < 3:
        return None
    by_num = {int(h["horseNumber"]): h for h in horses}

    # --- 見送り: データが少ない (障害 / 新馬・休み明け多め) ---
    if detail.get("surface") == "障害":
        return None
    debut = sum(1 for h in horses if not _last_run(h))
    if debut * 2 >= len(horses):
        return None
    race_date = str(detail.get("date") or "")
    layoff = 0
    for h in horses:
        last = _last_run(h)
        if last and race_date and last.get("date"):
            from datetime import date as _d
            try:
                gap = (_d.fromisoformat(race_date)
                       - _d.fromisoformat(str(last["date"]))).days
                if gap >= LAYOFF_DAYS:
                    layoff += 1
            except ValueError:
                pass
    if layoff * 2 >= len(horses):
        return None
    # --- 見送り: 当日の馬場傾向がつかめない (where the pack
    # carries a trackSpeed block at all; see module note) ---
    ts = detail.get("trackSpeed")
    if isinstance(ts, dict) and (ts.get("evidence") or 0) < TRACK_SPEED_MIN_EVIDENCE:
        return None

    market = _market_order(detail)
    if len(market) < 3:
        return None
    fav = market[0]
    fav_odds = None
    if fav in by_num and by_num[fav].get("winOdds"):
        fav_odds = float(by_num[fav]["winOdds"])

    def finish(cat, reason, plan, score):
        if _plan_points(plan) > MAX_PLAN_POINTS:
            return None  # 見送り: 買い目が多くないと当たらない
        return {"category": cat, "reason": reason,
                "plan": plan, "score": score}

    # --- A: 堅いレース ---
    # The divergence the procedure buys: the self view's standout
    # must be priced by the market at better than the self view's
    # fair price (odds x self probability >= 1.05).  A 1.x
    # favourite the self view also rates top is the procedure's
    # "安すぎて儲からない" skip — the market already agrees, and
    # agrees expensively.
    p1 = float(self_top.get("probability") or 0)
    p2 = float(self_horses[1].get("probability") or 0)
    top_num = int(self_top["horseNumber"])
    top_odds = None
    if top_num in by_num and by_num[top_num].get("winOdds"):
        top_odds = float(by_num[top_num]["winOdds"])
    if p1 >= 0.35 and (p1 - p2) >= 0.12 \
            and (top_odds is None or top_odds * p1 >= 1.05):
        return finish("A",
                      f"自前の1番手{top_num}番が2番手と差を開けた堅い形（自前確率{p1:.2f}対{p2:.2f}・未校正）",
                      [{"kind": "単勝", "combos": [[top_num]]},
                       {"kind": "複勝", "combos": [[top_num]]}],
                      p1 - p2)
    # --- B: 危ない人気馬 ---
    if fav_odds is not None and fav_odds >= 4.0 \
            and self_rank.get(fav, 99) >= 4:
        group = [n for n in self_top3 if n != fav]
        pool = [int(h["horseNumber"]) for h in self_horses[:4]]
        for n in pool:
            if len(group) >= 3:
                break
            if n != fav and n not in group:
                group.append(n)
        if len(group) >= 2:
            pairs = [list(c) for c in itertools.combinations(sorted(group), 2)]
            return finish("B",
                          f"1番人気{fav}番は単勝{fav_odds}倍で、自前では{self_rank.get(fav)}番手評価。人気馬を外して買う",
                          [{"kind": "馬連", "combos": pairs},
                           {"kind": "ワイド", "combos": pairs},
                           {"kind": "単勝", "combos": [[n] for n in group]}],
                          fav_odds)
    # --- C: 狙っている馬 ---
    # The trouble proxy is itself the divergence (a last-run
    # excuse is not fully priced), so C is not gated on the
    # top-3 agreement check that gates A.
    if True:
        for h in self_horses[:3]:
            n = int(h["horseNumber"])
            if n not in by_num:
                continue
            why = _trouble_proxy(by_num[n], detail)
            if why:
                partners = [x for x in self_top3 if x != n][:3]
                plan = [{"kind": "単勝", "combos": [[n]]},
                        {"kind": "複勝", "combos": [[n]]}]
                if partners:
                    plan.append({"kind": "馬連",
                                 "combos": [[min(n, p), max(n, p)] for p in partners]})
                return finish("C", f"狙い馬{n}番: {why}", plan, 0.1)
    return None


# ------------------------------------------------------------ scope

def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


MAX_TEPPAN = 5
TEPPAN_DIR = Path(__file__).resolve().parent.parent / "rewrite" / "data" / "teppan"


def load_teppan(date: str, base: Path | None = None) -> list[dict] | None:
    """The day's 鉄板 picks as seisen candidates, or None when the
    鉄板 file was not produced (then the NAR 厳選 falls back to the
    short-race rule)."""
    body = _load_json((base or TEPPAN_DIR) / f"{date}.json")
    if not isinstance(body, dict) or not isinstance(body.get("picks"), list):
        return None
    out = []
    for p in body["picks"]:
        try:
            n = int(p["horseNumber"])
        except (KeyError, TypeError, ValueError):
            continue
        reasons = [str(x) for x in p.get("reasons") or []][:3]
        out.append({"raceId": str(p.get("raceId")), "category": "鉄板",
                    "reason": "朝の1番人気のうち、データで市場がまだ評価しきれていない馬。"
                              + ("理由：" + "・".join(reasons) + "。" if reasons else ""),
                    "plan": [{"kind": "単勝", "label": "鉄板", "combos": [[n]]}],
                    "horseNumber": n, "horseName": p.get("name"),
                    "morningOdds": p.get("morningOdds"), "reasons": reasons,
                    "score": float(p.get("score") or 0)})
    return out


def classify_day(date: str, packs_dir: Path, researched_dir: Path | None,
                 config_path: Path | None,
                 model_dir: Path | None = None,
                 previous: dict | None = None) -> dict:
    # config_path is accepted for caller compatibility; since the
    # carryover gate was withdrawn (2026-12-07) nothing in the
    # config changes the classification any more.  researched_dir
    # is likewise retained for caller compatibility: since
    # 2026-12-21 the 厳選 judgment reads the new-format model
    # (model_dir, or the detail's grafted originalModel), not the
    # researched block.
    day = _load_json(packs_dir / "day" / f"{date}.json")
    if not isinstance(day, dict):
        raise FileNotFoundError(f"no day pack for {date} under {packs_dir}")
    rows = [r for r in day.get("races") or [] if isinstance(r, dict) and r.get("id")]

    win5 = _load_json(packs_dir / "win5" / f"{date}.json") or {}
    win5_ids = {str(r.get("raceId") or r.get("id") or "")
                for r in win5.get("races") or [] if isinstance(r, dict)}
    triple = _load_json(packs_dir / "triple-umantan" / f"{date}.json") or {}
    triple_ids = {str(r.get("raceId") or r.get("id") or "")
                  for r in triple.get("races") or [] if isinstance(r, dict)}
    model_races: dict = {}
    if model_dir:
        body = _load_json(model_dir / f"{date}.json") or {}
        if isinstance(body, dict) and isinstance(body.get("races"), dict):
            model_races = body["races"]

    races: dict[str, dict] = {}
    seisen_candidates: dict[str, list[dict]] = {"jra": [], "nar": []}
    for row in rows:
        rid = str(row["id"])
        circuit = "nar" if rid.startswith("nar-") else "jra"
        cats: list[str] = []
        grade = grade_of(row)
        if grade:
            cats.append("graded")
        if is_kochi_final(row):
            cats.append("kochiFinal")
        if rid in win5_ids:
            cats.append("win5")
        if rid in triple_ids:
            cats.append("triple")
        races[rid] = {"categories": cats, "grade": grade,
                      "circuit": circuit, "inScope": bool(cats)}
        # 厳選 is judged on the detail + the new-format original;
        # WIN5 and triple races are never seisen-judged (their
        # construction is the jushoshiki lane's, unchanged).
        if rid in win5_ids or rid in triple_ids:
            continue
        detail_body = _load_json(packs_dir / "race" / f"{rid}.json") or {}
        detail = detail_body.get("detail") if isinstance(detail_body, dict) else None
        if not isinstance(detail, dict):
            continue
        # The model file the generator wrote this run is the
        # source; the block grafted onto the detail is the fallback
        # (older packs, callers without a model dir).
        model = model_races.get(rid) or detail.get("originalModel")
        verdict = evaluate_original_model(detail, model)
        if verdict:
            seisen_candidates[circuit].append({"raceId": rid, **verdict})
    teppan = load_teppan(date)
    if teppan is not None:
        # 鉄板 replaces the NAR 厳選 (owner 2026-12-09/10): the morning
        # favourites the market underrates.  A day with no 鉄板 posts
        # no NAR 厳選 ("出さない日があるほうが信用される").
        seisen_candidates["nar"] = [c for c in teppan if c["raceId"] in races]
    for circuit, cands in seisen_candidates.items():
        cands.sort(key=lambda v: (-float(v["score"]),
                                  -float(v.get("top3") or 0)))
        cap = MAX_TEPPAN if (circuit == "nar" and teppan is not None) else MAX_SEISEN_PER_CIRCUIT
        for v in cands[:cap]:
            races[v["raceId"]]["categories"].append("seisen")
            races[v["raceId"]]["seisen"] = {
                "category": v["category"], "reason": v["reason"],
                "plan": v["plan"],
                **({"horseNumber": v["horseNumber"], "horseName": v.get("horseName"),
                    "morningOdds": v.get("morningOdds"), "reasons": v.get("reasons") or []}
                   if v.get("horseNumber") else {})}
            races[v["raceId"]]["inScope"] = True
    _pin_previous_seisen(races, previous, date)
    return {"date": date, "version": SCOPE_VERSION,
            "races": races}


def _pin_previous_seisen(races: dict, previous: dict | None, date: str) -> None:
    """Pin the day's earlier 厳選 entries (2026-12-26, owner order).

    Once a race has entered the 厳選 on any earlier generation of
    the same date, later regenerations never drop it and never
    rewrite its entry: the morning judgment is authoritative and
    regeneration may only ADD new picks.  The 鉄板 file and the
    model are rebuilt during the day, so an unpinned judgment can
    oscillate — 2026-12-26 水沢3R flipped 対象外→厳選→対象外→厳選
    in the morning and settled one minute before the off, too
    late for its single to be generated.  `previous` is the scope
    dict the previous generation of the same date produced (the
    caller loads it from the scope file before overwriting it);
    a previous scope for another date is ignored."""
    if not isinstance(previous, dict) or previous.get("date") != date:
        return
    prev_races = previous.get("races")
    if not isinstance(prev_races, dict):
        return
    for rid, prev in prev_races.items():
        if not isinstance(prev, dict) \
                or "seisen" not in (prev.get("categories") or []):
            continue
        payload = prev.get("seisen")
        entry = races.get(rid)
        if entry is None or not isinstance(payload, dict):
            continue
        if "seisen" not in entry["categories"]:
            entry["categories"].append("seisen")
        entry["seisen"] = payload
        entry["inScope"] = True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--packs", default="arvexq/ui/static/api-static")
    ap.add_argument("--researched", default="rewrite/data/original_researched")
    ap.add_argument("--model", default="rewrite/data/original_model")
    ap.add_argument("--config", default="rewrite/data/original_scope/config.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    out = Path(args.out) if args.out else Path(
        "rewrite/data/original_scope") / f"{args.date}.json"
    # The previous generation's scope for the same date, loaded
    # before it is overwritten: its 厳選 entries are pinned (see
    # _pin_previous_seisen).
    previous = _load_json(out)
    scope = classify_day(args.date, Path(args.packs),
                         Path(args.researched), Path(args.config),
                         Path(args.model), previous)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(scope, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    in_scope = [r for r, v in scope["races"].items() if v["inScope"]]
    print("ORIGINAL_SCOPE", args.date, "races", len(scope["races"]),
          "inScope", len(in_scope))
    for rid in sorted(in_scope):
        print(" ", rid, ",".join(scope["races"][rid]["categories"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
