"""Nightly review of the original (オリジナル) forecast — step 8.

User order (2026-12-06, ~/workspace/original-method/PROCEDURE.md):
the owner's odds-free procedure ends with an answer check (手順8:
答え合わせ) — for every race that went wrong, record WHERE it went
wrong: the shape call (展開), the bias call (バイアス), the ability
reading (能力), or the ticket construction (買い方).  The
generation side (scripts/arvexq_four_pillar.py, PR #670) records
the pace call, the bias call, the ability ranking and the ticket
plan in each pack's fourPillar block precisely so this job can do
that classification; this script is the other half.

Every night, for every published date whose packs carry a
fourPillar block and a settled result, this job scores the
original view against the issued (市場) view — ◎ win rate, winner
containment in the top 3 / top 5 marks, log loss — scores the
procedure's own ticket plan, and classifies each missed race:

The researched original (PR #675) stamps △ on several horses
and adds 注 / 押さえ.  A mark therefore maps to a set of horses,
never a single horse: every △ counts toward the top-5 rates,
while 注 / 押さえ count only as "marked" (winnerMarked) and
take no top-5 slot, so the top-5 frame stays ◎○▲△☆.

  展開    the shape call was wrong: the predicted lead horses did
          not go forward, or the finish came from the opposite
          side of the field than the pace call implied.
  バイアス the bias call (front/closer, inner/outer) was
          non-neutral and the race was decided the opposite way.
  買い方  the marks had the finish (winner in the top 5 marks and
          at least two of the actual top 3 in the top 5) but the
          ticket plan still missed — or the plan passed (見送り)
          a race the ◎ won.
  能力    the winner sat in the bottom half of the original's
          own ability ranking: the ability reading never had it.
  その他  none of the checks fired; the miss is left honestly
          unclassified rather than forced into a box.

Classification uses the first corner position of the actual
finishers (the packs carry cornerPositions once a result is in).
Checks that need corner data simply do not fire when it is
missing.  A race whose ◎ won is a hit and is not classified,
except the 見送り case above.

Outputs (rebuilt in full each run, idempotent):
  rewrite/data/original_review/rows.jsonl
  rewrite/data/original_review/summary.json

印の処置 (2026-12-13, owner-approved): each row also records
the owner's mark yardsticks — honmeiTop3Hit (the ◎ finished
in the top 3), the top-5-frame marked horses and how many of
them finished on the board, the material inserts flagged at
build time (materialInsert) and how many of them boarded,
and the dropped base horses recorded by the insert cap and
how many of them boarded.  The summary aggregates these as
honmeiTop3Rate / markedTop5Rate / insertTop5Rate /
droppedBaseTop5Rate on the original side.

Review only: generation, packs and posts are never touched.
Races with a fourPillar block but no settled result yet are
listed as pending and kept out of the aggregates.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "arvexq" / "ui" / "static" / "api-static"
OUT_DIR = ROOT / "rewrite" / "data" / "original_review"
JST = timezone(timedelta(hours=9))

MARKS_TOP3 = ("◎", "○", "▲")
MARKS_TOP5 = ("◎", "○", "▲", "△", "☆")
# Marks outside the top-5 frame.  The researched original
# (PR #675) stamps △ on several horses and adds 注 / 押さえ:
# they count as marked horses, but they do not take a top-5
# slot, so the top-5 frame stays ◎○▲△☆ as before.
MARKS_EXTRA = ("注", "押", "押さえ")
CATEGORIES = ("展開", "バイアス", "買い方", "能力", "その他")


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------
# Actuals: what really happened, read off the settled finishers.
# ------------------------------------------------------------------

def _settled_finishers(detail: dict):
    """Finishers of a settled race, or None.  A race counts as
    settled when its result carries a full podium (finishes 1-3);
    the result status string is recorded but not required, since
    some lanes publish finishers before the status flips."""
    res = detail.get("result") or {}
    fins = [f for f in (res.get("finishers") or [])
            if isinstance(f, dict) and f.get("finish") is not None
            and f.get("horseNumber") is not None]
    have = {f["finish"] for f in fins}
    if not ({1, 2, 3} <= have):
        return None
    return sorted(fins, key=lambda f: (f["finish"], f["horseNumber"]))


def _actuals(fins: list) -> dict:
    n = len(fins)
    by_no = {}
    for f in fins:
        cp = [c for c in (f.get("cornerPositions") or []) if c is not None]
        rel = (cp[0] / n) if cp else None
        by_no[int(f["horseNumber"])] = {
            "finish": f["finish"], "relFirst": rel}
    top3 = [int(f["horseNumber"]) for f in fins if f["finish"] <= 3]
    winners = [int(f["horseNumber"]) for f in fins if f["finish"] == 1]

    def _share(pred):
        vals = [by_no[no]["relFirst"] for no in top3
                if by_no[no]["relFirst"] is not None]
        if len(vals) < 2:
            return None
        return sum(1 for v in vals if pred(v))

    front_top3 = _share(lambda v: v <= 0.34)
    back_top3 = _share(lambda v: v >= 0.67)
    inner_top3 = sum(1 for no in top3 if no / n <= 1 / 3)
    outer_top3 = sum(1 for no in top3 if no / n >= 2 / 3)
    return {"n": n, "byNo": by_no, "top3": top3, "winners": winners,
            "frontTop3": front_top3, "backTop3": back_top3,
            "innerTop3": inner_top3, "outerTop3": outer_top3}


# ------------------------------------------------------------------
# The four checks (procedure step 8).
# ------------------------------------------------------------------

def _pace_check(scenario: dict, act: dict):
    notes = []
    pace = (scenario or {}).get("pace")
    lead = (scenario or {}).get("leadHorses") or []
    ran = [no for no in lead
           if act["byNo"].get(no, {}).get("relFirst") is not None]
    if len(ran) >= 2:
        went = sum(1 for no in ran if act["byNo"][no]["relFirst"] <= 0.34)
        if went * 2 < len(ran):
            notes.append(
                f"逃げ候補{len(ran)}頭のうち前に行けたのは{went}頭だけだった")
    if act["backTop3"] is not None and pace == "スロー" \
            and act["backTop3"] >= 2:
        notes.append("スロー想定だったが上位3頭のうち2頭以上が後方から決着した")
    if act["frontTop3"] is not None and pace == "ハイ" \
            and act["frontTop3"] >= 2:
        notes.append("ハイ想定だったが上位3頭のうち2頭以上が前の位置で決着した")
    return notes


def _bias_check(bias: dict, act: dict):
    notes = []
    fb = (bias or {}).get("frontBack")
    if fb == "front" and act["backTop3"] is not None \
            and act["backTop3"] >= 2:
        notes.append("前が残る馬場と見たが上位3頭のうち2頭以上が後方から決着した")
    elif fb == "closer" and act["frontTop3"] is not None \
            and act["frontTop3"] >= 2:
        notes.append("差しが届く馬場と見たが上位3頭のうち2頭以上が前で決着した")
    io = (bias or {}).get("innerOuter")
    if io == "inner" and act["outerTop3"] >= 2 and act["innerTop3"] == 0:
        notes.append("内が伸びる馬場と見たが上位3頭は外の馬番ばかりだった")
    elif io == "outer" and act["innerTop3"] >= 2 and act["outerTop3"] == 0:
        notes.append("外が伸びる馬場と見たが上位3頭は内の馬番ばかりだった")
    return notes


def _ticket_hit(plan: dict, act: dict):
    """True/False for a placed ticket, None for 見送り / unknown."""
    if not isinstance(plan, dict):
        return None
    kind = plan.get("type")
    if not kind or kind == "見送り":
        return None
    combos = [set(c) for c in (plan.get("combos") or []) if c]
    top3 = set(act["top3"])
    if kind in ("3連複流し", "3連複ボックス"):
        if combos:
            return top3 in combos
        pool = set(plan.get("axis") or []) | set(plan.get("partners") or [])
        return top3 <= pool
    if kind == "馬連":
        first2 = {no for no, a in act["byNo"].items() if a["finish"] <= 2}
        return first2 in combos if combos else None
    if kind == "ワイド":
        return any(c <= top3 for c in combos) if combos else None
    return None


def _market_probs(detail: dict) -> dict:
    odds = {}
    for h in detail.get("horses") or []:
        o = h.get("winOdds")
        if isinstance(o, (int, float)) and o > 1.0 \
                and h.get("horseNumber") is not None:
            odds[int(h["horseNumber"])] = float(o)
    tot = sum(1.0 / o for o in odds.values())
    if tot <= 0:
        return {}
    return {no: (1.0 / o) / tot for no, o in odds.items()}


def _marks_by_mark(rows) -> dict:
    """mark -> set of horse numbers.

    A mark maps to a set, never a single horse: the researched
    original (PR #675) stamps △ on several horses, and 注 /
    押さえ exist alongside the top-5 marks.  A single-horse
    map silently drops every △ after the first."""
    out = {}
    for row in rows or []:
        if isinstance(row, dict) and row.get("mark") \
                and row.get("horseNumber") is not None:
            out.setdefault(str(row["mark"]), set()).add(
                int(row["horseNumber"]))
    return out


def _coerce_no(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _top_horse(by_mark: dict, mark: str, orig: dict):
    """The single horse carrying `mark` (◎ is unique by
    construction).  Deterministic pick by final rank, then
    ability rank, then horse number if the data ever
    carries the mark twice."""
    cands = by_mark.get(mark) or set()
    if not cands:
        return None
    return min(cands, key=lambda no: (
        (orig.get(no) or {}).get("finalRank") or 999,
        (orig.get(no) or {}).get("abilityRank") or 999, no))


# ------------------------------------------------------------------
# One race: score both views, score the ticket, classify a miss.
# ------------------------------------------------------------------

def review_race(detail: dict):
    """(row, pending) — row is None when the race has no
    fourPillar block at all; pending is True when the block is
    there but the result has not settled."""
    fp = detail.get("fourPillar")
    if not isinstance(fp, dict):
        return None, False
    fins = _settled_finishers(detail)
    if fins is None:
        return None, True
    act = _actuals(fins)
    winners = act["winners"]
    winner = winners[0]

    orig = {int(h["horseNumber"]): h for h in (fp.get("horses") or [])
            if isinstance(h, dict) and h.get("horseNumber") is not None}
    orig_by_mark = _marks_by_mark(fp.get("horses") or [])
    orig_top1 = _top_horse(orig_by_mark, "◎", orig)
    orig_top3 = set().union(
        *(orig_by_mark.get(m, set()) for m in MARKS_TOP3))
    orig_top5 = set().union(
        *(orig_by_mark.get(m, set()) for m in MARKS_TOP5))
    # 注 / 押さえ are marked horses, but they take no top-5 slot.
    orig_marked = orig_top5 | set().union(
        *(orig_by_mark.get(m, set()) for m in MARKS_EXTRA))
    honmei_hit = orig_top1 in winners
    w_ent = orig.get(winner) or {}
    orig_prob = w_ent.get("probability")
    orig_ll = -math.log(max(float(orig_prob), 1e-4)) \
        if isinstance(orig_prob, (int, float)) else None
    ability_rank = w_ent.get("abilityRank")

    mk_by_mark = _marks_by_mark(detail.get("predictionMarks") or [])
    mk_top1 = _top_horse(mk_by_mark, "◎", {})
    mk_top3 = set().union(
        *(mk_by_mark.get(m, set()) for m in MARKS_TOP3))
    mk_top5 = set().union(
        *(mk_by_mark.get(m, set()) for m in MARKS_TOP5))
    mk = mk_by_mark
    mprobs = _market_probs(detail)
    mk_ll = -math.log(max(mprobs[winner], 1e-4)) \
        if winner in mprobs else None

    plan = fp.get("ticketPlan") or {}
    ticket_hit = _ticket_hit(plan, act)

    # 印の処置 (2026-12-13): the owner's yardsticks, recorded
    # every night — the ◎ is judged on finishing in the top 3,
    # every marked horse on finishing on the board (top 5).
    # Material inserts (処置2, flagged materialInsert on the
    # block's horses at build time) are scored separately
    # against the base horses they displaced (droppedBase,
    # recorded on the block by the insert cap).
    def _fin(no):
        return (act["byNo"].get(no) or {}).get("finish")

    def _in_top5(no):
        f = _fin(no)
        return f is not None and f <= 5

    honmei_top3_hit = orig_top1 is not None \
        and _fin(orig_top1) is not None and _fin(orig_top1) <= 3
    insert_nos = sorted(
        int(h["horseNumber"]) for h in (fp.get("horses") or [])
        if isinstance(h, dict) and h.get("materialInsert")
        and h.get("horseNumber") is not None)
    cap = fp.get("materialInsertCap") or {}
    dropped_nos = sorted(
        no for no in (_coerce_no(x) for x in (cap.get("droppedBase") or []))
        if no is not None)
    passed_winner = plan.get("type") == "見送り" and honmei_hit

    pace_notes = _pace_check(fp.get("scenario") or {}, act)
    bias_notes = _bias_check(fp.get("bias") or {}, act)
    marks_had_it = winner in orig_top5 \
        and len(set(act["top3"]) & orig_top5) >= 2
    betting_notes = []
    if ticket_hit is False and marks_had_it:
        betting_notes.append(
            "印は上位に勝ち馬と3着内馬を捉えていたが買い目で取りこぼした")
    if passed_winner:
        betting_notes.append("◎が勝ったのに見送りにした")
    ability_notes = []
    if isinstance(ability_rank, int) and ability_rank * 2 > len(orig):
        ability_notes.append(
            f"勝ち馬の能力順位は{ability_rank}位（{len(orig)}頭中）で下半分だった")

    flags = []
    if pace_notes:
        flags.append("展開")
    if bias_notes:
        flags.append("バイアス")
    if betting_notes:
        flags.append("買い方")
    if ability_notes:
        flags.append("能力")

    missed = not honmei_hit or passed_winner
    category = None
    if missed:
        category = "その他"
        for cand in ("展開", "バイアス", "買い方", "能力"):
            if cand in flags:
                category = cand
                break

    row = {
        "date": detail.get("date"),
        "raceId": detail.get("id"),
        "circuit": detail.get("circuit"),
        "track": detail.get("track"),
        "raceNumber": detail.get("raceNumber"),
        "title": detail.get("title"),
        "fieldSize": act["n"],
        "winners": winners,
        "top3": act["top3"],
        "original": {
            "honmei": orig_top1,
            "honmeiFinish": (act["byNo"].get(orig_top1) or {}).get("finish"),
            "honmeiHit": honmei_hit,
            "winnerInTop3": winner in orig_top3,
            "winnerInTop5": winner in orig_top5,
            # The winner carried any mark at all, 注 / 押さえ
            # included.  It is recorded for visibility only:
            # the top-5 rates keep the ◎○▲△☆ frame.
            "winnerMarked": winner in orig_marked,
            # 印の処置 yardsticks (2026-12-13): ◎ top-3 hit,
            # every top-5-frame marked horse's board rate,
            # and the insert-vs-dropped-base comparison.
            "honmeiTop3Hit": honmei_top3_hit,
            "markedHorses": sorted(orig_top5),
            "markedCount": len(orig_top5),
            "markedInTop5": sum(1 for no in orig_top5 if _in_top5(no)),
            "insertHorses": insert_nos,
            "insertCount": len(insert_nos),
            "insertInTop5": sum(1 for no in insert_nos if _in_top5(no)),
            "droppedBaseHorses": dropped_nos,
            "droppedBaseCount": len(dropped_nos),
            "droppedBaseInTop5": sum(
                1 for no in dropped_nos if _in_top5(no)),
            "winnerProbability": orig_prob,
            "logLoss": round(orig_ll, 4) if orig_ll is not None else None,
            "winnerAbilityRank": ability_rank,
            "pace": (fp.get("scenario") or {}).get("pace"),
            "leadHorses": (fp.get("scenario") or {}).get("leadHorses"),
            "biasFrontBack": (fp.get("bias") or {}).get("frontBack"),
            "biasInnerOuter": (fp.get("bias") or {}).get("innerOuter"),
        },
        "market": {
            "honmei": mk_top1,
            "honmeiFinish": (act["byNo"].get(mk_top1) or {}).get("finish")
            if mk_top1 is not None else None,
            "honmeiHit": mk_top1 in winners if mk_top1 is not None else None,
            "winnerInTop3": winner in mk_top3 if mk else None,
            "winnerInTop5": winner in mk_top5 if mk else None,
            "logLoss": round(mk_ll, 4) if mk_ll is not None else None,
        },
        "ticket": {"type": plan.get("type"), "hit": ticket_hit},
        "missed": missed,
        "category": category,
        "flags": flags,
        "notes": pace_notes + bias_notes + betting_notes + ability_notes,
    }
    return row, False


# ------------------------------------------------------------------
# Aggregates.
# ------------------------------------------------------------------

def _new_agg() -> dict:
    return {"races": 0,
            "original": {"races": 0, "honmeiHits": 0, "top3": 0,
                         "top5": 0, "logLossSum": 0.0, "logLossN": 0,
                         "honmeiTop3": 0, "markedHorses": 0,
                         "markedTop5": 0, "inserts": 0,
                         "insertTop5": 0, "droppedBase": 0,
                         "droppedBaseTop5": 0},
            "market": {"races": 0, "honmeiHits": 0, "top3": 0,
                       "top5": 0, "logLossSum": 0.0, "logLossN": 0},
            "tickets": {"placed": 0, "hits": 0},
            "categories": {c: 0 for c in CATEGORIES},
            "honmeiHitRaces": 0}


def _fold(agg: dict, row: dict) -> None:
    agg["races"] += 1
    o = row["original"]
    agg["original"]["races"] += 1
    agg["original"]["honmeiHits"] += 1 if o["honmeiHit"] else 0
    agg["original"]["top3"] += 1 if o["winnerInTop3"] else 0
    agg["original"]["top5"] += 1 if o["winnerInTop5"] else 0
    if o["logLoss"] is not None:
        agg["original"]["logLossSum"] += o["logLoss"]
        agg["original"]["logLossN"] += 1
    # 印の処置 yardsticks (2026-12-13).  .get with defaults so
    # rows written before these fields existed still fold.
    agg["original"]["honmeiTop3"] += 1 if o.get("honmeiTop3Hit") else 0
    agg["original"]["markedHorses"] += o.get("markedCount") or 0
    agg["original"]["markedTop5"] += o.get("markedInTop5") or 0
    agg["original"]["inserts"] += o.get("insertCount") or 0
    agg["original"]["insertTop5"] += o.get("insertInTop5") or 0
    agg["original"]["droppedBase"] += o.get("droppedBaseCount") or 0
    agg["original"]["droppedBaseTop5"] += \
        o.get("droppedBaseInTop5") or 0
    m = row["market"]
    if m["honmeiHit"] is not None:
        agg["market"]["races"] += 1
        agg["market"]["honmeiHits"] += 1 if m["honmeiHit"] else 0
        agg["market"]["top3"] += 1 if m["winnerInTop3"] else 0
        agg["market"]["top5"] += 1 if m["winnerInTop5"] else 0
        if m["logLoss"] is not None:
            agg["market"]["logLossSum"] += m["logLoss"]
            agg["market"]["logLossN"] += 1
    t = row["ticket"]
    if t["hit"] is not None:
        agg["tickets"]["placed"] += 1
        agg["tickets"]["hits"] += 1 if t["hit"] else 0
    if row["category"] is not None:
        agg["categories"][row["category"]] += 1
    elif o["honmeiHit"]:
        agg["honmeiHitRaces"] += 1


def _finish_agg(agg: dict) -> dict:
    out = dict(agg)
    for side in ("original", "market"):
        s = dict(agg[side])
        n = s["races"]
        s["honmeiRate"] = round(s["honmeiHits"] / n, 4) if n else None
        s["top3Rate"] = round(s["top3"] / n, 4) if n else None
        s["top5Rate"] = round(s["top5"] / n, 4) if n else None
        s["logLoss"] = round(s.pop("logLossSum") / s["logLossN"], 4) \
            if s["logLossN"] else None
        if side == "original":
            # 印の処置 yardsticks (2026-12-13): ◎ top-3 rate,
            # marked horses' board (top-5) rate, and the
            # insert vs dropped-base board rates.
            s["honmeiTop3Rate"] = round(s["honmeiTop3"] / n, 4) \
                if n else None
            s["markedTop5Rate"] = round(
                s["markedTop5"] / s["markedHorses"], 4) \
                if s["markedHorses"] else None
            s["insertTop5Rate"] = round(
                s["insertTop5"] / s["inserts"], 4) \
                if s["inserts"] else None
            s["droppedBaseTop5Rate"] = round(
                s["droppedBaseTop5"] / s["droppedBase"], 4) \
                if s["droppedBase"] else None
        out[side] = s
    t = agg["tickets"]
    out["tickets"] = {**t, "hitRate": round(t["hits"] / t["placed"], 4)
                      if t["placed"] else None}
    return out


def build(api_dir: Path):
    rows = []
    pending = []
    day_dir = api_dir / "day"
    dates = sorted(p.stem for p in day_dir.glob("*.json")) \
        if day_dir.is_dir() else []
    for date in dates:
        day = _load(day_dir / f"{date}.json") or {}
        for race in day.get("races") or []:
            rid = race.get("id") if isinstance(race, dict) else None
            if not rid:
                continue
            pack = _load(api_dir / "race" / f"{rid}.json") or {}
            detail = pack.get("detail") or pack
            if not isinstance(detail, dict):
                continue
            row, is_pending = review_race(detail)
            if row is not None:
                rows.append(row)
            elif is_pending:
                pending.append(rid)
    rows.sort(key=lambda r: (str(r["date"]), str(r["raceId"])))
    by_date: dict = {}
    by_circuit: dict = {}
    total = _new_agg()
    for row in rows:
        _fold(total, row)
        _fold(by_date.setdefault(str(row["date"]), _new_agg()), row)
        _fold(by_circuit.setdefault(str(row["circuit"]), _new_agg()), row)
    summary = {
        "version": "original-review-v1",
        "generatedAt": datetime.now(JST).isoformat(timespec="seconds"),
        "total": _finish_agg(total),
        "byDate": {d: _finish_agg(a) for d, a in sorted(by_date.items())},
        "byCircuit": {c: _finish_agg(a)
                      for c, a in sorted(by_circuit.items())},
        "pendingRaces": pending,
    }
    return rows, summary


def main() -> int:
    rows, summary = build(API)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with (OUT_DIR / "rows.jsonl").open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    (OUT_DIR / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    cats = summary["total"]["categories"]
    print("ORIGINAL_REVIEW", "races", summary["total"]["races"],
          "pending", len(summary["pendingRaces"]),
          "categories", json.dumps(cats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
