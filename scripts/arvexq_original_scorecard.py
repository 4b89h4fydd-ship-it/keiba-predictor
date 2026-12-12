#!/usr/bin/env python3
"""Original scorecard — how the original marks are doing, every day,
next to the yardsticks (owner order 2026-12-08: "成績表を自動で作る").

For every settled race that has an original block (rewrite/data/
original_researched/<date>.json) one row is recorded with:

  * the original's ◎: win / top-3, the win and place payouts
  * the same ◎ only when its expected value (original win
    probability x final win odds) is at least 1 — the bet rule under
    trial; it enters the bets only if this column keeps beating
    plain ◎ over one to two months
  * the market favourite (lowest final win odds): win, payout
  * the market column's ◎ (the issued forecast's marks): win, payout
  * the seisen (厳選) ticket of the day's scope, if the race was one:
    stake and return per its plan, 100 yen per combination

Payouts are the settled pack's own (result.payouts), so a return is
exactly what 100 yen would have paid.  The EV column uses the final
odds, i.e. slightly better information than at bet time; it is a
tracking column, not a claim of a bettable edge.

--backfill also scores walk-forward originals for dates that have no
published original (each date trained only on earlier dates by
arvexq_netkeiba_original); those rows are tagged source="walk-forward".

Outputs (rewrite/data/original_scorecard/):
  rows.jsonl   one row per race (rewritten per date, idempotent)
  summary.json totals: all / by circuit / by source, last 7 and 30 days
  summary.md   the same as a short Japanese table

    python scripts/arvexq_original_scorecard.py --dates 2026-12-07 2026-12-08
    python scripts/arvexq_original_scorecard.py --backfill 12
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date as _date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

DATA = ROOT / "rewrite" / "data"
PACKS = ROOT / "arvexq" / "ui" / "static" / "api-static"
OUT = DATA / "original_scorecard"
JST = timezone(timedelta(hours=9))


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _detail(rid: str):
    body = _load(PACKS / "race" / f"{rid}.json")
    return body.get("detail") if isinstance(body, dict) else None


def _payouts(detail: dict) -> dict:
    out = {}
    for p in ((detail.get("result") or {}).get("payouts") or []):
        if isinstance(p, dict):
            key = (str(p.get("type")), str(p.get("combination")).replace(" ", ""))
            out[key] = out.get(key, 0) + int(p.get("amount") or 0)
    return out


def _combo_key(kind: str, combo) -> str:
    nums = [int(x) for x in combo]
    if kind in ("馬連", "ワイド", "3連複", "枠連"):
        nums = sorted(nums)
    return "-".join(str(n) for n in nums)


def _plan_return(plan, pay: dict):
    stake = back = 0
    for leg in plan or []:
        kind = str(leg.get("kind") or "")
        for combo in leg.get("combos") or []:
            stake += 100
            back += pay.get((kind, _combo_key(kind, combo)), 0)
    return stake, back


AIM_MAX_ODDS = 10.0

# 直前に売れている馬 (2026-12-10): under 10x at 1.5-6 minutes before the
# off and 18%+ shorter than at 12-25 minutes before (the snapshot
# nearest 15).  Same definition as the test that found it (12/04-12/10:
# 104% at the win against 48% for the horses whose odds rose).
STEAM_MAX_ODDS, STEAM_DROP = 10.0, 0.18
_HISTORY: dict = {}


def _steam_for(rid: str, date: str):
    if date not in _HISTORY:
        snaps: dict = {}
        path = ROOT / "rewrite" / "data" / "research" / "odds_history" / f"{date}.jsonl"
        try:
            for line in open(path, encoding="utf-8"):
                try:
                    snap = json.loads(line)
                except ValueError:
                    continue
                if snap.get("win"):
                    snaps.setdefault(snap["race"], []).append(snap)
        except OSError:
            pass
        _HISTORY[date] = snaps
    ss = _HISTORY[date].get(rid) or []
    early = [x for x in ss if 12 <= x["minsToOff"] <= 25]
    late = [x for x in ss if 1.5 <= x["minsToOff"] <= 6]
    if not early or not late:
        return None
    e = min(early, key=lambda x: abs(x["minsToOff"] - 15))
    l = min(late, key=lambda x: x["minsToOff"])
    out = []
    for no, o in l["win"].items():
        was = e["win"].get(no)
        if o and was and 1 < o < STEAM_MAX_ODDS and o <= was * (1 - STEAM_DROP):
            out.append((int(no), was, o))
    return out


def score_race(rid: str, block: dict, detail: dict, seisen: dict | None, source: str):
    res = detail.get("result") or {}
    if res.get("status") != "確定":
        return None
    fin = {int(f["horseNumber"]): int(f["finish"]) for f in res.get("finishers") or []
           if isinstance(f, dict) and f.get("horseNumber") and f.get("finish")}
    if not fin:
        return None
    pay = _payouts(detail)
    odds = {int(h["horseNumber"]): float(h["winOdds"]) for h in detail.get("horses") or []
            if isinstance(h, dict) and h.get("horseNumber") and h.get("winOdds")
            and not h.get("scratched")}
    horses = [h for h in block.get("horses") or [] if isinstance(h, dict)]
    honmei = next((h for h in horses if h.get("mark") == "◎"), None)
    if not honmei:
        return None
    hn = int(honmei["horseNumber"])
    p = float(honmei.get("probability") or 0)
    ev = p * odds[hn] if hn in odds else None
    fav = min(odds, key=odds.get) if odds else None
    mk = next((int(m["horseNumber"]) for m in detail.get("predictionMarks") or []
               if isinstance(m, dict) and m.get("mark") == "◎"), None)

    def win_pay(n):
        return pay.get(("単勝", str(n)), 0) if n else 0

    row = {
        "date": str(detail.get("date") or rid.split("-", 1)[1][:10]),
        "raceId": rid, "circuit": rid[:3], "source": source,
        "method": block.get("method"),
        "honmei": hn, "honmeiProb": round(p, 4),
        "honmeiOdds": odds.get(hn), "honmeiEV": round(ev, 3) if ev is not None else None,
        "honmeiFinish": fin.get(hn),
        "honmeiWinPay": win_pay(hn), "honmeiPlacePay": pay.get(("複勝", str(hn)), 0),
        "favourite": fav, "favouriteWin": fin.get(fav) == 1 if fav else None,
        "favouriteWinPay": win_pay(fav),
        "marketHonmei": mk, "marketHonmeiWin": fin.get(mk) == 1 if mk else None,
        "marketHonmeiWinPay": win_pay(mk),
        # 2026-12-12 印の成績 (owner: 印がちゃんとつけれてからの問題):
        # how many of the actual top 3 the ◎○▲ cover, against the three
        # lowest-odds runners as the yardstick.
        "favouriteFinish": fin.get(fav) if fav else None,
        "marksTop3": sum(1 for h in horses if h.get("mark") in ("◎", "○", "▲")
                         and h.get("horseNumber") and fin.get(int(h["horseNumber"]), 99) <= 3),
        "pop3Top3": (sum(1 for n in sorted(odds, key=odds.get)[:3] if fin.get(n, 99) <= 3)
                     if len(odds) >= 3 else None),
    }
    # Half-and-half 勝率 (app racecard since 2026-12-10, owner order
    # "とりあえず半々で混ぜて"): P ∝ sqrt(p_original / win odds) over the
    # runners, the same formula the app draws (blendedByNumber in
    # app.js).  Here with the FINAL odds — the app showed whatever odds
    # the pack had at the time, so this is the column under trial, not
    # an exact replay of what was on screen.  狙い = P × odds ≥ 1 under
    # AIM_MAX_ODDS.  Skipped when any runner lacks odds or a probability.
    probs = {int(h["horseNumber"]): float(h.get("probability") or 0)
             for h in horses if h.get("horseNumber")}
    if odds and set(odds) <= set(probs) and all(probs[n] > 0 for n in odds) \
            and all(o > 1 for o in odds.values()):
        sc = {n: (probs[n] / odds[n]) ** 0.5 for n in odds}
        z = sum(sc.values())
        blend = {n: v / z for n, v in sc.items()}
        top = max(blend, key=blend.get)
        aims = sorted(n for n, b in blend.items()
                      if b * odds[n] >= 1 and odds[n] < AIM_MAX_ODDS)
        row["blend"] = {
            "top": top, "topProb": round(blend[top], 4),
            "topOdds": odds[top], "topFinish": fin.get(top),
            "topWinPay": win_pay(top),
            "topPlacePay": pay.get(("複勝", str(top)), 0),
            "aims": [{"n": n, "prob": round(blend[n], 4), "odds": odds[n],
                      "finish": fin.get(n), "winPay": win_pay(n),
                      "placePay": pay.get(("複勝", str(n)), 0)} for n in aims],
        }
    steam = _steam_for(rid, rid[4:14])
    if steam is not None:
        row["steam"] = [{"n": n, "from": was, "to": o, "finish": fin.get(n),
                         "winPay": win_pay(n), "placePay": pay.get(("複勝", str(n)), 0)}
                        for n, was, o in steam]
    tp = block.get("ticketPlan") or {}
    t = str(tp.get("type") or "")
    kind = ("3連複" if "3連複" in t else "馬連" if t.startswith("馬連") else
            t if t in ("ワイド", "複勝", "単勝") else None)
    if tp.get("legs"):
        st, bk = _plan_return(tp["legs"], pay)
        row["plan"] = {"type": t, "stake": st, "back": bk}
        # Per leg (2026-12-09, 本線 / 穴 複勝 / 穴 3連複 / 穴押さえ),
        # so each bet's return is followed on its own.
        row["legs"] = {}
        for leg in tp["legs"]:
            key = f"{leg.get('label') or ''} {leg.get('kind') or ''}".strip()
            lst, lbk = _plan_return([leg], pay)
            row["legs"][key] = {"stake": lst, "back": lbk}
    elif kind and tp.get("combos"):
        st, bk = _plan_return([{"kind": kind, "combos": tp["combos"]}], pay)
        row["plan"] = {"type": t, "stake": st, "back": bk}
    if seisen:
        st, bk = _plan_return(seisen.get("plan"), pay)
        row["seisen"] = {"category": seisen.get("category"), "stake": st, "back": bk}
    return row


def rows_for_date(date: str, backfill: bool) -> list[dict]:
    body = _load(DATA / "original_researched" / f"{date}.json")
    source = "published"
    races = body.get("races") if isinstance(body, dict) else None
    if not isinstance(races, dict) or not races:
        if not backfill:
            return []
        import arvexq_netkeiba_original as nk
        try:
            races = nk.build_day(date)["races"]
        except SystemExit as exc:
            print("SCORECARD_SKIP", date, exc)
            return []
        source = "walk-forward"
    scope = _load(DATA / "original_scope" / f"{date}.json") or {}
    srs = scope.get("races") if isinstance(scope, dict) else {}
    out = []
    for rid, block in races.items():
        det = _detail(rid)
        if not isinstance(det, dict) or not isinstance(block, dict):
            continue
        seisen = ((srs or {}).get(rid) or {}).get("seisen") if source == "published" else None
        row = score_race(rid, block, det, seisen, source)
        if row:
            out.append(row)
    return out


def _agg(rows: list[dict]) -> dict:
    n = len(rows)
    if not n:
        return {"races": 0}
    ev = [r for r in rows if r.get("honmeiEV") is not None and r["honmeiEV"] >= 1.0]
    fav = [r for r in rows if r.get("favourite")]
    mk = [r for r in rows if r.get("marketHonmei")]
    se = [r["seisen"] for r in rows if r.get("seisen")]
    pl = [r["plan"] for r in rows if r.get("plan")]
    rnd = lambda x: round(x, 3)
    return {
        "races": n,
        "honmeiWinRate": rnd(sum(r["honmeiFinish"] == 1 for r in rows) / n),
        "honmeiTop3Rate": rnd(sum((r["honmeiFinish"] or 99) <= 3 for r in rows) / n),
        "honmeiWinROI": rnd(sum(r["honmeiWinPay"] for r in rows) / n / 100),
        "honmeiPlaceROI": rnd(sum(r["honmeiPlacePay"] for r in rows) / n / 100),
        "evBets": len(ev),
        "evWinRate": rnd(sum(r["honmeiFinish"] == 1 for r in ev) / len(ev)) if ev else None,
        "evWinROI": rnd(sum(r["honmeiWinPay"] for r in ev) / len(ev) / 100) if ev else None,
        "favouriteWinRate": rnd(sum(bool(r["favouriteWin"]) for r in fav) / len(fav)) if fav else None,
        "favouriteWinROI": rnd(sum(r["favouriteWinPay"] for r in fav) / len(fav) / 100) if fav else None,
        "marketHonmeiWinRate": rnd(sum(bool(r["marketHonmeiWin"]) for r in mk) / len(mk)) if mk else None,
        "marketHonmeiWinROI": rnd(sum(r["marketHonmeiWinPay"] for r in mk) / len(mk) / 100) if mk else None,
        "planBets": len(pl),
        "planROI": rnd(sum(x["back"] for x in pl) / max(sum(x["stake"] for x in pl), 1)) if pl else None,
        "legs": {k: {"bets": len(v), "hitRate": rnd(sum(x["back"] > 0 for x in v) / len(v)),
                     "roi": rnd(sum(x["back"] for x in v) / max(sum(x["stake"] for x in v), 1))}
                 for k, v in _by_leg(rows).items()},
        **_blend_agg(rows),
        "seisenBets": len(se),
        "seisenROI": rnd(sum(s["back"] for s in se) / max(sum(s["stake"] for s in se), 1)) if se else None,
    }


def _blend_agg(rows: list[dict]) -> dict:
    """Half-and-half 勝率 columns: the top horse and the 狙い horses."""
    st = [a for r in rows for a in (r.get("steam") or [])]
    stRaces = sum(1 for r in rows if "steam" in r)
    bl = [r["blend"] for r in rows if r.get("blend")]
    aims = [a for b in bl for a in b.get("aims") or []]
    rnd = lambda x: round(x, 3)
    return {
        "blendRaces": len(bl),
        "blendTopWinRate": rnd(sum(b["topFinish"] == 1 for b in bl) / len(bl)) if bl else None,
        "blendTopWinROI": rnd(sum(b["topWinPay"] for b in bl) / len(bl) / 100) if bl else None,
        "blendTopPlaceROI": rnd(sum(b["topPlacePay"] for b in bl) / len(bl) / 100) if bl else None,
        "aimBets": len(aims),
        "aimHitRate": rnd(sum(a["finish"] == 1 for a in aims) / len(aims)) if aims else None,
        "aimWinROI": rnd(sum(a["winPay"] for a in aims) / len(aims) / 100) if aims else None,
        "aimPlaceROI": rnd(sum(a["placePay"] for a in aims) / len(aims) / 100) if aims else None,
        "steamRaces": stRaces,
        "steamBets": len(st),
        "steamHitRate": rnd(sum(a["finish"] == 1 for a in st) / len(st)) if st else None,
        "steamWinROI": rnd(sum(a["winPay"] for a in st) / len(st) / 100) if st else None,
        "steamPlaceROI": rnd(sum(a["placePay"] for a in st) / len(st) / 100) if st else None,
    }


LEG_ORDER = ("本線 複勝", "穴 複勝", "穴 3連複", "穴押さえ 3連複")


def _by_leg(rows: list[dict]) -> dict:
    out: dict = {}
    for r in rows:
        for k, v in (r.get("legs") or {}).items():
            out.setdefault(k, []).append(v)
    return out


def summarize(rows: list[dict]) -> dict:
    today = datetime.now(JST).date()
    def window(days):
        lo = (today - timedelta(days=days)).isoformat()
        return [r for r in rows if r["date"] > lo]
    out = {"generatedAt": datetime.now(JST).isoformat(timespec="seconds"),
           "dates": sorted({r["date"] for r in rows})}
    for name, rs in (("all", rows), ("last7", window(7)), ("last30", window(30))):
        out[name] = {"total": _agg(rs),
                     "nar": _agg([r for r in rs if r["circuit"] == "nar"]),
                     "jra": _agg([r for r in rs if r["circuit"] == "jra"]),
                     "published": _agg([r for r in rs if r["source"] == "published"])}
    return out


def _pct(x):
    return "-" if x is None else f"{x * 100:.1f}%"


def marks_by_track(rows: list[dict]) -> list[str]:
    """印の成績, per track: ◎ vs the final favourite, ◎○▲ vs the top-3 in odds."""
    by: dict[str, list[dict]] = {}
    for r in rows:
        parts = r["raceId"].split("-")
        by.setdefault(f"{'中央' if r['circuit'] == 'jra' else '地方'} {parts[4]}", []).append(r)
    out = ["| | レース | ◎勝率 | 1番人気 勝率 | ◎3着内 | 1番人気 3着内 | ◎○▲が押さえた3着内（平均頭数） | 人気1-3位が押さえた3着内 | ◎が1番人気と同じ |",
           "|---|---|---|---|---|---|---|---|---|"]
    for key in sorted(by, key=lambda k: (-len(by[k]), k)):
        rs = by[key]
        n = len(rs)
        fv = [r for r in rs if r.get("favouriteFinish") is not None]
        p3 = [r for r in rs if r.get("pop3Top3") is not None]
        mt = [r for r in rs if r.get("marksTop3") is not None]
        rate = lambda xs, f: (sum(1 for r in xs if f(r)) / len(xs)) if xs else None
        avg = lambda xs, k: f"{sum(r[k] for r in xs) / len(xs):.2f}" if xs else "-"
        out.append(
            f"| {key} | {n} | {_pct(rate(rs, lambda r: r['honmeiFinish'] == 1))} | "
            f"{_pct(rate(fv, lambda r: r['favouriteFinish'] == 1))} | "
            f"{_pct(rate(rs, lambda r: (r['honmeiFinish'] or 99) <= 3))} | "
            f"{_pct(rate(fv, lambda r: r['favouriteFinish'] <= 3))} | "
            f"{avg(mt, 'marksTop3')} | {avg(p3, 'pop3Top3')} | "
            f"{_pct(rate(fv, lambda r: r['honmei'] == r['favourite']))} |")
    return out


def to_markdown(s: dict) -> str:
    lines = ["# オリジナル成績表", "",
             f"更新: {s['generatedAt']}　対象日: {s['dates'][0] if s['dates'] else '-'}〜{s['dates'][-1] if s['dates'] else '-'}",
             "", "単勝・複勝は100円ずつ買った場合の回収率（払戻金で計算）。期待値＝オリジナルの勝率×確定オッズ。",
             ""]
    for name, title in (("last7", "直近7日"), ("last30", "直近30日"), ("all", "全期間")):
        lines += [f"## {title}", "",
                  "| | レース | ◎勝率 | ◎単勝回収 | ◎複勝回収 | 期待値1超の◎（件数・回収） | 1番人気 勝率・回収 | 市場側◎ 勝率・回収 | オリジナル買い目（件数・回収） | 厳選（件数・回収） |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for key, label in (("nar", "地方"), ("jra", "中央"), ("total", "合計")):
            a = s[name][key]
            if not a.get("races"):
                lines.append(f"| {label} | 0 | | | | | | | | |")
                continue
            lines.append(
                f"| {label} | {a['races']} | {_pct(a['honmeiWinRate'])} | {_pct(a['honmeiWinROI'])} | "
                f"{_pct(a['honmeiPlaceROI'])} | {a['evBets']}件・{_pct(a['evWinROI'])} | "
                f"{_pct(a['favouriteWinRate'])}・{_pct(a['favouriteWinROI'])} | "
                f"{_pct(a['marketHonmeiWinRate'])}・{_pct(a['marketHonmeiWinROI'])} | "
                f"{a.get('planBets', 0)}件・{_pct(a.get('planROI'))} | "
                f"{a['seisenBets']}件・{_pct(a['seisenROI'])} |")
        lines.append("")
        if any(s[name][k].get("blendRaces") for k in ("nar", "jra")):
            lines += ["半々の勝率（オリジナル×オッズ、アプリの勝率と狙い）", "",
                      "| | レース | 一番の馬 勝率 | 一番の馬 単勝回収 | 一番の馬 複勝回収 | 狙い 点数 | 狙い 的中率 | 狙い 単勝回収 | 狙い 複勝回収 |",
                      "|---|---|---|---|---|---|---|---|---|"]
            for key, label in (("nar", "地方"), ("jra", "中央"), ("total", "合計")):
                a = s[name][key]
                if not a.get("blendRaces"):
                    continue
                lines.append(
                    f"| {label} | {a['blendRaces']} | {_pct(a['blendTopWinRate'])} | "
                    f"{_pct(a['blendTopWinROI'])} | {_pct(a['blendTopPlaceROI'])} | "
                    f"{a['aimBets']} | {_pct(a['aimHitRate'])} | {_pct(a['aimWinROI'])} | "
                    f"{_pct(a['aimPlaceROI'])} |")
            lines.append("")
        if any(s[name][k].get("steamBets") for k in ("nar", "jra")):
            lines += ["直前に売れている馬（10倍未満、15分前よりオッズ18%以上下落、2〜5分前時点）", "",
                      "| | オッズ記録のあるレース | 点数 | 的中率 | 単勝回収 | 複勝回収 |",
                      "|---|---|---|---|---|---|"]
            for key, label in (("nar", "地方"), ("jra", "中央"), ("total", "合計")):
                a = s[name][key]
                if not a.get("steamBets"):
                    continue
                lines.append(f"| {label} | {a['steamRaces']} | {a['steamBets']} | {_pct(a['steamHitRate'])} | "
                             f"{_pct(a['steamWinROI'])} | {_pct(a['steamPlaceROI'])} |")
            lines.append("")
        legs = {k: s[name][k].get("legs") or {} for k in ("nar", "jra")}
        keys = [k for k in LEG_ORDER if any(k in legs[c] for c in legs)] + sorted(
            {k for c in legs for k in legs[c]} - set(LEG_ORDER))
        if keys:
            lines += ["買い目別（件数・的中率・回収率）", "", "| | " + " | ".join(keys) + " |",
                      "|---|" + "---|" * len(keys)]
            for c, label in (("nar", "地方"), ("jra", "中央")):
                cells = []
                for k in keys:
                    v = legs[c].get(k)
                    cells.append(f"{v['bets']}件・{_pct(v['hitRate'])}・{_pct(v['roi'])}" if v else "")
                lines.append(f"| {label} | " + " | ".join(cells) + " |")
            lines.append("")
    lines.append("※ walk-forward の行は、公開前の日付を後から「その日より前のデータだけ」で計算したもの。")
    lines.append("※ 半々の勝率は確定オッズで計算（アプリはその時点のオッズで表示）。狙い＝半々の勝率×オッズが1以上かつ10倍未満。")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", nargs="*", default=[])
    ap.add_argument("--backfill", type=int, default=0,
                    help="also score the last N days (walk-forward where unpublished)")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rows_path = OUT / "rows.jsonl"
    rows = []
    if rows_path.exists():
        rows = [json.loads(l) for l in rows_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    dates = list(args.dates)
    today = datetime.now(JST).date()
    if args.backfill:
        dates += [(today - timedelta(days=i)).isoformat() for i in range(args.backfill, -1, -1)]
    if not dates:
        dates = [(today - timedelta(days=1)).isoformat(), today.isoformat()]
    for d in sorted(set(dates)):
        new = rows_for_date(d, bool(args.backfill))
        if new:
            rows = [r for r in rows if r["date"] != d] + new
        print("SCORECARD", d, "rows", len(new))
    rows.sort(key=lambda r: (r["date"], r["raceId"]))
    rows_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                         encoding="utf-8")
    s = summarize(rows)
    (OUT / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    lo = (today - timedelta(days=30)).isoformat()
    md = to_markdown(s).replace(
        "## 直近7日",
        "## 印の成績（直近30日・競馬場別）\n\n◎は確定オッズの1番人気と、◎○▲は人気1〜3位と比べる。印が人気を超えていなければ、買い方以前の問題。\n\n"
        + "\n".join(marks_by_track([r for r in rows if r["date"] > lo])) + "\n\n## 直近7日", 1)
    (OUT / "summary.md").write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
