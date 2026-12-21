"""信号馬 (validated betting signals) for the day's NAR card.

Owner decision 2026-12-15: two signals that passed the full
split-half gate on 7,990 NAR races are shown in the app as one
unified 信号馬 frame (never in the note / X posts):

  - lone front-runner: the only horse in the race that led at the
    first corner last time out.  Win-bet value only (単勝 O/E about
    1.40 in the 10-20x band; place side priced fairly), so its
    role is "win".
  - same-day bias shift: on a day whose early races (1-3R) measure
    a front bias at least +0.20 stronger than the venue's trailing
    10-meeting average, front-running types are underpriced to win
    AND to place (2着内 O/E about 1.42), so their role is
    "winPlace".

Owner decision 2026-12-21: the signals are decided by the data
conditions alone — the win-odds band (10 <= odds < 20) that used
to gate publication is gone, so a signal never appears or
disappears because the market moved.  (The payout figures quoted
above were validated WITH the band; the band-free form has not
been re-validated.)  A horse matching both signals is published
once, with the wider role.  The card-based signal is available
from the morning; the bias-shift signal is added only once the
venue's early races are settled and the shift stands.  Once a
horse is published for the day it stays published for the day
(its role can only widen): every run merges the previously
published file for the date back in, so re-running this script
through the day only ever grows the file.  The winOdds written
per horse is the current price at build time, for display only;
it is not a condition.

Reads the day's packs from arvexq/ui/static/api-static (day / race
/ live-odds), plus a rolling result history kept in
rewrite/data/signals_history/<YYYY-MM>.json (the race packs are
pruned after about two weeks, so past corner positions cannot be
recovered from them; every run folds newly settled packs into the
store with --update-history).  Writes api-static/signals/<date>.json:
  {"date": ..., "updatedAt": ...,
   "races": {raceId: [{"number", "name", "winOdds", "role"}]}}
The app renders the role as a glanceable badge on the race list
(単 = win only, 単・紐 = win and place); no signal names or
explanations are published.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = os.path.join(ROOT, "arvexq", "ui", "static", "api-static")
OUT_DIR = os.path.join(PACKS, "signals")
JST = timezone(timedelta(hours=9))

BIAS_SHIFT = 0.20
HISTORY_DAYS = 120


# ---------- statistics (definitions identical to the validation) ----------
def _ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def spearman(pairs):
    if len(pairs) < 3:
        return None
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    rx, ry = _ranks(xs), _ranks(ys)
    n = len(pairs)
    mx = sum(rx) / n
    my = sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if vx == 0 or vy == 0:
        return None
    return cov / math.sqrt(vx * vy)


def pearson(xs, ys):
    n = len(xs)
    if n < 8:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def wider_role(a, b):
    """The wider of two signal roles (winPlace covers win)."""
    return "winPlace" if "winPlace" in (a, b) else "win"


# ---------- pack loading ----------
def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _race_pack_path(packs, race_id):
    for cand in (os.path.join(packs, "race", race_id + ".json"),
                 os.path.join(packs, "race", "race-" + race_id + ".json")):
        if os.path.isfile(cand):
            return cand
    return None


def _settled_runners(detail):
    """(name, finish, c1, field) rows from a settled race pack."""
    res = detail.get("result") or {}
    fins = res.get("finishers") or []
    out = []
    for f in fins:
        cp = f.get("cornerPositions") or []
        fin = f.get("finish")
        if not isinstance(fin, int):
            continue
        out.append({"name": f.get("name"), "finish": fin,
                    "c1": cp[0] if cp else None, "field": len(fins)})
    return out


HISTORY_DIR = os.path.join(ROOT, "rewrite", "data", "signals_history")


def _store_key(d, track, rn):
    return f"{d}|{track}|{rn}"


def load_store(history_dir, date):
    """The rolling history store: {key: runners} for races < date."""
    cutoff = (datetime.strptime(date, "%Y-%m-%d")
              - timedelta(days=HISTORY_DAYS)).strftime("%Y-%m-%d")
    races = {}
    for path in sorted(glob.glob(os.path.join(history_dir, "*.json"))):
        doc = _load(path) or {}
        for key, runners in (doc.get("races") or {}).items():
            d = key.split("|", 1)[0]
            if cutoff <= d < date:
                races[key] = runners
    return races


def fold_packs_into_store(packs, history_dir, date):
    """Add settled races from the packs (any date < `date`) that the
    store does not have yet, and write the touched month files back.
    Returns the number of races added."""
    have = set()
    for path in glob.glob(os.path.join(history_dir, "*.json")):
        doc = _load(path) or {}
        have.update((doc.get("races") or {}).keys())
    added = {}
    for path in glob.glob(os.path.join(packs, "race", "*.json")):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(path))
        if not m or m.group(1) >= date:
            continue
        doc = _load(path)
        det = (doc or {}).get("detail") or {}
        d, track, rn = det.get("date"), det.get("track"), det.get("raceNumber")
        if not d or not track or rn is None or d >= date:
            continue
        key = _store_key(d, track, rn)
        if key in have:
            continue
        runners = _settled_runners(det)
        if runners:
            added[key] = runners
    if added:
        os.makedirs(history_dir, exist_ok=True)
        by_month = defaultdict(dict)
        for key, runners in added.items():
            by_month[key[:7]][key] = runners
        for month, new_races in by_month.items():
            path = os.path.join(history_dir, month + ".json")
            doc = _load(path) or {"races": {}}
            doc.setdefault("races", {}).update(new_races)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False)
    return len(added)


def load_history(packs, date, history_dir=HISTORY_DIR):
    """Settled races before `date`: the history store merged with
    any settled race packs on disk (packs win on overlap).

    Returns (horse_hist, front_back, track_days): per-horse runs
    sorted by date, the venue-day front/back Spearman per
    (date, track), and the sorted race days per track.
    """
    cutoff = (datetime.strptime(date, "%Y-%m-%d")
              - timedelta(days=HISTORY_DAYS)).strftime("%Y-%m-%d")
    races = {}
    for key, runners in load_store(history_dir, date).items():
        d, track, rn = key.split("|")
        races[(d, track, int(rn))] = runners
    for path in glob.glob(os.path.join(packs, "race", "*.json")):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(path))
        if not m or not (cutoff <= m.group(1) < date):
            continue
        doc = _load(path)
        det = (doc or {}).get("detail") or {}
        d, track, rn = det.get("date"), det.get("track"), det.get("raceNumber")
        if not d or not track or rn is None or d >= date:
            continue
        runners = _settled_runners(det)
        if runners:
            races[(d, track, rn)] = runners
    horse_hist = defaultdict(list)
    day_pairs = defaultdict(list)
    day_races = defaultdict(int)
    for (d, track, rn), runners in races.items():
        cnt = 0
        for r in runners:
            horse_hist[r["name"]].append(
                {"date": d, "raceNumber": rn, "c1": r["c1"],
                 "field": r["field"], "finish": r["finish"]})
            if r["c1"] is not None and r["field"]:
                day_pairs[(d, track)].append(
                    (r["c1"] / r["field"], r["finish"] / r["field"]))
                cnt += 1
        if cnt:
            day_races[(d, track)] += 1
    for h in horse_hist.values():
        h.sort(key=lambda x: (x["date"], x["raceNumber"]))
    front_back = {}
    for key, pairs in day_pairs.items():
        if day_races[key] >= 5 and len(pairs) >= 30:
            front_back[key] = spearman(pairs)
        else:
            front_back[key] = None
    track_days = defaultdict(list)
    for (d, track) in front_back:
        track_days[track].append(d)
    for t in track_days:
        track_days[t].sort()
    return horse_hist, front_back, track_days


def trailing_bias(front_back, track_days, date, track):
    days = [x for x in track_days.get(track, []) if x < date][-10:]
    fbs = [front_back[(x, track)] for x in days
           if front_back.get((x, track)) is not None]
    return sum(fbs) / len(fbs) if len(fbs) >= 5 else None


def early_bias(today_races):
    """Pearson of raw c1 vs finish over today's settled 1-3R races."""
    keys = [k for k in today_races if k[2] <= 3 and today_races[k]]
    if len(keys) < 2:
        return None
    xs, ys = [], []
    for k in keys:
        for r in today_races[k]:
            if r["c1"] is not None:
                xs.append(r["c1"])
                ys.append(r["finish"])
    return pearson(xs, ys)


# ---------- detection ----------
def _merge_previous(out, previous, cards):
    """Fold the day's previously published signals back in.

    A horse published earlier in the day stays published (the
    day's judgement is fixed once made; only its role can widen).
    Horses no longer on the card (scratched / withdrawn) and
    races no longer on the card are dropped.
    """
    for rid, prev_hits in (previous.get("races") or {}).items():
        card = cards.get(rid)
        if not card:
            continue
        runners = {r["number"]: r for r in card["runners"]}
        hits = out.setdefault(rid, [])
        by_number = {h["number"]: h for h in hits}
        for ph in prev_hits or []:
            num = ph.get("number")
            runner = runners.get(num)
            if runner is None:
                continue
            cur = by_number.get(num)
            if cur is not None:
                cur["role"] = wider_role(cur["role"], ph.get("role"))
            else:
                hit = {"number": num, "name": runner["name"],
                       "winOdds": runner["winOdds"],
                       "role": ph.get("role") or "win"}
                hits.append(hit)
                by_number[num] = hit
        hits.sort(key=lambda x: x["number"])
        if not hits:
            del out[rid]
    return out


def detect(date, packs, history_dir=HISTORY_DIR, previous=None):
    day = _load(os.path.join(packs, "day", date + ".json")) or {}
    day_races = [r for r in day.get("races") or []
                 if str(r.get("id") or "").startswith("nar-")]
    horse_hist, front_back, track_days = load_history(packs, date, history_dir)

    cards = {}        # raceId -> {"track", "raceNumber", "runners": [...]}
    today_settled = {}  # (date, track, rn) -> settled runners
    for r in day_races:
        rid = r["id"]
        path = _race_pack_path(packs, rid)
        doc = _load(path) if path else None
        det = (doc or {}).get("detail") or {}
        if not det:
            continue
        settled = _settled_runners(det)
        if settled:
            today_settled[(date, det.get("track"), det.get("raceNumber"))] = settled
        live = _load(os.path.join(packs, "live-odds", rid + ".json")) or {}
        live_odds = {o.get("horse_no"): o.get("win_odds")
                     for o in live.get("odds") or []}
        runners = []
        for h in det.get("horses") or []:
            if h.get("scratched"):
                continue
            num = h.get("horseNumber")
            odds = live_odds.get(num)
            if odds is None:
                odds = h.get("winOdds")
            runners.append({"number": num, "name": h.get("name"),
                            "winOdds": odds})
        cards[rid] = {"track": det.get("track") or r.get("track"),
                      "raceNumber": det.get("raceNumber") or r.get("raceNumber"),
                      "runners": runners}

    out = {}
    for rid, card in cards.items():
        track, rn = card["track"], card["raceNumber"]
        runners = card["runners"]
        last_led, styles = [], []
        for r in runners:
            hist = [h for h in horse_hist.get(r["name"], [])
                    if h["date"] < date]
            last_led.append(1 if (hist and hist[-1]["c1"] == 1) else 0)
            styles.append([h["c1"] / h["field"] for h in hist
                           if h["c1"] is not None and h["field"]])
        n_last_led = sum(last_led)
        s2_day = False
        if rn is not None and rn >= 4:
            eb = early_bias({k: v for k, v in today_settled.items()
                             if k[1] == track})
            if eb is not None:
                tb = trailing_bias(front_back, track_days, date, track)
                s2_day = tb is not None and eb >= tb + BIAS_SHIFT
        hits = []
        for i, r in enumerate(runners):
            role = None
            is_front = len(styles[i]) >= 3 and \
                sum(styles[i]) / len(styles[i]) <= 0.30
            if s2_day and is_front:
                role = "winPlace"
            elif last_led[i] == 1 and n_last_led == 1:
                role = "win"
            if role:
                hits.append({"number": r["number"], "name": r["name"],
                             "winOdds": r["winOdds"], "role": role})
        if hits:
            hits.sort(key=lambda x: x["number"])
            out[rid] = hits
    if previous:
        out = _merge_previous(out, previous, cards)
    return {"date": date,
            "updatedAt": datetime.now(JST).isoformat(timespec="seconds"),
            "races": out}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.now(JST).strftime("%Y-%m-%d"))
    ap.add_argument("--packs-dir", default=PACKS)
    ap.add_argument("--out-dir", default=OUT_DIR)
    ap.add_argument("--history-dir", default=HISTORY_DIR)
    ap.add_argument("--update-history", action="store_true",
                    help="fold newly settled packs into the history store")
    args = ap.parse_args(argv)
    if args.update_history:
        n = fold_packs_into_store(args.packs_dir, args.history_dir, args.date)
        print(f"history store: +{n} races", file=sys.stderr)
    os.makedirs(args.out_dir, exist_ok=True)
    path = os.path.join(args.out_dir, args.date + ".json")
    previous = _load(path)
    if previous and previous.get("date") != args.date:
        previous = None
    body = detect(args.date, args.packs_dir, args.history_dir,
                  previous=previous)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False, indent=1)
    n = sum(len(v) for v in body["races"].values())
    print(f"signals {args.date}: {n} horses in {len(body['races'])} races "
          f"-> {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
