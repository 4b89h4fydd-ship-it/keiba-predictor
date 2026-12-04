"""Daily WIN5 file without a manual review step (2026-12-02, user order
"トリプル馬単、ウィン5もX.ノートで出すか").

Target races come from netkeiba's WIN5 page (対象レース: five links to
shutuba.html?race_id=..., with "<venue><n>R" in the link text and the date
in the page). The races must already be published here (static packs).
Selections per race: the top three runners on the plan basis
(2026-12-04 rework -- the normalised market probabilities from the
pack's win odds; the engine's published win probabilities only when
a race's pack carries no full odds).  Reasons state the figures the
runners were picked on and name the runner with its number
(2026-12-03, user order: reasons carry 馬番+馬名).  The bet plans
themselves (本線版 / 高配当版) are built by
arvexq_build_jushoshiki.py from the same basis.

  python scripts/arvexq_auto_win5.py [--date YYYY-MM-DD] [--html saved.html]
Without --date, builds whatever date the page shows.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arvexq_jushoshiki_plan as planmod

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = os.path.join(ROOT, "arvexq", "ui", "static", "api-static")
URL = "https://race.netkeiba.com/top/win5.html"
VENUES = "札幌|函館|福島|新潟|東京|中山|中京|京都|阪神|小倉"


def fetch() -> str:
    import requests
    r = requests.get(URL, timeout=30, headers={"User-Agent": "Mozilla/5.0 (ARVEXQ win5 reader)"})
    r.raise_for_status()
    for enc in ("utf-8", "euc-jp"):
        try:
            return r.content.decode(enc)
        except UnicodeDecodeError:
            continue
    return r.content.decode("utf-8", "replace")


def parse(html: str) -> tuple[str | None, list[tuple[str, int]]]:
    m = re.search(r"(20\d\d)年\s*(\d{1,2})月\s*(\d{1,2})日", html)
    date = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else None
    races, seen = [], set()
    for rid, text in re.findall(r'shutuba\.html\?race_id=(\d{12})[^>]*>(.*?)</a>', html, re.S):
        t = re.sub(r"<[^>]+>", " ", text)
        v = re.search(rf"({VENUES})\s*(\d{{1,2}})\s*R", t)
        if v and rid not in seen:
            seen.add(rid)
            races.append((v.group(1), int(v.group(2))))
    return date, races[:5]


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _frozen(date: str | None) -> str | None:
    """Freeze guard (2026-12-04 delivery flow): the formal WIN5
    bets are posted once, about 60 minutes before the deadline,
    from this file's plans, and never changed afterwards — so
    once that post is due, regenerating the file would silently
    change what was posted (and what the nightly report scores).
    Returns a reason when today's published file must be left
    untouched; other days and plan-less files rebuild as before.
    """
    import datetime as dt
    jst = dt.timezone(dt.timedelta(hours=9))
    target = date or dt.datetime.now(jst).date().isoformat()
    if target != dt.datetime.now(jst).date().isoformat():
        return None
    path = os.path.join(API, "win5", f"{target}.json")
    try:
        data = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not data.get("plans"):
        return None
    first = (data.get("races") or [{}])[0]
    due = planmod.formal_post_at(target, first.get("startTime") or "", "win5")
    if due is not None and dt.datetime.now(jst) >= due:
        return f"formal post was due at {due:%H:%M} JST; published plans are frozen"
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--html")
    a = ap.parse_args()
    frozen = _frozen(a.date)
    if frozen:
        print(json.dumps({"win5": None, "frozen": True, "reason": frozen}, ensure_ascii=False))
        return 0
    html = open(a.html, encoding="utf-8").read() if a.html else fetch()
    date, races = parse(html)
    if a.date and date != a.date:
        print(json.dumps({"win5": None, "reason": f"page shows {date}, not {a.date}"}, ensure_ascii=False))
        return 0
    if not date or len(races) != 5:
        print(json.dumps({"win5": None, "reason": f"could not read 5 races (date={date}, races={races})"}, ensure_ascii=False))
        return 0
    ids = [f"jra-{date}-{v}-{n:02d}" for v, n in races]
    missing = [i for i in ids if not os.path.exists(os.path.join(API, "race", f"{i}.json"))]
    if missing:
        print(json.dumps({"win5": None, "date": date, "reason": "races not published yet", "missing": missing}, ensure_ascii=False))
        return 0
    build = [sys.executable, os.path.join(ROOT, "scripts", "arvexq_build_jushoshiki.py"), "--date", date, "--win5", ",".join(ids)]
    subprocess.run(build, check=True)
    data = json.load(open(os.path.join(API, "win5", f"{date}.json"), encoding="utf-8"))
    selected = {}
    for race in data["races"]:
        cands = [c for c in race.get("candidates") or [] if c.get("winProbability")]
        if not cands:
            continue
        if all(c.get("marketProbability") is not None for c in cands):
            ranked = sorted(cands, key=lambda c: (-c["marketProbability"], c["number"]))
            top = ranked[:3]
            selected[race["raceId"]] = [{
                "number": c["number"],
                "reason": (f"{c['number']}番{c['name']}。単勝{c['winOdds']}倍・市場確率{_pct(c['marketProbability'])}で、"
                           f"このレースの市場{i + 1}番手。"),
            } for i, c in enumerate(top)]
        else:
            top = cands[:3]
            selected[race["raceId"]] = [{
                "number": c["number"],
                "reason": (f"{c['number']}番{c['name']}。勝率推定{_pct(c['winProbability'])}で、このレース{i + 1}番手の評価。" if i else
                           f"{c['number']}番{c['name']}。勝率推定{_pct(c['winProbability'])}で、このレースの1番手。"),
            } for i, c in enumerate(top)]
    if not selected:
        print(json.dumps({"win5": None, "date": date, "reason": "no forecast probabilities"}, ensure_ascii=False))
        return 0
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(selected, f, ensure_ascii=False)
        sel = f.name
    subprocess.run(build + ["--selected", sel], check=True)
    os.unlink(sel)
    data = json.load(open(os.path.join(API, "win5", f"{date}.json"), encoding="utf-8"))
    plans = {
        name: {"points": p.get("points"), "amount": p.get("amount")}
        for name, p in (data.get("plans") or {}).items()
    }
    print(json.dumps({"win5": date, "races": ids, "plans": plans}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
