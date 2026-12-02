"""展開予想の材料集計 (2026-12-02, user order "ネット競馬のデータで展開予想を
しっかりしよ。当日のバイアス、天候、枠順、騎手のくせをみよう").

From the research results archive (rewrite/data/research/results/*.json:
finishers with corner positions, frames, jockeys, odds; race distance,
surface, going) this builds rewrite/data/research/tenkai_stats.json:

  jockeyForward  {jockey: shift}      how much further forward (negative)
                                       or back the jockey puts a horse than
                                       the horse's own recent average
  frameShift     {venue: {frame: s}}  same, by draw
  placeLift      {key: {group: x}}    actual 3着内 ÷ odds-implied 3着内 for
                                       horses expected 先頭/好位/中団/後方,
                                       by venue / going / front-runner count
                                       (shrunk to 1 by sample size)

"Expected position" is the horse's mean first-corner position (0 = front,
1 = last) over its previous (up to) five rides in the archive.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "rewrite", "data", "research", "results")
OUT = os.path.join(ROOT, "rewrite", "data", "research", "tenkai_stats.json")
GROUPS = ((0.2, "先頭"), (0.45, "好位"), (0.7, "中団"), (1.01, "後方"))
SHRINK = 150  # pseudo-observations pulling a lift toward 1


def group_of(pct: float) -> str:
    for hi, name in GROUPS:
        if pct < hi:
            return name
    return "後方"


def going_band(cond: str | None) -> str:
    return "重・不良" if cond in ("重", "不良") else "良・稍重" if cond else "不明"


def harville_top3(m: list[float]) -> list[float]:
    """P(finish in top 3) per runner from win probabilities (Harville)."""
    n = len(m)
    out = [0.0] * n
    for i in range(n):
        p = m[i]
        for j in range(n):
            if j == i:
                continue
            pj = m[j] / (1 - m[i]) if m[i] < 1 else 0
            p += m[j] * (m[i] / (1 - m[j]))  # i second
            for k in range(n):
                if k in (i, j):
                    continue
                den = (1 - m[j] - m[k])
                if den > 0 and (1 - m[j]) > 0:
                    p += m[j] * (m[k] / (1 - m[j])) * (m[i] / den)  # i third
            _ = pj
        out[i] = min(p, 1.0)
    return out


def main() -> int:
    races = []
    for path in sorted(glob.glob(os.path.join(SRC, "*.json"))):
        try:
            d = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for rid, r in (d.get("races") or {}).items():
            if not rid.startswith("nar-"):
                continue
            fins = [x for x in r.get("finishers") or [] if x.get("winOdds") and x.get("finish") and x.get("cornerPositions")]
            if len(fins) < 6:
                continue
            races.append((d["date"], int(r.get("raceNumber") or rid.split("-")[-1]), rid, rid.split("-")[4], r, fins))
    races.sort()
    hist = collections.defaultdict(list)
    jshift = collections.defaultdict(list)
    fshift = collections.defaultdict(lambda: collections.defaultdict(list))
    lift = collections.defaultdict(lambda: [0.0, 0.0])  # key -> [actual, implied]
    for date, _, rid, venue, r, fins in races:
        n = len(fins)
        inv = [1 / x["winOdds"] for x in fins]
        s = sum(inv)
        m = [v / s for v in inv]
        top3p = harville_top3(m) if n <= 18 else m
        exp = {}
        for x in fins:
            prior = hist[x["name"]]
            if len(prior) >= 2:
                exp[x["horseNumber"]] = sum(prior[-5:]) / len(prior[-5:])
        n_front = sum(1 for v in exp.values() if v < 0.2)
        nf = "逃げ候補0-1頭" if n_front <= 1 else "逃げ候補2頭" if n_front == 2 else "逃げ候補3頭以上"
        cond = going_band(r.get("condition"))
        for x, p3 in zip(fins, top3p):
            pct = (x["cornerPositions"][0] - 1) / max(n - 1, 1)
            e = exp.get(x["horseNumber"])
            if e is not None:
                if x.get("jockey"):
                    jshift[x["jockey"]].append(pct - e)
                if x.get("frameNumber"):
                    fshift[venue][str(x["frameNumber"])].append(pct - e)
                g = group_of(e)
                hit = 1.0 if x["finish"] <= 3 else 0.0
                for key in ("全体", f"会場:{venue}", f"馬場:{cond}", nf, f"会場馬場:{venue}|{cond}"):
                    a = lift[(key, g)]
                    a[0] += hit
                    a[1] += p3
            hist[x["name"]].append(pct)
    out = {
        "version": "tenkai-stats-v1",
        "races": len(races),
        "dates": [races[0][0], races[-1][0]] if races else [],
        "jockeyForward": {j: round(sum(v) / len(v) * len(v) / (len(v) + 30), 4) for j, v in jshift.items() if len(v) >= 20},
        "frameShift": {ven: {f: round(sum(v) / len(v) * len(v) / (len(v) + 50), 4) for f, v in fr.items() if len(v) >= 30}
                       for ven, fr in fshift.items()},
        "placeLift": collections.defaultdict(dict),
    }
    for (key, g), (act, imp) in lift.items():
        if imp < 5:
            continue
        ratio = (act + SHRINK * 0.0) / imp
        k = imp / (imp + SHRINK)  # shrink toward 1
        out["placeLift"][key][g] = {"lift": round(1 + (ratio - 1) * k, 3), "implied": round(imp, 1), "actual": int(act)}
    out["placeLift"] = dict(out["placeLift"])
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"races": out["races"], "dates": out["dates"], "jockeys": len(out["jockeyForward"]),
                      "全体": out["placeLift"].get("全体")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
