#!/usr/bin/env python3
"""Material coverage report (owner order 2026-12-10, 材料カバレッジ調査).

For every signal the odds-free lanes use (arvexq/prediction/oddsfree_nar
and oddsfree_jra SIGNALS), how many runners actually carry a value:

  1. share of runners with a value — last 30 days and the whole store
  2. share of races where every runner has it
  3. per-day share for the last 14 days (a signal that stopped shows)
  4. GATE_CORE pass rate per race (each lane's own gate)
  5. races in the last 14 days that would not issue on the lane
     (gate fail, or a date with no lane records file at all)

Missing (key absent / None) and a stored 0 are counted apart: "0値%" is
the share of runners whose value is exactly 0.

Reads the private lane stores (rewrite/data/oddsfree_nar, oddsfree_jra:
dataset.json plus the per-date <date>.json files).  Writes only
aggregate percentages to rewrite/data/research/material_coverage/
README.md — no netkeiba values leave the private store.  Survey only:
nothing is collected or repaired here.
"""
from __future__ import annotations

import glob
import json
import os
import sys
from collections import defaultdict
from datetime import date as _date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from arvexq.prediction import oddsfree_jra as JRA  # noqa: E402
from arvexq.prediction import oddsfree_nar as NAR  # noqa: E402

JST = timezone(timedelta(hours=9))
OUT = os.path.join(ROOT, "rewrite", "data", "research", "material_coverage", "README.md")


def load_lane(base: str, segment: str | None) -> dict[str, dict]:
    """{race_id: record}: dataset.json plus every <date>.json (the
    per-date file wins, it is the serving copy)."""
    recs: dict[str, dict] = {}
    paths = [os.path.join(base, "dataset.json")] + sorted(
        glob.glob(os.path.join(base, "20[0-9][0-9]-[0-9][0-9]-[0-9][0-9].json")))
    for path in paths:
        try:
            rows = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rows, dict):
            rows = rows.get("races") or rows.get("records") or []
        for r in rows:
            if not isinstance(r, dict) or not r.get("race_id") or not r.get("field"):
                continue
            if segment and r.get("segment", segment) != segment:
                continue
            recs[r["race_id"]] = r
    return recs


def day_files(base: str) -> set[str]:
    return {os.path.basename(p)[:-5] for p in
            glob.glob(os.path.join(base, "20[0-9][0-9]-[0-9][0-9]-[0-9][0-9].json"))}


def has(v) -> bool:
    return v is not None and not (isinstance(v, float) and v != v)


def coverage(records: list[dict], signals: list[str]) -> dict[str, dict]:
    out = {}
    for k in signals:
        horses = present = zero = full = 0
        for r in records:
            sig = r.get("signals") or {}
            field = r["field"]
            got = 0
            for n in field:
                v = (sig.get(str(n)) or {}).get(k)
                horses += 1
                if has(v):
                    present += 1
                    got += 1
                    if v == 0:
                        zero += 1
            if field and got == len(field):
                full += 1
        out[k] = {"horses": horses, "present": present, "zero": zero,
                  "races": len(records), "full": full}
    return out


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}" if b else "-"


def lane_section(name: str, mod, base: str, segment: str | None, today: str) -> list[str]:
    recs = load_lane(base, segment)
    allr = sorted(recs.values(), key=lambda r: (r.get("date") or "", r["race_id"]))
    d30 = (_date.fromisoformat(today) - timedelta(days=30)).isoformat()
    d14 = (_date.fromisoformat(today) - timedelta(days=14)).isoformat()
    last30 = [r for r in allr if (r.get("date") or "") >= d30]
    last14 = [r for r in allr if (r.get("date") or "") >= d14]
    signals = list(mod.SIGNALS)
    dropped = set(getattr(mod, "NAR_DROP", ())) | set(getattr(mod, "JRA_DROP", ()))
    lines = [f"## {name}（{getattr(mod, 'LANE_VERSION', '')}）", ""]
    if not allr:
        lines += [f"データなし（{os.path.relpath(base, ROOT)} が空、または読めない）", ""]
        return lines
    dates = sorted({r.get("date") for r in allr if r.get("date")})
    nh = sum(len(r["field"]) for r in allr)
    nh30 = sum(len(r["field"]) for r in last30)
    lines += [f"- 蓄積全体: {dates[0]}〜{dates[-1]}、{len(allr)}レース、{nh}頭",
              f"- 直近30日（{d30}〜）: {len(last30)}レース、{nh30}頭", ""]
    c_all, c_30 = coverage(allr, signals), coverage(last30, signals)
    order = sorted(signals, key=lambda k: (c_30[k]["present"] / max(1, c_30[k]["horses"])
                                           if last30 else c_all[k]["present"] / max(1, c_all[k]["horses"])))
    lines += ["### 1・2. 信号ごとの埋まり具合（直近30日の低い順）", "",
              "| 信号 | モデルで使用 | 直近30日 値あり% | 全体 値あり% | 直近30日 0値% | 直近30日 全頭そろうレース% |",
              "|---|---|---|---|---|---|"]
    for k in order:
        a, b = c_30[k], c_all[k]
        lines.append(f"| {k} | {'使わない' if k in dropped else '使う'} | {pct(a['present'], a['horses'])} | "
                     f"{pct(b['present'], b['horses'])} | {pct(a['zero'], a['horses'])} | {pct(a['full'], a['races'])} |")
    # 3. per day, last 14 days
    days = sorted({r.get("date") for r in last14 if r.get("date")})
    by_day = defaultdict(list)
    for r in last14:
        by_day[r.get("date")].append(r)
    if days:
        lines += ["", "### 3. 日ごとの値あり%（直近14日）", "",
                  "| 信号 | " + " | ".join(d[5:] for d in days) + " |",
                  "|---|" + "---|" * len(days)]
        per = {d: coverage(by_day[d], signals) for d in days}
        for k in order:
            lines.append(f"| {k} | " + " | ".join(pct(per[d][k]["present"], per[d][k]["horses"]) for d in days) + " |")
        lines.append("| （レース数） | " + " | ".join(str(len(by_day[d])) for d in days) + " |")
    # 4. gate
    gate = list(mod.GATE_CORE)
    thr = getattr(mod, "GATE_THRESHOLD", 0.9)

    def passes(r):
        f = r["field"]
        sig = r.get("signals") or {}
        return all(sum(1 for n in f if has((sig.get(str(n)) or {}).get(k))) / len(f) >= thr for k in gate)
    p_all = sum(passes(r) for r in allr)
    p_30 = sum(passes(r) for r in last30)
    lines += ["", f"### 4. 完全性ゲート（{' / '.join(gate)} がそれぞれ{int(thr * 100)}%以上）", "",
              f"- 直近30日: {p_30}/{len(last30)}レース通過（{pct(p_30, len(last30))}%）",
              f"- 蓄積全体: {p_all}/{len(allr)}レース通過（{pct(p_all, len(allr))}%）"]
    # 5. last 14 days: gate fails and dates with no lane file
    files = day_files(base)
    fails14 = [r for r in last14 if not passes(r)]
    lines += ["", "### 5. 直近14日で、このレーンで出せなかったレース", "",
              f"- ゲート不通過: {len(fails14)}レース（{len(last14)}レース中）"]
    if fails14:
        cnt = defaultdict(int)
        for r in fails14:
            cnt[r.get("date")] += 1
        lines.append("  - 日別: " + "、".join(f"{d[5:]} {n}" for d, n in sorted(cnt.items())))
    lines.append(f"- 当日ファイル（<日付>.json）が残っている日: {len(files)}日"
                 + (f"（{'、'.join(sorted(files))}）" if files else "")
                 + "。蓄積（dataset.json）に入った日はここでは数えません")
    lines.append(f"- 蓄積の最終日: {dates[-1]}（これより後の日はまだ蓄積に入っていません）")
    lines.append("- 注: 実際に旧レーンへ回ったかの記録は発行ログ側にあり、ここではゲートの判定を当日の材料に当て直した数です。")
    return lines + [""]


def main() -> int:
    today = datetime.now(JST).date().isoformat()
    lines = ["# 材料カバレッジ調査", "",
             f"作成: {datetime.now(JST).strftime('%Y-%m-%d %H:%M')} JST（scripts/arvexq_material_coverage.py）", "",
             "値が無い（キーなし・None）と 0 が入っているは分けて数えています。「0値%」が 0 の割合です。",
             "数字は非公開の材料（rewrite/data/oddsfree_nar, oddsfree_jra）から出した割合だけで、材料の値そのものは載せていません。", ""]
    lines += lane_section("地方", NAR, NAR.data_dir(), "nar", today)
    lines += lane_section("中央", JRA, JRA.data_dir(), None, today)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
