#!/usr/bin/env python3
"""Original (オリジナル) reading materials — the four added
elements, for in-scope races only.

Owner decision (2026-12-07): the same four elements the blind
trial added to its dossiers are part of the production reading
materials too:

    1. タイム比較 — each past run's time against the standard
       winning time for the same track / surface / distance /
       going (標準勝ち時計との差秒), so runs can be compared
       across races, not only by margin.
    2. レースの質 — for each past run, how the OTHER horses from
       that race did on their next start (次走3着内率 /
       次走平均着順率): the level of the race the run came from.
    3. 当日の馬場傾向 (タイム面) — todayTimeTrend: the day's
       earlier races' winning times against their standards.
       On a race morning those results do not exist yet, so the
       field honestly reads 判定不能 then; the pack's own
       trackSpeed block (RaceDB time-based going) is passed
       through alongside as packTrackSpeed.  Rebuilding the
       materials after the day fills the trend in for the
       nightly review.
    4. 馬体重増減 — the target race's published body weight and
       change (pre-race information, carried by the pack), plus
       each past run's weight change.

Field names and the calculations mirror the trial's
~/workspace/original-trial/make_dossier.py exactly (same
standard: same track/surface/distance/condition winning-time
mean over archive data BEFORE the target date, minimum sample
5, falling back to all-goings with the fallback named in
標準勝ち時計_種別; race quality from next starts strictly
before the target date).

Sources: the static packs (entries and past runs) and the
in-repo results archive rewrite/data/research/results/<date>
.json (the same archive the trial reads).  Only races in the
day's original scope (arvexq_original_scope.classify_day) get
materials — out-of-scope races are not read, so they need none.

    python scripts/arvexq_original_materials.py --date 2026-12-07 \
        [--packs arvexq/ui/static/api-static] \
        [--archive rewrite/data/research/results] \
        [--out rewrite/data/original_materials/2026-12-07.json]

Output: rewrite/data/original_materials/<date>.json
    {"date": ..., "version": "original-materials-v1",
     "races": {"<raceId>": {"categories": [...],
        "todayTimeTrend": {...}, "packTrackSpeed": {...}|null,
        "horses": [{"horseNumber":..., "name":...,
                    "馬体重":..., "馬体重増減":...,
                    "近5走": [{..., "走破タイム":...,
                              "標準勝ち時計との差秒":...,
                              "標準勝ち時計_サンプル数":...,
                              "標準勝ち時計_種別":...,
                              "レースの質_他馬次走成績": {...}|null,
                              "馬体重増減":...}]}]}}
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import date as _date
from pathlib import Path
from statistics import mean

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arvexq_original_scope as scopemod

MATERIALS_VERSION = "original-materials-v1"
STD_MIN_SAMPLE = 5  # 標準勝ち時計を計算する最小サンプル数 (trialと同じ)


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _norm_surface(s):
    """Pack runs write ダ, the results archive writes ダート —
    normalise to the archive's spelling for standard lookups."""
    return {"ダ": "ダート"}.get(s, s)


class Archive:
    """The in-repo results archive, indexed the way the trial's
    make_dossier.py indexes it."""

    def __init__(self, archive_dir: Path, target: _date):
        self.std_cond: dict = {}   # (場,種別,距離,状態) -> [勝ち時計]
        self.std_all: dict = {}    # (場,種別,距離) -> [勝ち時計]
        self.appearances: dict = {}  # 馬名 -> [(日付, racekey, 着順, 頭数)]
        self.race_fields: dict = {}  # racekey -> [馬名]
        self.target_races: list = []  # 対象日のレース (todayTimeTrend用)
        for fp in sorted(glob.glob(str(archive_dir / "*.json"))):
            dstr = os.path.basename(fp)[:-5]
            try:
                fdate = _date.fromisoformat(dstr)
            except ValueError:
                continue
            if fdate > target:
                continue
            data = _load_json(Path(fp)) or {}
            races = data.get("races") or {}
            if fdate == target:
                self.target_races = list(races.values())
                continue  # 対象日の結果は標準・質の計算には使わない
            for race in races.values():
                fins = race.get("finishers") or []
                if not fins:
                    continue
                winner = next((f for f in fins if f.get("finish") == 1), None)
                racekey = f"{dstr}|{race.get('track')}|{race.get('raceNumber')}"
                self.race_fields[racekey] = [f.get("name") for f in fins]
                if winner and winner.get("timeSeconds"):
                    ck = (race.get("track"), race.get("surface"),
                          race.get("distance"), race.get("condition"))
                    self.std_cond.setdefault(ck, []).append(winner["timeSeconds"])
                    ak = (race.get("track"), race.get("surface"),
                          race.get("distance"))
                    self.std_all.setdefault(ak, []).append(winner["timeSeconds"])
                for f in fins:
                    self.appearances.setdefault(f.get("name"), []).append(
                        (dstr, racekey, f.get("finish"), len(fins)))
        # (馬名, racekey) -> 次走の (着順, 頭数)。次走は対象日より前のみ。
        self.next_start: dict = {}
        for nm, apps in self.appearances.items():
            apps_sorted = sorted(apps, key=lambda x: x[0])
            for i, (dstr, rkey, _fin, _n) in enumerate(apps_sorted):
                nxt = next((a for a in apps_sorted[i + 1:] if a[0] > dstr), None)
                if nxt:
                    self.next_start[(nm, rkey)] = (nxt[2], nxt[3])

    def std_for(self, track, surface, distance, condition):
        """(標準勝ち時計, サンプル数, 種別)。計算不能なら (None, n, None)。"""
        if condition:
            lst = self.std_cond.get((track, surface, distance, condition), [])
            if len(lst) >= STD_MIN_SAMPLE:
                return mean(lst), len(lst), "同馬場状態"
        lst = self.std_all.get((track, surface, distance), [])
        if len(lst) >= STD_MIN_SAMPLE:
            return mean(lst), len(lst), "全馬場状態（同馬場状態のサンプル不足または馬場状態不明）"
        return None, len(lst), None

    def race_quality(self, horse_name: str, run: dict):
        """過去走と同レース他馬の次走成績。run は pack の recentRaces 形式
        (date/track/raceNumber を持つ)。"""
        rkey = f"{run.get('date')}|{run.get('track')}|{run.get('raceNumber')}"
        others = self.race_fields.get(rkey)
        if not others:
            return None
        nxts = [self.next_start[(o, rkey)] for o in others
                if o != horse_name and (o, rkey) in self.next_start]
        if not nxts:
            return None
        return {"集計頭数": len(nxts),
                "次走3着内率": round(sum(1 for fin, _ in nxts if fin and fin <= 3) / len(nxts), 2),
                "次走平均着順率": round(mean(fin / fld for fin, fld in nxts if fin), 2)}

    def today_time_trend(self, track: str, race_number: int) -> dict:
        """当日の先行レースの勝ち時計と標準との差 (trial の
        todayTimeTrend と同じ)。対象日の結果がアーカイブに無い
        (朝の生成時) なら 判定不能。"""
        earlier = [r for r in self.target_races
                   if r.get("track") == track
                   and (r.get("raceNumber") or 99) < race_number]
        diffs = []
        for r in earlier:
            winner = next((f for f in r.get("finishers") or []
                           if f.get("finish") == 1), None)
            if not winner or not winner.get("timeSeconds"):
                continue
            avg, _n, _k = self.std_for(r.get("track"), r.get("surface"),
                                       r.get("distance"), r.get("condition"))
            if avg is not None:
                diffs.append(winner["timeSeconds"] - avg)
        if diffs:
            avg = round(mean(diffs), 2)
            trend = "速い" if avg <= -0.5 else ("力の要る" if avg >= 0.5 else "普通")
            return {"対象レース数": len(earlier), "比較可能レース数": len(diffs),
                    "勝ち時計の標準差_平均秒": avg, "傾向": trend}
        return {"対象レース数": len(earlier), "比較可能レース数": 0,
                "勝ち時計の標準差_平均秒": None, "傾向": "判定不能"}


def build_materials(date: str, packs_dir: Path, archive_dir: Path,
                    researched_dir: Path | None, config_path: Path | None) -> dict:
    # The scope's 厳選 judgment reads the new-format model file
    # (2026-12-21); it sits next to the researched dir.
    model_dir = researched_dir.parent / "original_model" if researched_dir else None
    # The previous generation's scope (same date) pins its 厳選
    # entries: regeneration may only add picks, never drop one
    # (2026-12-26, see arvexq_original_scope._pin_previous_seisen).
    previous = None
    if researched_dir:
        previous = _load_json(
            researched_dir.parent / "original_scope" / f"{date}.json")
    scope = scopemod.classify_day(date, packs_dir, researched_dir, config_path,
                                  model_dir, previous)
    target = _date.fromisoformat(date)
    archive = Archive(archive_dir, target)
    out_races: dict = {}
    for rid, info in scope["races"].items():
        if not info.get("inScope"):
            continue
        body = _load_json(packs_dir / "race" / f"{rid}.json") or {}
        detail = body.get("detail") if isinstance(body, dict) else None
        if not isinstance(detail, dict):
            continue
        horses = []
        for h in sorted(detail.get("horses") or [],
                        key=lambda x: x.get("horseNumber") or 0):
            if not isinstance(h, dict) or h.get("scratched"):
                continue
            runs = []
            past = [r for r in h.get("recentRaces") or [] if isinstance(r, dict)]
            past.sort(key=lambda r: str(r.get("date") or ""), reverse=True)
            for i, r in enumerate(past[:5]):
                avg, cnt, kind = archive.std_for(
                    r.get("track"), _norm_surface(r.get("surface")),
                    r.get("distance"), r.get("condition"))
                diff = (round(r["timeSeconds"] - avg, 1)
                        if avg is not None and r.get("timeSeconds") else None)
                runs.append({
                    "日付": r.get("date"), "場": r.get("track"),
                    "種別": r.get("surface"), "距離": r.get("distance"),
                    "レース名": r.get("title"), "馬場状態": r.get("condition"),
                    "着順": r.get("finish"), "頭数": r.get("fieldSize"),
                    "走破タイム": r.get("timeSeconds"),
                    "勝ち馬との着差秒": r.get("marginSeconds"),
                    "上がり3F": r.get("last3FSeconds"),
                    "標準勝ち時計との差秒": diff,
                    "標準勝ち時計_サンプル数": cnt,
                    "標準勝ち時計_種別": kind,
                    "レースの質_他馬次走成績": archive.race_quality(
                        str(h.get("name") or ""), r),
                    # pack の過去走は増減を持たないので、前走の
                    # 馬体重との差で出す (trial の増減と同じ意味)。
                    "馬体重増減": (
                        r.get("bodyWeightChange")
                        if r.get("bodyWeightChange") is not None
                        else (r["bodyWeight"] - past[i + 1]["bodyWeight"]
                              if i + 1 < len(past)
                              and r.get("bodyWeight") is not None
                              and past[i + 1].get("bodyWeight") is not None
                              else None)),
                })
            horses.append({
                "horseNumber": h.get("horseNumber"), "name": h.get("name"),
                "馬体重": h.get("bodyWeight"),
                "馬体重増減": h.get("bodyWeightChange"),
                "近5走": runs,
            })
        out_races[rid] = {
            "categories": info["categories"],
            "todayTimeTrend": archive.today_time_trend(
                str(detail.get("track") or ""),
                int(detail.get("raceNumber") or 0)),
            "packTrackSpeed": detail.get("trackSpeed"),
            "horses": horses,
        }
    return {"date": date, "version": MATERIALS_VERSION,
            "scopeVersion": scope["version"], "races": out_races}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--packs", default="arvexq/ui/static/api-static")
    ap.add_argument("--archive", default="rewrite/data/research/results")
    ap.add_argument("--researched", default="rewrite/data/original_researched")
    ap.add_argument("--config", default="rewrite/data/original_scope/config.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    materials = build_materials(args.date, Path(args.packs), Path(args.archive),
                                Path(args.researched), Path(args.config))
    out = Path(args.out) if args.out else Path(
        "rewrite/data/original_materials") / f"{args.date}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(materials, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print("ORIGINAL_MATERIALS", args.date, "races", len(materials["races"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
