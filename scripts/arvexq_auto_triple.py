"""Daily トリプル馬単 file without a manual review step (2026-12-02, user
order "アプリのトリプル馬単でてないやん").

Target races: 南関東 (大井・川崎・船橋・浦和) sells トリプル馬単 on the day's
last three races, so the venue's last three published races are used.
Selections per race (from the published win probabilities, Harville exacta):
  本線 — the most likely 1st→2nd pair
  押さえ — the next most likely pair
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
    selected = {}
    for race in data["races"]:
        ps = pairs(race.get("candidates") or [])
        if not ps:
            continue
        picks = []
        for i, (p, x, y) in enumerate(ps[:2]):
            label = "本線" if i == 0 else "押さえ"
            picks.append({
                "first": x["number"], "second": y["number"],
                "reason": (f"{label}。勝率推定{_pct(x['winProbability'])}の{x['number']}{x['name']}が勝ち、"
                           f"{_pct(y['winProbability'])}の{y['number']}{y['name']}が2着に来る組み合わせ"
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
