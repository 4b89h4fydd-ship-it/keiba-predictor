#!/usr/bin/env python3
"""材料の中身チェック（2026-12-12, owner: 「全て探せ」「修正しろ」）.

Counting files is not enough: on 12/12 every collection run reported
success while the pages were being read wrongly (past-run finishes all
None, the training column holding horse names, the form index read
from a 3-row summary table, two newspaper columns merged into one,
the keibabook tables wiped by a race-day re-fetch). This check reads
the day's materials and raw collection and tests the *shape* of each
material. Every broken check prints a GitHub ::error:: line naming
the material, what was expected and what was found.

  python3 scripts/arvexq_materials_audit.py --date 2026-12-13 [--json out.json]

Exit code is 0 even when checks fail (the prediction's own material
gate decides what is published); --strict makes failures exit 1.

Debut races (新馬 / デビュー / 能力) are left out of the per-race
shares: they have no past runs by definition.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "rewrite", "data")
CHOKYO_RE = re.compile(r"^[^\sA-Za-z0-9]{1,10}\s?[A-E]$")
DEBUT_RE = re.compile(r"新馬|デビュー|能力|ルーキー")
#: 地方 tracks keibabook publishes training tables for
KB_NAR_TRACKS = ("船橋", "大井", "園田", "川崎", "浦和")


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _materials(date: str) -> dict:
    races = {}
    for name in (f"{date}.json", f"{date}-nar.json", f"{date}-jra.json"):
        d = _load(os.path.join(DATA, "nk_materials", name))
        if isinstance(d, dict):
            for rid, r in (d.get("races") or {}).items():
                if isinstance(r, dict) and isinstance(r.get("horses"), dict):
                    races.setdefault(rid, r)
    return races


def _details(date: str) -> dict:
    out = {}
    for f in glob.glob(os.path.join(DATA, "nk_forward", date, "race-details", "*.json")):
        d = _load(f)
        if isinstance(d, dict):
            out[os.path.basename(f)[:-5]] = d.get("detail") or d
    return out


def audit(date: str) -> list[dict]:
    mats = _materials(date)
    dets = _details(date)
    kb = (_load(os.path.join(DATA, "kb_forward", date, "training.json")) or {}).get("races") or {}
    checks: list[dict] = []

    def check(circ, name, ok, total, need, expect):
        if total <= 0:
            return
        share = ok / total
        checks.append({"circuit": circ, "check": name, "ok": ok, "total": total,
                       "share": round(share, 3), "need": need, "pass": share >= need,
                       "expect": expect})

    for circ in ("jra", "nar"):
        rids = [r for r in mats if r.startswith(circ)]
        if not rids:
            continue

        def title(rid):
            return str((dets.get(rid) or {}).get("title") or "")

        normal = [r for r in rids if not DEBUT_RE.search(title(r))]
        c = Counter()
        doubled = []
        for rid in normal:
            horses = mats[rid]["horses"]
            n = len(horses)
            c["races"] += 1
            c["horses"] += n
            # newspaper marks: one ◎ per tipster column
            cols = defaultdict(Counter)
            chok_have = chok_ok = 0
            for h in horses.values():
                press = h.get("press") or {}
                for t, g in (press.get("marks") or {}).items():
                    cols[t][g] += 1
                ch = press.get("chokyo")
                if ch:
                    chok_have += 1
                    chok_ok += bool(CHOKYO_RE.match(str(ch)))
            for t, cnt in cols.items():
                c["tipcols"] += 1
                if cnt["◎"] <= 1:
                    c["tipcols_ok"] += 1
                elif len(doubled) < 3:
                    doubled.append(f"{rid}:{t}")
            c["chokyo_have"] += chok_have
            c["chokyo_ok"] += chok_ok
            # people
            c["jockey"] += sum(1 for h in horses.values()
                               if ((h.get("coursePersons") or {}).get("jockey") or {}).get("starts") is not None)
            c["trainer"] += sum(1 for h in horses.values()
                                if ((h.get("coursePersons") or {}).get("trainer") or {}).get("starts") is not None)
            c["speed"] += sum(1 for h in horses.values()
                              if any(v is not None for v in (h.get("nk_recent") or [])))
            c["analysis"] += sum(1 for h in horses.values() if (h.get("horseAnalysis") or {}).get("overall"))
            c["style"] += sum(1 for h in horses.values() if h.get("styleClass"))
            fd = sum(1 for h in horses.values() if h.get("nkFormDev") is not None)
            c["formdev_races"] += 1
            c["formdev_full"] += fd * 2 >= n
            # past runs
            det = dets.get(rid) or {}
            for h in det.get("horses") or []:
                for run in h.get("allPastRuns") or []:
                    c["runs"] += 1
                    c["runs_finish"] += isinstance(run.get("finish"), int)
            h2h = [h.get("headToHead") for h in horses.values() if h.get("headToHead")]
            c["h2h"] += len(h2h)
            c["h2h_duels"] += sum(1 for x in h2h if (x.get("duels") or 0) > 0)
            # keibabook
            track = rid.split("-")[4] if rid.count("-") >= 4 else ""
            if circ == "jra" or track in KB_NAR_TRACKS:
                kr = kb.get(rid) or {}
                c["kb_races"] += 1
                c["kb_training"] += bool(any((x or {}).get("rows") for x in (kr.get("horses") or {}).values()))
                c["kb_card"] += bool(any((x or {}).get("marks") for x in (kr.get("card") or {}).values()))

        N = c["horses"]
        check(circ, "新聞の印（予想家1人の◎は1頭まで）", c["tipcols_ok"], c["tipcols"], 0.97,
              "同じ名前の列の重なりや追い切り欄の誤読がない")
        if circ == "jra":
            check(circ, "調教評価の形（短評＋A〜E）", c["chokyo_ok"], c["chokyo_have"], 0.95,
                  "調教の欄に馬名などが入っていない")
            check(circ, "調教評価の入り具合", c["chokyo_ok"], N, 0.8, "新馬以外の8割以上")
            check(circ, "調子の偏差値（全頭分あるレース）", c["formdev_full"], c["formdev_races"], 0.8,
                  "1〜3番だけでなく全頭")
            check(circ, "競馬ブックの出馬表の印", c["kb_card"], c["kb_races"], 0.9, "中央の全レース")
        check(circ, "騎手のコース成績", c["jockey"], N, 0.9, "新馬以外の9割以上")
        check(circ, "調教師のコース成績", c["trainer"], N, 0.9, "新馬以外の9割以上")
        check(circ, "タイム指数（近走）", c["speed"], N, 0.85, "新馬以外の85%以上")
        check(circ, "馬分析", c["analysis"], N, 0.8, "新馬以外の8割以上")
        check(circ, "過去走の着順", c["runs_finish"], c["runs"], 0.9, "着順が読めている（空でない）")
        check(circ, "対戦成績（先着の比較ができる）", c["h2h_duels"], c["h2h"], 0.5,
              "出会った馬の半分以上で着順比較ができる")
        if circ == "nar":
            check(circ, "脚質", c["style"], N, 0.9, "地方は新聞の脚質表から")
        check(circ, "競馬ブックの調教", c["kb_training"], c["kb_races"], 0.9,
              "中央と船橋・大井・園田などの掲載場")
        if doubled:
            checks[-1].setdefault("examples", doubled)
    return checks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--json", default="")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    checks = audit(a.date)
    bad = [x for x in checks if not x["pass"]]
    name = {"jra": "中央", "nar": "地方"}
    for x in checks:
        mark = "OK " if x["pass"] else "NG "
        print(f"AUDIT {mark}{name[x['circuit']]} {x['check']}: {x['ok']}/{x['total']} "
              f"({x['share']:.0%}, 基準 {x['need']:.0%})")
    for x in bad:
        print(f"::error::材料の中身チェック NG：{name[x['circuit']]}の{x['check']} "
              f"{x['share']:.0%}（基準 {x['need']:.0%}・{x['expect']}）")
    if a.json:
        os.makedirs(os.path.dirname(a.json) or ".", exist_ok=True)
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"date": a.date, "checks": checks}, f, ensure_ascii=False, indent=1)
    if not checks:
        print(f"::warning::材料の中身チェック：{a.date} の材料が見つからない")
    return 1 if (a.strict and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
