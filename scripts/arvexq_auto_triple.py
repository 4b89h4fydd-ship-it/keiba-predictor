"""Daily トリプル馬単 file without a manual review step (2026-12-02, user
order "アプリのトリプル馬単でてないやん").

Target races: 南関東 (大井・川崎・船橋・浦和) sells トリプル馬単 on the day's
last three races, so the venue's last three published races are used.
Selections per race (from the published win probabilities, Harville exacta):
  本線 — the most likely 1st→2nd pair
  押さえ — the following pairs, in probability order
Every race starts from 本線+押さえ (2 pairs); the legs are then widened
one pair at a time, thinnest leg first (ties: the leg whose next pair is
most likely), while the combination total stays within MAX_POINTS
points — 50 points = 5,000 yen at 100 yen a point (2026-12-03, user
order "もうちょい買い目ふやしていいよ。5000円以内").
Reasons state only the published figures; no odds are used.

  python scripts/arvexq_auto_triple.py --date 2026-12-02
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = os.path.join(ROOT, "arvexq", "ui", "static", "api-static")
NANKAN = ("大井", "川崎", "船橋", "浦和")
MAX_POINTS = 50


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def targets(date: str) -> tuple[str, list[str]] | None:
    try:
        day = json.load(open(os.path.join(API, "day", f"{date}.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for venue in NANKAN:
        rows = []
        for r in day.get("races") or []:
            if r.get("track") != venue or not str(r.get("id", "")).startswith("nar-"):
                continue
            path = os.path.join(API, "race", f"{r['id']}.json")
            try:
                det = json.load(open(path, encoding="utf-8"))["detail"]
            except (OSError, ValueError, KeyError):
                continue
            if det.get("predictionMarks"):
                rows.append((int(det.get("raceNumber") or r.get("raceNumber") or 0), r["id"]))
        if len(rows) >= 3:
            rows.sort()
            return venue, [rid for _, rid in rows[-3:]]
    return None


def pairs(cands: list[dict]) -> list[tuple[float, dict, dict]]:
    """1st→2nd probabilities, discounted Harville (2nd ∝ p^0.75)."""
    out = []
    for a in cands:
        pa = a.get("winProbability") or 0
        s2 = sum((c.get("winProbability") or 0) ** 0.75 for c in cands if c is not a)
        for b in cands:
            if a is b:
                continue
            pb = b.get("winProbability") or 0
            if pa > 0 and s2 > 0:
                out.append((pa * pb ** 0.75 / s2, a, b))
    out.sort(key=lambda x: -x[0])
    return out


def plan_counts(all_pairs: list[list], cap: int = MAX_POINTS) -> list[int]:
    """Per-race pick counts.  Every race starts from 2 pairs (本線 +
    押さえ, or fewer when the race has fewer pairs); then the thinnest
    leg is widened one pair at a time — ties go to the leg whose next
    pair is most likely — while the product of the counts (the ticket
    total) stays within cap points."""
    counts = [min(2, len(ps)) for ps in all_pairs]

    def total(cs: list[int]) -> int:
        t = 1
        for c in cs:
            t *= max(1, c)
        return t

    while True:
        best = None
        best_key = None
        for i, ps in enumerate(all_pairs):
            if counts[i] >= len(ps):
                continue
            trial = counts[:]
            trial[i] += 1
            if total(trial) > cap:
                continue
            key = (counts[i], -ps[counts[i]][0], i)
            if best_key is None or key < best_key:
                best_key = key
                best = i
        if best is None:
            return counts
        counts[best] += 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    t = targets(a.date)
    if not t:
        print(json.dumps({"date": a.date, "triple": None, "reason": "no 南関東 venue with 3 published races"}, ensure_ascii=False))
        return 0
    venue, ids = t
    build = [sys.executable, os.path.join(ROOT, "scripts", "arvexq_build_jushoshiki.py"),
             "--date", a.date, "--triple-venue", venue, "--triple", ",".join(ids)]
    subprocess.run(build, check=True)
    out_path = os.path.join(API, "triple-umantan", f"{a.date}.json")
    data = json.load(open(out_path, encoding="utf-8"))
    all_pairs = [pairs(race.get("candidates") or []) for race in data["races"]]
    counts = plan_counts(all_pairs)
    selected = {}
    for race, ps, n_picks in zip(data["races"], all_pairs, counts):
        if not ps:
            continue
        picks = []
        for i, (p, x, y) in enumerate(ps[:n_picks]):
            label = "本線" if i == 0 else "押さえ"
            picks.append({
                "first": x["number"], "second": y["number"],
                "reason": (f"{label}。勝率推定{_pct(x['winProbability'])}の{x['number']}番{x['name']}が勝ち、"
                           f"{_pct(y['winProbability'])}の{y['number']}番{y['name']}が2着に来る組み合わせ"
                           f"（1着→2着の推定{_pct(p)}）。"),
            })
        selected[race["raceId"]] = picks
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(selected, f, ensure_ascii=False)
        sel_path = f.name
    subprocess.run(build + ["--selected", sel_path], check=True)
    os.unlink(sel_path)
    print(json.dumps({"date": a.date, "triple": venue, "races": ids}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
