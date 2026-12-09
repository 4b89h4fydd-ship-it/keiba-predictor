#!/usr/bin/env python3
"""Original forecast view — the owner's own procedure, no odds.

User order (2026-12-06, ~/workspace/original-method/PROCEDURE.md):
the app's race screen shows two forecasts side by side — the
issued one (labelled 市場) and an original one (labelled
オリジナル) built by the owner's odds-free procedure:

  1. Gather: the card and frames, every runner's last five runs
     (running order, margins, the opposition), today's results at
     the same course, the rider's record and the stable comments.
  2. Shape: the horses that will go for the lead are judged from
     recent running order and the draw.  1 leader = slow pace,
     2-3 = average, 4 or more = hot pace.
  3. Bias: front or closers?  Inside or outside?  Judged from
     today's finished races at the same course first, then from
     the course's history in the results archive.
  4. Diagnosis: every horse's ability from who beat it by how
     much and in what class of race, plus its aptitude for the
     distance, the course and the going.
  5. Overlay: ability with a good position goes up; ability with
     a bad position goes down.
  6. Fine adjustment — the mark may move one step at most:
     training / layoff / retirement-race colour (only where the
     pack carries the evidence), the rider's current form and
     course record, and the stable comment.
  7. How to bet: a firm axis in a mixed field -> 3-renpuku with
     the axis wheeled to six; two standouts -> umaren or wide;
     a scramble -> a box, or no bet.
  8. The block records the pace call, the bias call, the ability
     ranking and the ticket plan per race, so the nightly review
     can classify a miss as shape / bias / ability / betting.

Odds are never an input: ability is read off margins and class
alone.  The displayed win probability is a conversion of the
final evaluation score — the field's softmax weights
(temperature 2.5 points) dealt along the final ranking — not an
odds product.  The block is display-only: it never feeds
back into the issued forecast, the marks, the bets or any post,
and it is attached to the assembled detail at the same final
point as the stable comments.

おすすめ (the recommended view, user order 2026-12-06): a third
bet plan pooled from the two forecasts' MARKS — never from
averaging their probabilities (that construction was proposed
and explicitly cancelled by the user).  The pool is every horse
carrying a mark in either forecast; a horse marked by both is
treated preferentially (axis side).  The pooled priority order
feeds the same ticket-plan assembler as step 7, and the block
is attached as detail["recommended"] beside the fourPillar
block.  A race with no fourPillar block gets no おすすめ.

合わせた印 (the combined marks, user order 2026-12-06,
corrected the same night): the 市場 and オリジナル marks laid
side by side, each kept exactly as its forecast dealt it —
never scored, never added, never re-ranked.  A scored blend
was built first and the user rejected it ("市場の印とオリン
ジナルの印を合わせてってゆうとんねん"), then confirmed this
form on a 中京11R sample.  Attached as detail["combinedMarks"]:
per horse, the two marks it carries, and a by-mark list that
pairs, for every mark, the market horse(s) with the original
horse(s).  The lists are mark-agnostic — the original's marks
are expected to grow beyond the fixed five (extra △, 注,
押さえ), and whatever a forecast deals passes through
untouched.  A race with no fourPillar block gets no combined
marks either.
"""
from __future__ import annotations

import json
import math
import statistics
from datetime import date as _date
from pathlib import Path
from typing import Any

VERSION = "original-v1"
SOFTMAX_T = 2.5
MARKS = ("◎", "○", "▲", "△", "☆")

COMMENT_POSITIVE = (
    "良化", "上積み", "好調", "絶好調", "上向", "状態は良", "状態が良",
    "デキは良", "出来は良", "勝ち負け", "好感触", "万全",
)
COMMENT_NEGATIVE = (
    "様子見", "叩いて", "叩き台", "太め", "重め", "不安", "割引",
    "厳しい", "苦しい", "使いつつ", "成長途上", "まだ途上", "物足りな",
    "次走に期待", "次走こそ",
)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _dist_band(dist: Any) -> int:
    try:
        return (int(dist) // 200) * 200
    except (TypeError, ValueError):
        return 0


# ------------------------------------------------------------------
# Aggregates folded from the results archive (history for the
# bias call and the rider tables).  Only race days strictly before
# the pack's date are folded.
# ------------------------------------------------------------------

def _new_bias() -> dict:
    return {"tot": 0, "wins": 0, "fR": 0, "fW": 0, "bR": 0, "bW": 0,
            "iR": 0, "iW": 0, "oR": 0, "oW": 0}


def _fold_race(race: dict, bias3: dict, bias2: dict,
               jock_all: dict, jock_track: dict, day_jock: dict) -> None:
    fins = [f for f in (race.get("finishers") or [])
            if isinstance(f, dict) and f.get("finish") is not None]
    if not fins:
        return
    n = len(fins)
    track = race.get("track")
    surf = race.get("surface")
    band = _dist_band(race.get("distance"))
    for f in fins:
        cp = [c for c in (f.get("cornerPositions") or []) if c is not None]
        cp_f = (cp[0] / n) if cp else None
        win = 1 if f.get("finish") == 1 else 0
        if surf:
            for store, key in ((bias3, (track, surf, band)),
                               (bias2, (track, surf))):
                b = store.setdefault(key, _new_bias())
                b["tot"] += 1
                b["wins"] += win
                if cp_f is not None:
                    if cp_f <= 0.34:
                        b["fR"] += 1
                        b["fW"] += win
                    if cp_f >= 0.67:
                        b["bR"] += 1
                        b["bW"] += win
                try:
                    rn = float(f.get("horseNumber") or 0) / n
                except (TypeError, ValueError):
                    rn = 0.0
                if rn and rn <= 1 / 3:
                    b["iR"] += 1
                    b["iW"] += win
                if rn >= 2 / 3:
                    b["oR"] += 1
                    b["oW"] += win
        jk = str(f.get("jockey") or "").strip()
        if jk:
            ja = jock_all.setdefault(
                jk, {"runs": 0, "wins": 0, "earlySum": 0.0, "earlyN": 0})
            ja["runs"] += 1
            ja["wins"] += win
            if cp_f is not None:
                ja["earlySum"] += cp_f
                ja["earlyN"] += 1
            jt = jock_track.setdefault((jk, track), {"runs": 0, "wins": 0})
            jt["runs"] += 1
            jt["wins"] += win
            dj = day_jock.setdefault(jk, [0, 0])
            dj[0] += 1
            dj[1] += win


def build_aggregates(days) -> dict:
    """days: iterable of (date, races-dict), chronological."""
    bias3: dict = {}
    bias2: dict = {}
    jock_all: dict = {}
    jock_track: dict = {}
    jock_form: dict = {}   # jockey -> [(date, runs, wins)] per day
    through = ""
    for date, races in days:
        if date:
            through = max(through, str(date))
        day_jock: dict = {}
        for race in (races or {}).values():
            if isinstance(race, dict):
                _fold_race(race, bias3, bias2, jock_all, jock_track,
                           day_jock)
        for jk, (runs, wins) in day_jock.items():
            jock_form.setdefault(jk, []).append((str(date), runs, wins))
    return {"bias3": bias3, "bias2": bias2, "jockAll": jock_all,
            "jockTrack": jock_track, "jockForm": jock_form,
            "through": through}


_AGG_CACHE: dict = {}


def _results_dir(out_dir: Path):
    here = out_dir.resolve()
    for cand in (here, *here.parents):
        res = cand / "rewrite" / "data" / "research" / "results"
        if res.is_dir():
            return res
    return None


def _load_aggregates(results_dir: Path, before_date: str) -> dict:
    key = (str(results_dir), before_date)
    if key in _AGG_CACHE:
        return _AGG_CACHE[key]
    days = []
    for fp in sorted(results_dir.glob("*.json")):
        date = fp.stem
        if not (len(date) == 10 and date < before_date):
            continue
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        races = d.get("races") if isinstance(d, dict) else None
        if isinstance(races, dict):
            days.append((str(d.get("date") or date), races))
    agg = build_aggregates(days)
    _AGG_CACHE[key] = agg
    return agg


def _shrunk_rate(wins: int, runs: int, base: float, k: float = 25.0) -> float:
    return (wins + k * base) / (runs + k) if runs > 0 else base


def _history_bias(agg: dict, track, surf, band) -> dict:
    """The course's historical lean: front/closer and inner/outer
    ratios against the course's own base rate (shrinkage-folded)."""
    out = {"frontBack": "neutral", "innerOuter": "neutral"}
    if not agg:
        return out
    for store, key in ((agg["bias3"], (track, surf, band)),
                       (agg["bias2"], (track, surf))):
        b = store.get(key)
        if b and b["tot"] >= 500 and b["fR"] >= 60 and b["bR"] >= 60:
            base = b["wins"] / b["tot"]
            if base <= 0:
                continue
            fr = _shrunk_rate(b["fW"], b["fR"], base) / base
            br = _shrunk_rate(b["bW"], b["bR"], base) / base
            ir = _shrunk_rate(b["iW"], b["iR"], base) / base
            orr = _shrunk_rate(b["oW"], b["oR"], base) / base
            if fr >= 1.30 and fr > br:
                out["frontBack"] = "front"
            elif br >= 1.30 and br > fr:
                out["frontBack"] = "closer"
            if ir >= 1.30 and ir > orr:
                out["innerOuter"] = "inner"
            elif orr >= 1.30 and orr > ir:
                out["innerOuter"] = "outer"
            return out
    return out


# ------------------------------------------------------------------
# Today's bias at the same course, from the day model's own
# resulted races (procedure step 1/3: 当日の同じコースの結果).
# ------------------------------------------------------------------

def _today_bias(details: dict, track, surf, exclude_id) -> dict:
    """front/closer + inner/outer calls from today's finished races
    at the same track and surface.  Needs at least two resulted
    races before it says anything."""
    front_top = back_top = inner_top = outer_top = top_total = 0
    races = 0
    for rid, det in (details or {}).items():
        if rid == exclude_id or not isinstance(det, dict):
            continue
        if det.get("track") != track or det.get("surface") != surf:
            continue
        res = det.get("result") or {}
        fins = [f for f in (res.get("finishers") or [])
                if isinstance(f, dict) and f.get("finish") is not None]
        if not fins:
            continue
        races += 1
        n = len(fins)
        for f in fins:
            if f["finish"] > 3:
                continue
            top_total += 1
            cp = [c for c in (f.get("cornerPositions") or [])
                  if c is not None]
            if cp:
                rel = cp[0] / n
                if rel <= 0.34:
                    front_top += 1
                elif rel >= 0.67:
                    back_top += 1
            try:
                rn = float(f.get("horseNumber") or 0) / n
            except (TypeError, ValueError):
                rn = 0.0
            if rn and rn <= 1 / 3:
                inner_top += 1
            elif rn >= 2 / 3:
                outer_top += 1
    out = {"frontBack": None, "innerOuter": None, "races": races}
    if races >= 2 and top_total >= 6:
        if front_top / top_total >= 0.60:
            out["frontBack"] = "front"
        elif back_top / top_total >= 0.50:
            out["frontBack"] = "closer"
        if inner_top / top_total >= 0.60:
            out["innerOuter"] = "inner"
        elif outer_top / top_total >= 0.50:
            out["innerOuter"] = "outer"
    return out


# ------------------------------------------------------------------
# Per-horse inputs from the pack itself.
# ------------------------------------------------------------------

def _recent_runs(horse: dict) -> list:
    """Last five runs, most recent first.  Each run keeps the
    fields the procedure reads: running order (corner positions),
    the margin to the winner, the finish and the field size, and
    the class evidence (opponentLevel) where the pack carries it.
    Fields a pack does not carry stay None and the rules that need
    them simply do not fire — nothing is reconstructed."""
    raw = [r for r in (horse.get("recentRaces") or []) if isinstance(r, dict)]
    raw.sort(key=lambda r: str(r.get("date") or ""), reverse=True)
    out = []
    for r in raw[:5]:
        try:
            n = int(r.get("fieldSize") or 0)
        except (TypeError, ValueError):
            n = 0
        try:
            finish = int(r.get("finish"))
        except (TypeError, ValueError):
            finish = None
        cp = [c for c in (r.get("cornerPositions") or []) if c is not None]
        cp_f = (cp[0] / n) if (cp and n) else None
        led = bool(cp and cp[0] == 1)
        margin = r.get("marginSeconds")
        if margin is None:
            margin = r.get("timeBehindWinner")
        try:
            margin = float(margin) if margin is not None else None
        except (TypeError, ValueError):
            margin = None
        level = r.get("opponentLevel")
        try:
            level = float(level) if level is not None else None
        except (TypeError, ValueError):
            level = None
        surf = str(r.get("surface") or "")
        if surf == "ダ":
            surf = "ダート"
        out.append({
            "date": str(r.get("date") or ""), "finish": finish, "n": n,
            "cpF": cp_f, "led": led, "margin": margin, "level": level,
            "track": r.get("track"), "surface": surf,
            "distance": r.get("distance"),
            "condition": r.get("condition"),
        })
    return out


def _style_of(runs: list):
    xs = [r["cpF"] for r in runs if r["cpF"] is not None]
    if len(xs) < 2:
        return None, None
    m = statistics.median(xs)
    return ("F" if m <= 0.34 else ("B" if m >= 0.67 else "M")), m


def _run_score(run: dict) -> float:
    """One run's ability reading: where it finished in the field
    and how far behind the winner it was, weighted by the class
    evidence when the pack carries it (opponentLevel)."""
    pct = run["finish"] / run["n"]
    margin = run["margin"]
    m = min(max(margin, 0.0), 4.0) if margin is not None else 2.0
    score = (1.0 - pct) * 6.0 - m * 1.5
    if run["level"] is not None:
        score *= _clamp(1.0 + 0.03 * (run["level"] - 5.0), 0.85, 1.25)
    return score


def _ability(horse_runs: list, detail: dict, all_bases: list):
    """Procedure step 4: ability from the last five runs, plus the
    distance / course / going aptitude read off the horse's own
    record.  Returns (score, reasons)."""
    reasons = []
    known = [r for r in horse_runs
             if r["finish"] is not None and r["n"]]
    if not known:
        return None, reasons
    weights = [1.0, 0.85, 0.7, 0.6, 0.5]
    scores = [_run_score(r) for r in known]
    wsum = sum(weights[i] for i in range(len(scores)))
    base = sum(scores[i] * weights[i] for i in range(len(scores))) / wsum
    score = base

    def _aptitude(key_fn, target, label_pos, label_neg, cap=1.0):
        nonlocal score
        here = [s for r, s in zip(known, scores) if key_fn(r) == target]
        rest = [s for r, s in zip(known, scores) if key_fn(r) != target]
        if len(here) >= 2 and rest:
            diff = _clamp(statistics.mean(here) - statistics.mean(rest),
                          -cap, cap)
            if diff >= 0.4:
                reasons.append({"step": "ability", "points": round(diff, 1),
                                "label": label_pos})
                score += diff
            elif diff <= -0.4:
                reasons.append({"step": "ability", "points": round(diff, 1),
                                "label": label_neg})
                score += diff

    _aptitude(lambda r: r["track"], detail.get("track"),
              "当該コースで好走が多い", "当該コースで結果が出ていない")
    _aptitude(lambda r: r["surface"], detail.get("surface"),
              "この馬場種別で好走が多い", "この馬場種別で結果が出ていない")

    dist = detail.get("distance")
    if dist:
        def _near(r):
            d = r.get("distance")
            return None if not d else (
                "near" if abs(float(d) - float(dist)) <= 200 else "far")
        _aptitude(_near, "near",
                  "近い距離で好走が多い", "近い距離で結果が出ていない")
    cond = detail.get("condition")
    if cond:
        _aptitude(lambda r: r["condition"], cond,
                  "この馬場状態で好走が多い", "この馬場状態で結果が出ていない",
                  cap=0.7)
    # Ability evidence worth naming on its own.
    if len(known) >= 4 and sum(1 for r in known if r["finish"] <= 3) >= 3:
        reasons.append({"step": "ability", "points": 0,
                        "label": "近5走で3着内が安定"})
    lat = known[0]
    if (lat["finish"] is not None and lat["finish"] >= 4
            and lat["margin"] is not None and lat["margin"] <= 0.5
            and lat["level"] is not None and lat["level"] >= 7):
        reasons.append({"step": "ability", "points": 0,
                        "label": "前走は格の高いレースで着差の小さい敗戦"})
    return score, reasons


def _comment_points(text: str) -> int:
    if not text:
        return 0
    pos = any(p in text for p in COMMENT_POSITIVE)
    neg = any(p in text for p in COMMENT_NEGATIVE)
    if pos and not neg:
        return 1
    if neg and not pos:
        return -1
    return 0


# ------------------------------------------------------------------
# Ticket plan (procedure step 7).
# ------------------------------------------------------------------

def _ticket_plan(ranked: list, odds: dict | None = None, circuit: str = "nar") -> dict:
    """ranked: horses sorted by final rank, each with probability.
    odds: {horse number: win odds} at plan time (optional).

    2026-12-09 (owner: 1と2 — よく当たる本線＋たまに大きい穴; 3連単は買う人に任せる).
    Checked on the settled payouts of Aug-Nov (NAR 3,028 / JRA 622 races,
    walk-forward original probabilities, two halves):
      本線 複勝 ◎ 1点      NAR hit 70-71% ROI 87%;  JRA hit 50% ROI 77%
      穴   3連複 ◎・○・穴 1点  NAR hit 7-8% ROI 89% / 103%
    where 穴 is the original's highest-ranked horse (after ◎) at 10x or
    more in the win odds, and ○ is the best other horse.  Odds are used
    only to name the 穴 — the marks stay odds-free.
    """
    if len(ranked) < 3:
        return {"type": "見送り", "axis": [], "partners": [],
                "combos": [], "legs": [], "note": "頭数が少なく買い目を作らない"}
    nos = [int(h["horseNumber"]) for h in ranked]
    legs = [{"kind": "複勝", "label": "本線", "combos": [[nos[0]]]}]
    ana = None
    if odds and len(nos) >= 6:
        ana = next((n for n in nos[1:] if (odds.get(n) or odds.get(str(n)) or 0) >= 10), None)
    if ana is not None and circuit == "jra":
        # 2026-12-09 (owner: やろか): JRA 穴 = the 穴 horse's 複勝.
        # Aug-Nov 620 JRA races: 穴 複勝 hit 21% ROI 103% (106/97 by
        # half); the 3連複 ◎○穴 was 99% (146/26), the open-race 馬連 72%.
        legs.append({"kind": "複勝", "label": "穴", "combos": [[ana]], "ana": ana})
        return {"type": "本線＋穴", "axis": [nos[0]], "partners": [ana],
                "combos": [c for leg in legs for c in leg["combos"]], "legs": legs,
                "note": "本線は◎の複勝。穴は単勝10倍以上で評価が一番高い馬の複勝"}
    if ana is not None:
        second = nos[1] if nos[1] != ana else nos[2]
        legs.append({"kind": "3連複", "label": "穴", "combos": [sorted([nos[0], second, ana])],
                     "ana": ana})
        # 2026-12-09 (owner: 両方): 穴押さえ = ◎・○ and the next 10x+
        # horse, so a buyer can take 穴 alone (1点) or both (2点).
        # NAR <1400m Aug-Nov: 1点 hit 8.2% ROI 150% (115/157/157/139 by
        # month), 2点 hit 13.2% ROI 104% (94/107/101/109).
        ana2 = next((n for n in nos[1:] if n not in (ana, second)
                     and nos.index(n) > nos.index(ana)
                     and (odds.get(n) or odds.get(str(n)) or 0) >= 10), None)
        if ana2 is not None:
            legs.append({"kind": "3連複", "label": "穴押さえ",
                         "combos": [sorted([nos[0], second, ana2])], "ana": ana2})
    partners = [l["ana"] for l in legs if "ana" in l]
    return {"type": "本線＋穴" if ana is not None else "複勝",
            "axis": [nos[0]], "partners": partners,
            "combos": [c for leg in legs for c in leg["combos"]], "legs": legs,
            "note": ("本線は◎の複勝。穴は◎・○と、単勝10倍以上で評価が一番高い馬の3連複1点"
                     + ("。穴押さえは◎・○と次の10倍以上の馬（2点で買うなら一緒に）"
                        if len(partners) > 1 else "")
                     if ana is not None else "◎の複勝1点")}

# ------------------------------------------------------------------
# Evaluation (the owner's procedure, steps 2-7).
# ------------------------------------------------------------------

def evaluate_detail(detail: dict, agg: dict, today_bias: dict = None):
    """Build the fourPillar (オリジナル) block for one detail."""
    if not isinstance(detail, dict):
        return None
    horses = [h for h in (detail.get("horses") or [])
              if isinstance(h, dict) and not h.get("scratched")]
    runners = []
    for h in horses:
        try:
            no = int(h.get("horseNumber") or 0)
        except (TypeError, ValueError):
            continue
        if no >= 1:
            runners.append({"horseNumber": no, "raw": h})
    if len(runners) < 2:
        return None
    n = len(runners)
    track = detail.get("track")
    surf = detail.get("surface")
    band = _dist_band(detail.get("distance"))
    is_jra = str(detail.get("circuit") or "") == "中央" \
        or str(detail.get("id") or "").startswith("jra-")
    race_date = str(detail.get("date") or "")

    # --- step 1/4 inputs: runs, style, ability ---
    info = {}
    bases = []
    for r in runners:
        runs = _recent_runs(r["raw"])
        style, med = _style_of(runs)
        info[r["horseNumber"]] = {"runs": runs, "style": style,
                                  "medianCpF": med, "ability": None,
                                  "reasons": []}
    for r in runners:
        sc, rs = _ability(info[r["horseNumber"]]["runs"], detail, bases)
        info[r["horseNumber"]]["ability"] = sc
        info[r["horseNumber"]]["reasons"].extend(rs)
        if sc is not None:
            bases.append(sc)
    if not bases:
        return None
    bases_sorted = sorted(bases)
    debut_fill = bases_sorted[max(0, int(len(bases_sorted) * 0.3) - 1)] - 0.5
    for r in runners:
        ent = info[r["horseNumber"]]
        if ent["ability"] is None:
            ent["ability"] = debut_fill
            ent["reasons"].append({"step": "ability", "points": 0,
                                    "label": "過去走の材料がなく能力は控えめに評価"})

    # --- step 2: shape ---
    lead = []
    for r in runners:
        ent = info[r["horseNumber"]]
        led_count = sum(1 for run in ent["runs"] if run["led"])
        ent["lead"] = bool(
            led_count >= 1
            or (ent["medianCpF"] is not None and ent["medianCpF"] <= 0.25))
        if ent["lead"]:
            lead.append(r["horseNumber"])
    pace = "スロー" if len(lead) <= 1 else ("平均" if len(lead) <= 3 else "ハイ")

    # --- step 3: bias (today first, history behind it) ---
    hist = _history_bias(agg, track, surf, band)
    bias = {"frontBack": hist["frontBack"], "frontBackSource": "history",
            "innerOuter": hist["innerOuter"], "innerOuterSource": "history",
            "todayRaces": 0}
    if today_bias:
        bias["todayRaces"] = today_bias.get("races", 0)
        if today_bias.get("frontBack"):
            bias["frontBack"] = today_bias["frontBack"]
            bias["frontBackSource"] = "today"
        if today_bias.get("innerOuter"):
            bias["innerOuter"] = today_bias["innerOuter"]
            bias["innerOuterSource"] = "today"

    # --- step 5: overlay ability with position ---
    for r in runners:
        no = r["horseNumber"]
        ent = info[no]
        st = ent["style"]
        pos = 0.0
        if st == "F":
            if pace == "スロー":
                pos += 1.0
                ent["reasons"].append({"step": "pace", "points": 1.0,
                                        "label": "スロー想定で先行が有利"})
            elif pace == "ハイ":
                pos -= 1.0
                ent["reasons"].append({"step": "pace", "points": -1.0,
                                        "label": "ハイ想定で先行は競り合いが不利"})
        elif st == "B":
            if pace == "ハイ":
                pos += 1.0
                ent["reasons"].append({"step": "pace", "points": 1.0,
                                        "label": "ハイ想定で差しが届く"})
            elif pace == "スロー":
                pos -= 1.0
                ent["reasons"].append({"step": "pace", "points": -1.0,
                                        "label": "スロー想定で後方は届きにくい"})
        if bias["frontBack"] == "front":
            if st == "F":
                pos += 0.7
                ent["reasons"].append({"step": "bias", "points": 0.7,
                                        "label": "前が残る馬場で脚質に合う"})
            elif st == "B":
                pos -= 0.7
                ent["reasons"].append({"step": "bias", "points": -0.7,
                                        "label": "前が残る馬場で脚質に合わない"})
        elif bias["frontBack"] == "closer":
            if st == "B":
                pos += 0.7
                ent["reasons"].append({"step": "bias", "points": 0.7,
                                        "label": "差しが届く馬場で脚質に合う"})
            elif st == "F":
                pos -= 0.7
                ent["reasons"].append({"step": "bias", "points": -0.7,
                                        "label": "差しが届く馬場で脚質に合わない"})
        rn = no / n
        if bias["innerOuter"] == "inner":
            if rn <= 1 / 3:
                pos += 0.5
                ent["reasons"].append({"step": "bias", "points": 0.5,
                                        "label": "内が伸びる馬場で内の馬番"})
            elif rn >= 2 / 3:
                pos -= 0.5
                ent["reasons"].append({"step": "bias", "points": -0.5,
                                        "label": "内が伸びる馬場で外の馬番"})
        elif bias["innerOuter"] == "outer":
            if rn >= 2 / 3:
                pos += 0.5
                ent["reasons"].append({"step": "bias", "points": 0.5,
                                        "label": "外が伸びる馬場で外の馬番"})
            elif rn <= 1 / 3:
                pos -= 0.5
                ent["reasons"].append({"step": "bias", "points": -0.5,
                                        "label": "外が伸びる馬場で内の馬番"})
        ent["position"] = pos
        ent["score5"] = ent["ability"] + pos

    # --- step 6: fine adjustment (mark moves at most one step) ---
    for r in runners:
        no = r["horseNumber"]
        ent = info[no]
        h = r["raw"]
        fine = 0.0
        runs = ent["runs"]
        if runs and race_date and runs[0]["date"]:
            try:
                y, m, d = (int(x) for x in race_date.split("-"))
                y2, m2, d2 = (int(x) for x in runs[0]["date"].split("-"))
                gap = (_date(y, m, d) - _date(y2, m2, d2)).days
            except Exception:
                gap = None
            if gap is not None and gap >= 120:
                fine -= 0.4
                ent["reasons"].append({"step": "fine", "points": -0.4,
                                        "label": "休み明けで割り引き"})
            elif gap is not None and gap <= 8:
                fine -= 0.2
                ent["reasons"].append({"step": "fine", "points": -0.2,
                                        "label": "間隔が詰まっている"})
        jk = str(h.get("jockey") or "").strip()
        if jk and agg:
            ja = agg["jockAll"].get(jk)
            if ja and ja["runs"] >= 50:
                overall = ja["wins"] / ja["runs"]
                form = agg["jockForm"].get(jk) or []
                recent = [t for t in form
                          if t[0] < race_date][-12:]
                r_runs = sum(t[1] for t in recent)
                r_wins = sum(t[2] for t in recent)
                if r_runs >= 15:
                    rr = r_wins / r_runs
                    if rr >= overall + 0.05:
                        fine += 0.4
                        ent["reasons"].append(
                            {"step": "jockey", "points": 0.4,
                             "label": "騎手が最近好調"})
                    elif rr <= overall - 0.05:
                        fine -= 0.4
                        ent["reasons"].append(
                            {"step": "jockey", "points": -0.4,
                             "label": "騎手が最近不調"})
                jt = agg["jockTrack"].get((jk, track))
                if jt and jt["runs"] >= 15:
                    tr = jt["wins"] / jt["runs"]
                    if tr >= overall + 0.04:
                        fine += 0.4
                        ent["reasons"].append(
                            {"step": "jockey", "points": 0.4,
                             "label": "騎手の当該場成績が良い"})
                    elif tr <= overall - 0.04:
                        fine -= 0.4
                        ent["reasons"].append(
                            {"step": "jockey", "points": -0.4,
                             "label": "騎手の当該場成績が良くない"})
        if is_jra:
            comment = h.get("stableComment") or {}
            text = str(comment.get("text") or "") \
                if isinstance(comment, dict) else ""
            cp = _comment_points(text)
            if cp > 0:
                fine += 0.4
                ent["reasons"].append({"step": "comment", "points": 0.4,
                                        "label": "陣営コメントが前向き"})
            elif cp < 0:
                fine -= 0.4
                ent["reasons"].append({"step": "comment", "points": -0.4,
                                        "label": "陣営コメントが慎重"})
        ent["fine"] = _clamp(fine, -0.8, 0.8)
        ent["score"] = ent["score5"] + ent["fine"]

    # Ranks after step 5, then the constrained final order: the
    # fine adjustment may move a horse's mark at most one step.
    order5 = sorted(runners, key=lambda r: (
        -info[r["horseNumber"]]["score5"], r["horseNumber"]))
    rank5 = {r["horseNumber"]: i + 1 for i, r in enumerate(order5)}
    order = sorted(runners, key=lambda r: (
        -info[r["horseNumber"]]["score"], -info[r["horseNumber"]]["score5"],
        r["horseNumber"]))
    seq = [r["horseNumber"] for r in order]
    for _ in range(200):
        bad = None
        for i, no in enumerate(seq):
            if abs((i + 1) - rank5[no]) > 1:
                bad = (i, no)
                break
        if bad is None:
            break
        i, no = bad
        step = 1 if (i + 1) < rank5[no] else -1
        seq[i], seq[i + step] = seq[i + step], seq[i]

    # --- probability: softmax of the final score (no odds),
    # dealt along the final ranking so the displayed probability
    # order always agrees with the marks (the fine adjustment may
    # have been held to its one-step limit). ---
    ability_order = sorted(
        runners, key=lambda r: (-info[r["horseNumber"]]["ability"],
                                r["horseNumber"]))
    ability_rank = {r["horseNumber"]: i + 1
                    for i, r in enumerate(ability_order)}
    top = max(info[no]["score"] for no in seq)
    weights = sorted(
        (math.exp((info[no]["score"] - top) / SOFTMAX_T) for no in seq),
        reverse=True)
    tot = sum(weights) or 1.0
    prob_by_no = {no: weights[i] / tot for i, no in enumerate(seq)}

    horses_out = []
    for i, no in enumerate(seq):
        ent = info[no]
        horses_out.append({
            "horseNumber": no,
            "abilityScore": round(ent["ability"], 2),
            "abilityRank": ability_rank[no],
            "positionPoints": round(ent["position"], 1),
            "finePoints": round(ent["fine"], 1),
            "score": round(ent["score"], 2),
            "probability": round(prob_by_no[no], 4),
            "mark": MARKS[i] if i < len(MARKS) else "",
            "reasons": ent["reasons"],
        })
    by_no = {h["horseNumber"]: h for h in horses_out}
    ranked = [by_no[no] for no in seq]
    return {
        "version": VERSION,
        "label": "オリジナル",
        "method": "owner-procedure-2026-12-06",
        "oddsUsed": False,
        "probabilityMethod": (
            f"softmax(finalScore, T={SOFTMAX_T}) dealt in final-rank order"),
        "aggregateThrough": (agg or {}).get("through") or "",
        "scenario": {"pace": pace, "leadCount": len(lead),
                     "leadHorses": lead},
        "bias": bias,
        "horses": sorted(horses_out, key=lambda h: h["horseNumber"]),
        "ticketPlan": _ticket_plan(ranked),
    }


# ------------------------------------------------------------------
# おすすめ (recommended): the two forecasts' marks, pooled.
# ------------------------------------------------------------------

MARK_POINTS = {"◎": 5, "○": 4, "▲": 3, "△": 2, "☆": 1}
RECOMMENDED_VERSION = "recommended-v1"


def _market_marks(detail: dict) -> dict:
    """The issued forecast's marks by horse number: the detail's
    predictionMarks, falling back to unifiedForecast.marks."""
    out = {}
    for m in detail.get("predictionMarks") or []:
        if isinstance(m, dict) and m.get("horseNumber") is not None:
            mark = str(m.get("mark") or "")
            if mark in MARK_POINTS:
                out[int(m["horseNumber"])] = mark
    if out:
        return out
    uf = detail.get("unifiedForecast") or {}
    for m in uf.get("marks") or []:
        if isinstance(m, dict) and m.get("horseNumber") is not None:
            mark = str(m.get("markSymbol") or "")
            if mark in MARK_POINTS:
                out[int(m["horseNumber"])] = mark
    return out


def build_recommended(detail: dict, block: dict):
    """Pool the horses marked by either forecast and build the
    おすすめ ticket plan.  Priority: horses marked by BOTH
    forecasts first (the axis side), then horses marked by one,
    ordered by their mark points.  The probability dealt along
    that order is a softmax of the pooled mark points — a
    display conversion of the priority, never an average of
    the two forecasts' probabilities and never odds.  The plan
    itself comes from the same assembler as step 7."""
    if not isinstance(detail, dict) or not isinstance(block, dict):
        return None
    try:
        market = _market_marks(detail)
        original = {}
        for h in block.get("horses") or []:
            mark = str(h.get("mark") or "")
            if mark in MARK_POINTS:
                original[int(h["horseNumber"])] = mark
        pool = []
        for no in sorted(set(market) | set(original)):
            mm = market.get(no)
            om = original.get(no)
            points = MARK_POINTS.get(mm, 0) + MARK_POINTS.get(om, 0)
            pool.append({
                "horseNumber": no,
                "marketMark": mm or "",
                "originalMark": om or "",
                "both": bool(mm and om),
                "points": points,
            })
        if len(pool) < 2:
            return None
        pool.sort(key=lambda e: (
            0 if e["both"] else 1,
            -e["points"],
            -MARK_POINTS.get(e["marketMark"], 0),
            -MARK_POINTS.get(e["originalMark"], 0),
            e["horseNumber"]))
        raw = [e["points"] + (3 if e["both"] else 0) for e in pool]
        top = max(raw)
        weights = [math.exp((r - top) / SOFTMAX_T) for r in raw]
        tot = sum(weights) or 1.0
        horses_out = []
        for i, e in enumerate(pool):
            horses_out.append({
                "horseNumber": e["horseNumber"],
                "marketMark": e["marketMark"],
                "originalMark": e["originalMark"],
                "both": e["both"],
                "points": e["points"],
                "probability": round(weights[i] / tot, 4),
                "mark": MARKS[i] if i < len(MARKS) else "",
            })
        ranked = [{"horseNumber": h["horseNumber"],
                   "probability": h["probability"]}
                  for h in horses_out]
        return {
            "version": RECOMMENDED_VERSION,
            "label": "おすすめ",
            "method": "marks-pool-union",
            "oddsUsed": False,
            "probabilityMethod": (
                "softmax(pooled mark points, both-marked bonus) "
                "dealt in pool priority order"),
            "pool": pool,
            "horses": horses_out,
            "ticketPlan": _ticket_plan(ranked),
        }
    except Exception as exc:  # the recommended view never blocks
        print("STATIC_API_RECOMMENDED_WARN", repr(exc))
        return None


# ------------------------------------------------------------------
# 合わせた印 (combined marks): the two forecasts' marks, laid
# side by side exactly as dealt — never scored or re-ranked.
# ------------------------------------------------------------------

COMBINED_VERSION = "combined-marks-v1"

# Display order for the combined list: the classic five first,
# then the wider marks the original is expected to grow into
# (注, 押さえ), then anything else in first-seen order.
COMBINED_MARK_ORDER = ("◎", "○", "▲", "△", "☆", "注", "押さえ")


def _verbatim_marks(detail: dict, block: dict):
    """(market, original) mark strings by horse number, exactly
    as each forecast dealt them.  Unlike _market_marks (which
    feeds the points-based おすすめ pool), nothing is filtered
    to the classic five here, so wider original marks — extra
    △, 注, 押さえ — pass through untouched."""
    market = {}
    for m in detail.get("predictionMarks") or []:
        if isinstance(m, dict) and m.get("horseNumber") is not None:
            mark = str(m.get("mark") or "")
            if mark:
                market[int(m["horseNumber"])] = mark
    if not market:
        uf = detail.get("unifiedForecast") or {}
        for m in uf.get("marks") or []:
            if isinstance(m, dict) and m.get("horseNumber") is not None:
                mark = str(m.get("markSymbol") or "")
                if mark:
                    market[int(m["horseNumber"])] = mark
    original = {}
    for h in block.get("horses") or []:
        if not isinstance(h, dict) or h.get("horseNumber") is None:
            continue
        mark = str(h.get("mark") or "")
        if mark:
            original[int(h["horseNumber"])] = mark
    return market, original


def build_combined_marks(detail: dict, block: dict):
    """The two forecasts' marks combined into one list, each
    mark kept exactly as its forecast dealt it (user order
    2026-12-06; a scored re-ranking was built first and the
    user rejected it the same night).  Returns
    {version, horses, byMark}: horses carries, per horse that
    holds any mark, the market mark and the original mark;
    byMark pairs, for every mark in display order, the horse
    number(s) each forecast gave that mark to.  Returns None
    when neither forecast marks anything.  Display-only, like
    the other views: it never feeds back into the issued
    forecast.
    """
    if not isinstance(detail, dict) or not isinstance(block, dict):
        return None
    try:
        market, original = _verbatim_marks(detail, block)
        numbers = sorted(set(market) | set(original))
        if not numbers:
            return None
        horses = [{
            "horseNumber": no,
            "marketMark": market.get(no, ""),
            "originalMark": original.get(no, ""),
        } for no in numbers]
        seen = []
        for e in horses:
            for mk in (e["marketMark"], e["originalMark"]):
                if mk and mk not in seen:
                    seen.append(mk)
        ordered = [mk for mk in COMBINED_MARK_ORDER if mk in seen]
        ordered += [mk for mk in seen if mk not in COMBINED_MARK_ORDER]
        by_mark = []
        for mk in ordered:
            by_mark.append({
                "mark": mk,
                "market": [e["horseNumber"] for e in horses
                           if e["marketMark"] == mk],
                "original": [e["horseNumber"] for e in horses
                             if e["originalMark"] == mk],
            })
        return {"version": COMBINED_VERSION,
                "horses": horses, "byMark": by_mark}
    except Exception as exc:  # the combined view never blocks
        print("STATIC_API_COMBINED_MARKS_WARN", repr(exc))
        return None


# ------------------------------------------------------------------
# Attach (same final-point pattern as attach_stable_comments).
# ------------------------------------------------------------------

def attach_four_pillar(model, out_dir: Path) -> dict:
    """Attach the fourPillar block to every detail.  Fail-soft:
    any problem leaves the model untouched.  Returns counts."""
    report = {"races": 0, "horses": 0, "recommended": 0, "combined": 0}
    date = str(getattr(model, "date", "") or "")
    if not (len(date) == 10 and date[4] == "-" and date[7] == "-"):
        return report
    try:
        results_dir = _results_dir(out_dir)
        agg = _load_aggregates(results_dir, date) if results_dir else None
        details = getattr(model, "details", None) or {}
        for rid, detail in details.items():
            if not isinstance(detail, dict):
                continue
            tb = _today_bias(details, detail.get("track"),
                             detail.get("surface"), rid)
            block = evaluate_detail(detail, agg, tb)
            if block is None:
                continue
            detail["fourPillar"] = block
            report["races"] += 1
            report["horses"] += len(block["horses"])
            rec = build_recommended(detail, block)
            if rec is not None:
                detail["recommended"] = rec
                report["recommended"] += 1
            # The scored blend (mixedMarks) is retired: drop any
            # stale copy a previous build left on the detail.
            detail.pop("mixedMarks", None)
            combined = build_combined_marks(detail, block)
            if combined is not None:
                detail["combinedMarks"] = combined
                report["combined"] += 1
    except Exception as exc:  # the original view never blocks a build
        print("STATIC_API_FOUR_PILLAR_WARN", repr(exc))
        return {"races": 0, "horses": 0, "recommended": 0, "combined": 0}
    if report["races"]:
        print("STATIC_API_FOUR_PILLAR", date,
              "races", report["races"], "horses", report["horses"],
              "recommended", report["recommended"],
              "combined", report["combined"])
    return report
