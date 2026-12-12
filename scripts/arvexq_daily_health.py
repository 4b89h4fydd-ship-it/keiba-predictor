"""毎朝のデータ点検 (owner 2026-12-12: "毎朝点検はやって！いまの予想は
データが全てやし").

Checks the day's published data and names every gap:
  races   day pack present; every race pack present with named runners
  marks   original marks (rewrite/data/original_researched) cover every
          race that should have them (not ばんえい / 障害), and were made
          by today's model; the day's scope file exists
  odds    live odds refreshed within 20 minutes for races in the next
          2 hours (08:30-21:00 JST only)
  win5    a WIN5 file when there are 中央 races and netkeiba lists one
  triple  a トリプル馬単 file when a 南関東 venue has 3+ races
Writes arvexq/ui/static/api-static/health/<date>.json and prints one
line per problem as HEALTH_FIX <job> so the workflow can re-run it.

  python scripts/arvexq_daily_health.py [--date YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = os.path.join(ROOT, "arvexq", "ui", "static", "api-static")
JST = dt.timezone(dt.timedelta(hours=9))
MINAMI = ("大井", "船橋", "川崎", "浦和")


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def check(date: str, now: dt.datetime) -> dict:
    problems, fixes = [], set()
    day = load(os.path.join(API, "day", f"{date}.json"))
    if not isinstance(day, dict) or not day.get("races"):
        return {"date": date, "checkedAt": now.isoformat(timespec="seconds"), "ok": False,
                "races": 0, "problems": ["その日の出走表（day）がありません"], "fixes": ["static-api"]}
    rows = [r for r in day["races"] if isinstance(r, dict) and r.get("id")]
    ids = [str(r["id"]) for r in rows]
    post = {str(r["id"]): str(r.get("scheduledStartTime") or r.get("startTime") or "")[:5] for r in rows}

    # races: packs and runner names
    missing_pack, nameless = [], []
    surf = {}
    for rid in ids:
        pack = load(os.path.join(API, "race", f"{rid}.json"))
        det = (pack or {}).get("detail") if isinstance(pack, dict) else None
        if not isinstance(det, dict):
            missing_pack.append(rid)
            continue
        surf[rid] = det.get("surface")
        for h in det.get("horses") or []:
            if isinstance(h, dict) and not h.get("scratched") and not h.get("name"):
                nameless.append(rid)
                break
    if missing_pack:
        problems.append(f"レースのデータが無い：{len(missing_pack)}レース（{', '.join(missing_pack[:3])}…）")
        fixes.add("static-api")
    if nameless:
        problems.append(f"馬名が抜けている：{len(nameless)}レース（{', '.join(nameless[:3])}）")
        fixes.add("static-api")

    # marks
    should = [rid for rid in ids if "帯広" not in rid and surf.get(rid) != "障害"]
    orig = load(os.path.join(ROOT, "rewrite", "data", "original_researched", f"{date}.json")) or {}
    oraces = orig.get("races") or {}
    # 材料チェックで見送ったレース (2026-12-12): rerunning the marks
    # cannot fill them, so they are reported, not "fixed".
    held = orig.get("withheld") or {}
    if held:
        groups = sorted({g for v in held.values() if isinstance(v, dict) for g in v.get("missing") or []})
        problems.append(f"材料不足で予想を見送り：{len(held)}レース（欠けている材料：{'・'.join(groups)}）")
    should = [rid for rid in should if rid not in held]
    no_mark = [rid for rid in should if not any(
        isinstance(h, dict) and h.get("mark") == "◎" for h in (oraces.get(rid) or {}).get("horses") or [])]
    if no_mark:
        problems.append(f"印が無い：{len(no_mark)}レース（{', '.join(no_mark[:3])}…）")
        fixes.add("original")
    old_model = [rid for rid, b in oraces.items() if isinstance(b, dict) and not b.get("rankModel")]
    if oraces and old_model:
        problems.append(f"印が古いモデルのまま：{len(old_model)}レース")
        fixes.add("original")
    if not os.path.exists(os.path.join(API, "original-scope", f"{date}.json")):
        problems.append("その日の印の公開範囲（scope）がありません")
        fixes.add("original")

    # odds: fresh within 20 min for races in the next 2 hours
    hm = now.strftime("%H%M")
    if "0830" <= hm <= "2100":
        stale = []
        for rid in should:
            p = post.get(rid)
            if not p or ":" not in p:
                continue
            off = now.replace(hour=int(p[:2]), minute=int(p[3:5]), second=0, microsecond=0)
            mins = (off - now).total_seconds() / 60
            if not (0 <= mins <= 120):
                continue
            live = load(os.path.join(API, "live-odds", f"{rid}.json")) or {}
            try:
                at = dt.datetime.fromisoformat(str(live.get("oddsUpdatedAt")).replace("Z", "+00:00"))
                age = (now - at.astimezone(JST)).total_seconds() / 60
            except ValueError:
                age = None
            if age is None or age > 20:
                stale.append(rid)
        if stale:
            problems.append(f"オッズが20分以上更新されていない：{len(stale)}レース（{', '.join(stale[:3])}…）")
            fixes.add("odds")

    # WIN5 / triple
    jra = [rid for rid in should if rid.startswith("jra-")]
    if len(jra) >= 24 and dt.date.fromisoformat(date).weekday() >= 5 and \
            not os.path.exists(os.path.join(API, "win5", f"{date}.json")):
        problems.append("WIN5のファイルがありません")
        fixes.add("triple")
    by_venue = {}
    for rid in should:
        if rid.startswith("nar-") and rid.split("-")[4] in MINAMI:
            by_venue[rid.split("-")[4]] = by_venue.get(rid.split("-")[4], 0) + 1
    if any(c >= 3 for c in by_venue.values()) and \
            not os.path.exists(os.path.join(API, "triple-umantan", f"{date}.json")):
        problems.append("トリプル馬単のファイルがありません")
        fixes.add("triple")

    return {"date": date, "checkedAt": now.isoformat(timespec="seconds"), "ok": not problems,
            "races": len(ids), "marked": len(should) - len(no_mark), "problems": problems,
            "fixes": sorted(fixes)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    a = ap.parse_args()
    now = dt.datetime.now(JST)
    date = a.date or now.strftime("%Y-%m-%d")
    body = check(date, now)
    out = os.path.join(API, "health")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, f"{date}.json"), "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=1)
    print("HEALTH", date, "ok" if body["ok"] else "problems", len(body["problems"]))
    for p in body["problems"]:
        print("HEALTH_PROBLEM", p)
    for job in body["fixes"]:
        print("HEALTH_FIX", job)
    return 0


if __name__ == "__main__":
    sys.exit(main())
