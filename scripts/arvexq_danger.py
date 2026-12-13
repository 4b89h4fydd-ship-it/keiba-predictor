#!/usr/bin/env python3
"""危ない人気馬（2026-12-12, owner: 「それにしよか」「抜けがないようにしてからやれ」）.

Morning list of popular horses (1st/2nd favourite by the MORNING odds)
that the facts-only model (scripts/arvexq_facts.py, results archive
only, no third-party opinions, no odds, no body weight) ranks 5th or
lower in the field.

Validation before launch (walk-forward, see AI_HANDOFF 0c):
  final-odds favourites, 2025-07..2026-12: 地方 1番人気 3着内 61% vs 76-77%
  all, 中央 58% vs 65-67%, stable in all three periods; win rate equal
  to the odds' estimate (no betting edge - this is a "外れやすい" list).
  morning-odds favourites, Nov-Dec (small n): 地方 46% vs 72%, 中央 28%
  vs 49%.

  python3 scripts/arvexq_danger.py --date 2026-12-13 [--out path]

Checks that stop a circuit's list (printed as ::error::):
  - the results archive does not reach the last 4 days (stale history)
  - fewer than 90% of runners' jockeys or trainers could be mapped to
    the archive's spelling
  - no morning odds for a race (that race is skipped with a reason)
A race is skipped (with a reason) when it is 新馬 / most runners have
no past run, or the favourite itself has no past run.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import date as _date, timedelta

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import arvexq_facts as AF  # noqa: E402

ROOT = AF.ROOT
DATA = os.path.join(ROOT, "rewrite", "data")
OUT_DIR = os.path.join(DATA, "danger")
PACKS = os.path.join(ROOT, "arvexq", "ui", "static", "api-static")
NAMEMAP = os.path.join(OUT_DIR, "namemap.json")
MIN_RANK = 5          # own rank at or below this = 危ない
MIN_MAPPED = 0.9
MORNING = AF.FEATS_MORNING
COLS = [AF.FEATS.index(f) for f in MORNING]
CIRC_NAME = {"jra": "中央", "nar": "地方"}

REASON_TEXT = {
    "same_fin": ("同じ馬場・距離帯での着順", "low"),
    "fig_avg3": ("近3走の自前タイム指数", "high"),
    "behind_avg3": ("近3走の勝ち馬との差", "low"),
    "fin_avg3": ("近3走の着順", "low"),
    "track_fig": ("このコースでの自前タイム指数", "high"),
    "fig_vs_field": ("メンバー内での指数の位置", "high"),
    "jock_trk_wr": ("騎手のこのコースの勝率", "high"),
    "resid_avg3": ("位置取り・展開を差し引いた近走の内容", "high"),
    "h2h": ("今回の相手との対戦成績", "high"),
}


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------ name map

NK_FORWARD = os.path.join(DATA, "nk_forward")


def _strip_mark(name):
    """「☆長浜」「▲河原田」 -> 「長浜」「河原田」 (apprentice allowance marks)."""
    import re as _re
    return _re.sub(r"^[▲△☆◇★]+\s*", "", str(name)).strip() if name else name


def race_entries(date: str) -> dict:
    """arvexq rid -> {horse number: {"jockey", "trainer"}} from netkeiba's
    entry table (nk_forward/<date>/<circ>/race-entries.json), joined to
    the app's race ids through the materials' netkeibaRaceId.

    2026-12-12: the app's own race cards carry wrong trainers for many
    中央 horses (12/12: only 117 of 481 agree with netkeiba and the
    results), so jockeys and trainers are taken from here."""
    nk2rid = {}
    for name in (f"{date}.json", f"{date}-nar.json", f"{date}-jra.json"):
        d = _load(os.path.join(DATA, "nk_materials", name)) or {}
        for rid, x in (d.get("races") or {}).items():
            if x.get("netkeibaRaceId"):
                nk2rid[str(x["netkeibaRaceId"])] = rid
    out = {}
    # 1) netkeiba race details (the 出馬表 itself: every runner, jockey and trainer)
    for f in glob.glob(os.path.join(NK_FORWARD, date, "race-details", "*.json")):
        d = _load(f) or {}
        d = d.get("detail", d)
        rid = os.path.basename(f)[:-5]
        by = {}
        for h in d.get("horses") or []:
            if isinstance(h, dict) and h.get("horseNumber"):
                jk = h.get("jockey")
                jk = jk.get("name") if isinstance(jk, dict) else jk
                tr = h.get("trainer")
                tr = tr.get("name") if isinstance(tr, dict) else tr
                by[int(h["horseNumber"])] = {"jockey": _strip_mark(jk), "trainer": tr, "name": h.get("name")}
        if by:
            out[rid] = by
    # 2) the entry table fills what the details lack
    for circ in ("jra", "nar"):
        e = _load(os.path.join(NK_FORWARD, date, circ, "race-entries.json")) or {}
        for nk, x in (e.get("races") or {}).items():
            rid = nk2rid.get(str(nk))
            hs = (x or {}).get("horses") if isinstance(x, dict) else None
            if not rid or not isinstance(hs, dict):
                continue
            cur = out.setdefault(rid, {})
            for n, h in hs.items():
                if not str(n).isdigit():
                    continue
                c = cur.setdefault(int(n), {"name": (h or {}).get("name")})
                for k in ("jockey", "trainer"):
                    if not c.get(k) and (h or {}).get(k):
                        c[k] = _strip_mark((h or {}).get(k)) if k == "jockey" else (h or {}).get(k)
    return out


def build_namemap(state_days: list[str]) -> AF.NameMap:
    """netkeiba entry spelling -> archive spelling, learned from every
    past day that has both the entry table and the archived result."""
    nm = AF.NameMap()
    saved = _load(NAMEMAP) or {}
    for role in ("jockey", "trainer"):
        for key, arch in (saved.get(role) or {}).items():
            circ, card = key.split("|", 1)
            for a, c in arch.items():
                nm.learned[role][(circ, card)][a] = max(nm.learned[role][(circ, card)][a], int(c))
    have = set(os.listdir(NK_FORWARD)) if os.path.isdir(NK_FORWARD) else set()
    for day in state_days:
        if day not in have:
            continue
        ent = race_entries(day)
        if not ent:
            continue
        arch = AF.load_day(day)
        for rid, by_no in ent.items():
            r = arch.get(rid)
            if not r:
                continue
            for x in r.get("finishers") or []:
                h = by_no.get(x.get("horseNumber"))
                if h and h.get("name") == x.get("name"):
                    for role in ("jockey", "trainer"):
                        nm.observe(rid[:3], role, h.get(role), x.get(role))
    return nm


def save_namemap(nm: AF.NameMap):
    os.makedirs(OUT_DIR, exist_ok=True)
    body = {}
    for role in ("jockey", "trainer"):
        body[role] = {f"{c}|{card}": dict(v) for (c, card), v in sorted(nm.learned[role].items())}
    with open(NAMEMAP, "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=0, sort_keys=True)


# --------------------------------------------------------------- odds

def morning_odds(date: str) -> dict:
    """rid -> {horse number: odds} from the morning materials (publishWin,
    else netkeiba's forecast) - the source the validation used."""
    out = {}
    for name in (f"{date}.json", f"{date}-nar.json", f"{date}-jra.json"):
        d = _load(os.path.join(DATA, "nk_materials", name)) or {}
        for rid, x in (d.get("races") or {}).items():
            od = {}
            for n, h in (x.get("horses") or {}).items():
                o = (h or {}).get("odds") or {}
                v = o.get("publishWin") or o.get("forecastWin")
                if isinstance(v, (int, float)) and v > 1 and not (h or {}).get("scratched"):
                    od[int(n)] = float(v)
            if len(od) >= 5:
                out.setdefault(rid, od)
    return out


# --------------------------------------------------------------- main

def train(races, circ):
    import lightgbm as lgb
    from scipy.stats import rankdata
    rs = [r for r in races if r["circ"] == circ]
    X = np.vstack([features(r["X"]) for r in rs])
    y = np.concatenate([r["win"] for r in rs])
    P = dict(objective="binary", learning_rate=0.03, num_leaves=31, min_data_in_leaf=100,
             feature_fraction=0.7, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10,
             verbose=-1, seed=0, deterministic=True, num_threads=2)
    return lgb.train(P, lgb.Dataset(X, y), num_boost_round=300), len(rs)


def features(Xfull):
    from scipy.stats import rankdata
    X = Xfull[:, COLS]
    R = np.full_like(X, np.nan)
    for j in range(X.shape[1]):
        c = X[:, j]
        ok = ~np.isnan(c)
        if ok.sum() > 1:
            R[ok, j] = (rankdata(c[ok]) - 1) / (ok.sum() - 1)
    return np.hstack([X, R])


def reasons_for(Xfull, i):
    out = []
    n = len(Xfull)
    for f, (label, good) in REASON_TEXT.items():
        j = AF.FEATS.index(f)
        col = Xfull[:, j]
        if np.isnan(col[i]) or np.sum(~np.isnan(col)) < max(4, n // 2):
            continue
        vals = col[~np.isnan(col)]
        # rank 1 = best in the field
        better = np.sum(vals > col[i]) if good == "high" else np.sum(vals < col[i])
        rank = int(better) + 1
        if rank > max(3, len(vals) // 2):
            out.append({"key": f, "text": f"{label}がメンバー{len(vals)}頭中{rank}番目", "rank": rank, "of": int(len(vals))})
    out.sort(key=lambda r: -r["rank"] / r["of"])
    return out[:3]


def run(date: str) -> dict:
    races, st = AF.build_dataset(before=date, keep_odds=False)
    days = AF.archive_days(date)
    checks = {"archiveThrough": st.through, "errors": [], "warnings": []}
    if not st.through or _date.fromisoformat(st.through) < _date.fromisoformat(date) - timedelta(days=4):
        checks["errors"].append(f"成績の記録が古い（最終 {st.through}）")
    nm = build_namemap(days)
    for r_day in days:
        for rid, r in AF.load_day(r_day).items():
            for x in r.get("finishers") or []:
                nm.know(rid[:3], "jockey", x.get("jockey"))
                nm.know(rid[:3], "trainer", x.get("trainer"))
    day = _load(os.path.join(PACKS, "day", f"{date}.json")) or {}
    if not day.get("races"):
        checks["errors"].append("その日の出馬表（day pack）が無い")
    else:
        # the day pack's own "complete" flag said True with 5 of 36 races
        # (2026-12-12 evening), so count against the morning materials'
        # race list (built from netkeiba's day lists)
        mats_rids = set(morning_odds(date)) | set(race_entries(date))
        pack_rids = {str(r.get("id")) for r in day["races"] if "帯広" not in str(r.get("id"))}
        lacking = sorted(r for r in mats_rids - pack_rids if "帯広" not in r)
        if mats_rids and len(lacking) > 0.1 * len(mats_rids):
            checks["errors"].append(f"出馬表が未完成（ネット競馬の一覧{len(mats_rids)}レースのうち{len(lacking)}レースが出馬表に無い）。抜けたまま出さない")
        elif lacking:
            checks["warnings"].append(f"出馬表に無いレース: {', '.join(lacking[:5])}")
    mo = morning_odds(date)
    models = {}
    out_races = {}
    mapped = {c: [0, 0] for c in ("jra", "nar")}
    entry_missing = {"jra": 0, "nar": 0}
    entries = race_entries(date)
    no_morning = {"jra": 0, "nar": 0}
    pending = []
    for row in day.get("races") or []:
        rid = str(row.get("id") or "")
        if not rid or "帯広" in rid:
            continue
        circ = rid[:3]
        det = _load(os.path.join(PACKS, "race", f"{rid}.json")) or {}
        det = det.get("detail", det)
        if det.get("surface") in (None, "障害") or not det.get("distance"):
            continue
        runners = []
        ent = entries.get(rid) or {}
        if not ent:
            entry_missing[circ] += 1
        # 2026-12-13: the app card can carry pre-draw numbers (JRA
        # 12/13: card #8 カウンターセブン, real #8 ノクナレア) while the
        # morning odds are keyed by the real numbers - the favourite was
        # judged on the wrong horse.  netkeiba's race-details carry the
        # drawn numbers, so a card name found there takes that number; a
        # race whose names cannot all be placed is not judged.
        ent_no = {AF._squeeze(e["name"]): n for n, e in ent.items() if e.get("name")}
        renumbered, unplaced = 0, 0
        for h in det.get("horses") or []:
            if not isinstance(h, dict) or h.get("scratched") or not h.get("name") or not h.get("horseNumber"):
                continue
            h = dict(h)
            e = ent.get(int(h["horseNumber"])) or {}
            if e.get("name") and AF._squeeze(e["name"]) != AF._squeeze(h["name"]):
                real = ent_no.get(AF._squeeze(h["name"]))
                if real is None:
                    unplaced += 1
                    continue
                h["horseNumber"], h["frameNumber"] = real, None
                e = ent.get(real) or {}
                renumbered += 1
            jname = e.get("jockey") or _strip_mark(h.get("jockey"))  # app card: jockeys 98% right, trainers not
            j = nm.map(circ, "jockey", jname) if jname else None
            t = nm.map(circ, "trainer", e.get("trainer")) if e and e.get("trainer") else None
            j_known = j is not None
            if j is None and jname:
                # a jockey the archive has never seen (e.g. a short-term
                # licence): a new name, exactly as the research data
                # treats an unseen rider - never the "no jockey" bucket
                j = "新:" + AF._squeeze(jname)
            if t is None:
                # no trainer in netkeiba's tables (新馬, or the analysis API
                # failed): the horse's trainer at its last archived run
                prev = st.hist.get(h["name"]) or []
                t = prev[-1].get("trainer") if prev else None
            if st.hist.get(h["name"]):
                # coverage is measured on horses that have run before (a
                # debutant's people are not needed for any judgement)
                mapped[circ][0] += 2
                mapped[circ][1] += j_known + (t is not None)
            runners.append({"name": h["name"], "horseNumber": int(h["horseNumber"]),
                            "frameNumber": h.get("frameNumber"), "carriedWeight": h.get("carriedWeight"),
                            "jockey": j, "trainer": t, "_card_jockey": e.get("jockey") or h.get("jockey")})
        if unplaced:
            checks["warnings"].append(f"{rid} 出走表の{unplaced}頭がnetkeibaの出馬表に無いので判定しない")
            continue
        if renumbered:
            checks["warnings"].append(f"{rid} 出走表の馬番が抽選前のもの（{renumbered}頭）: netkeibaの馬番に直した")
        meta = {"track": det.get("track"), "surface": det.get("surface"),
                "distance": det.get("distance"), "condition": det.get("condition")}
        pending.append((rid, circ, det, meta, runners))
    blocked = set(("jra", "nar")) if checks["errors"] else set()
    for c, k in entry_missing.items():
        if k:
            checks["warnings"].append(f"{CIRC_NAME[c]}の{k}レースでネット競馬の出走表が無い（騎手・調教師を不明として扱う）")
    for c, (n, ok) in mapped.items():
        if n and ok / n < MIN_MAPPED:
            checks["errors"].append(f"{CIRC_NAME[c]}の騎手・調教師の名前を{ok}/{n}しか成績の記録と結び付けられない")
            blocked.add(c)
    for rid, circ, det, meta, runners in pending:
        entry = {"track": det.get("track"), "raceNumber": det.get("raceNumber"),
                 "postTime": det.get("startTime") or det.get("scheduledStartTime"),
                 "title": det.get("title"), "field": len(runners)}
        if circ in blocked:
            entry["skipped"] = "チェックで停止（材料不足）"
            out_races[rid] = entry
            continue
        if len(runners) < 5:
            entry["skipped"] = "5頭未満"
            out_races[rid] = entry
            continue
        X = st.race_features(rid, meta, runners, date)
        debut = X[:, AF.FEATS.index("debut")]
        if debut.mean() >= 0.5 or "新馬" in str(det.get("title") or ""):
            entry["skipped"] = "新馬・未出走馬が多いレース"
            out_races[rid] = entry
            continue
        odds = mo.get(rid)
        entry["oddsSource"] = "morning-materials"
        if not odds:
            # the morning materials are missing (collection failed): the
            # app card's odds at this moment, marked so the ledger can
            # tell the two apart
            odds = {int(h["horseNumber"]): float(h["winOdds"]) for h in det.get("horses") or []
                    if isinstance(h, dict) and not h.get("scratched") and h.get("horseNumber")
                    and isinstance(h.get("winOdds"), (int, float)) and h["winOdds"] > 1}
            entry["oddsSource"] = "app-card"
            no_morning[circ] += 1
            if len(odds) < 5:
                entry["skipped"] = "朝のオッズなし"
                out_races[rid] = entry
                continue
        if circ not in models:
            models[circ] = train(races, circ)
        model, ntrain = models[circ]
        s = model.predict(features(X), raw_score=True)
        own_rank = (-s).argsort().argsort() + 1
        by_num = {r["horseNumber"]: i for i, r in enumerate(runners)}
        favs = sorted((n for n in odds if n in by_num), key=lambda n: odds[n])[:2]
        entry["favourites"] = []
        for k, n in enumerate(favs):
            i = by_num[n]
            f = {"horseNumber": n, "name": runners[i]["name"], "popularity": k + 1,
                 "morningOdds": odds[n], "ownRank": int(own_rank[i]), "jockey": runners[i]["_card_jockey"]}
            if debut[i] == 1:
                f["danger"] = False
                f["note"] = "未出走のため判定なし"
            else:
                f["danger"] = bool(own_rank[i] >= MIN_RANK)
                if f["danger"]:
                    f["reasons"] = reasons_for(X, i)
            entry["favourites"].append(f)
        out_races[rid] = entry
    for c, k in no_morning.items():
        tot = sum(1 for r in out_races if r.startswith(c) and "新馬" not in str(out_races[r].get("skipped", "")))
        if k:
            msg = f"{CIRC_NAME[c]}の{k}/{tot}レースで朝の材料のオッズが無く、アプリの出馬表のオッズを使用"
            (checks["errors"] if tot and k / tot >= 0.3 else checks["warnings"]).append(msg)
    for e in checks["errors"]:
        print(f"::error::危ない人気馬：{e}")
    n_d = sum(1 for e in out_races.values() for f in e.get("favourites") or [] if f.get("danger"))
    print("DANGER", date, "races", len(out_races), "listed", sum(1 for e in out_races.values() if e.get("favourites")),
          "danger", n_d, "mapped", {c: f"{ok}/{n}" for c, (n, ok) in mapped.items()})
    save_namemap(nm)
    return {"date": date, "version": "danger-v1",
            "method": "facts-only LightGBM (results archive only; no odds, marks or body weight); "
                      "1st/2nd favourite by morning odds with own rank >= 5",
            "model": {c: {"trainRaces": m[1]} for c, m in models.items()},
            "checks": checks, "races": out_races}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    body = run(a.date)
    out = a.out or os.path.join(OUT_DIR, f"{a.date}.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
