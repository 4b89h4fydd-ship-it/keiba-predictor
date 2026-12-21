"""Daily トリプル馬単 file without a manual review step (2026-12-02, user
order "アプリのトリプル馬単でてないやん").

Target races: 南関東 (大井・川崎・船橋・浦和) sells トリプル馬単 on the day's
last three races, so the venue's last three published races are used.

Bet logic (2026-12-04 rework, user order): the plans are built on
the market, not the engine -- each race's win odds in the pack,
normalised to implied probabilities, exacta pairs by the shared
discounted-Harville formula, and the per-leg pair counts from the
shared greedy allocator (marginal hit gain per point) in
scripts/arvexq_jushoshiki_plan.py.  Two versions are published in
the file's "plans" (本線版 / 高配当版); this script's "selected"
entries are the 本線版's pairs, as before.  The unit price is now
50 yen and the cap 100 points, so the total never exceeds
5,000 yen; the builder hard-fails on any plan over the cap.
Reasons state the market figures the pairs were picked on (a race
whose pack carries no full odds falls back to the engine's
published figures, recorded in the plan's "basis").

  python scripts/arvexq_auto_triple.py --date 2026-12-02
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arvexq_jushoshiki_plan as planmod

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
            # Target selection rests on the meeting, not on the marks
            # (2026-12-21 fix): トリプル馬単 is sold on the venue's last
            # three races of the day, so a day whose packs carry no
            # predictionMarks (predictionStatus disabled, as on
            # 2026-12-21 at 浦和) still has its triple.  The pack only
            # has to exist; the number comes from the pack or the day.
            rows.append((int(det.get("raceNumber") or r.get("raceNumber") or 0), r["id"]))
        if len(rows) >= 3:
            rows.sort()
            return venue, [rid for _, rid in rows[-3:]]
    return None


def _frozen(date: str) -> str | None:
    """Freeze guard (2026-12-04 delivery flow): the formal triple
    bets are posted once, about 60 minutes before the first leg,
    from this file's plans, and never changed afterwards — so
    once that post is due, regenerating the file would silently
    change what was posted (and what the nightly report scores).
    Returns a reason when today's published file must be left
    untouched; other days and plan-less files rebuild as before.
    """
    import datetime as dt
    jst = dt.timezone(dt.timedelta(hours=9))
    if date != dt.datetime.now(jst).date().isoformat():
        return None
    path = os.path.join(API, "triple-umantan", f"{date}.json")
    try:
        data = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not data.get("plans"):
        return None
    first = (data.get("races") or [{}])[0]
    due = planmod.formal_post_at(date, first.get("startTime") or "", "triple")
    if due is not None and dt.datetime.now(jst) >= due:
        return f"formal post was due at {due:%H:%M} JST; published plans are frozen"
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    frozen = _frozen(a.date)
    if frozen:
        print(json.dumps({"date": a.date, "triple": None, "frozen": True, "reason": frozen}, ensure_ascii=False))
        return 0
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
    plans = data.get("plans") or {}
    honsen = plans.get("honsen") or {}
    legs = honsen.get("legs") or []
    if len(legs) != len(data["races"]):
        print(json.dumps({"date": a.date, "triple": None, "reason": "builder produced no honsen plan"}, ensure_ascii=False))
        return 0
    selected = {}
    for race, leg in zip(data["races"], legs):
        picks = []
        for i, pair in enumerate(leg.get("pairs") or []):
            label = "本線" if i == 0 else "押さえ"
            picks.append({
                "first": pair["firstNumber"], "second": pair["secondNumber"],
                "reason": (f"{label}。{pair['firstNumber']}番{pair['firstName']}が勝ち、"
                           f"{pair['secondNumber']}番{pair['secondName']}が2着に来る組み合わせ"
                           f"（1着→2着の推定{_pct(pair['prob'])}・オッズ換算）。"),
            })
        if picks:
            selected[race["raceId"]] = picks
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(selected, f, ensure_ascii=False)
        sel_path = f.name
    subprocess.run(build + ["--selected", sel_path], check=True)
    os.unlink(sel_path)
    data = json.load(open(out_path, encoding="utf-8"))
    plans = data.get("plans") or {}
    summary = {
        name: {"points": p.get("points"), "amount": p.get("amount")}
        for name, p in plans.items()
    }
    print(json.dumps({"date": a.date, "triple": venue, "races": ids, "plans": summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
