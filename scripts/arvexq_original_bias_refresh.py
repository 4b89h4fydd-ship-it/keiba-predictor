#!/usr/bin/env python3
"""Intraday bias refresh for the day's original (オリジナル).

The morning generation (scripts/arvexq_netkeiba_original.py)
computes each race's bias call — procedure step 3: today's
finished races at the same course first, history behind them —
from whatever results the packs carried at generation time.
The generation is gated to once per date and on 2026-12-12 it
ran at 11:27, so an afternoon race's bias could only ever see
the day's first two or three races: the measured same-day bias
never reached the races it matters for.

This pass closes that gap WITHOUT touching the reading itself.
For every race that has not started yet it recomputes ONLY the
bias block — the identical step-3 computation the generator
performs (arvexq_four_pillar._today_bias over the current pack
details, folded over arvexq_four_pillar._history_bias) — and,
when the call changed, writes the new bias into
rewrite/data/original_researched/<date>.json and grafts the
updated blocks onto the published packs (the existing
arvexq_attach_original_packs path).  Marks, horses, reasons,
probabilities, the ticket plan and the scope are never touched:
the bias is the original's course read, not a mark input here,
and a race that has already started or finished keeps the bias
it was published with, so no call is ever rewritten after the
fact and no later result can leak into an earlier race.

Safety shape (same as the generator's own _today_bias): the
today call needs at least two resulted races at the same track
and surface and at least six top-3 finishers before it says
anything; below that the history call stands.  A race whose
stored bias is empty (the generator's evaluation returned
nothing, e.g. a debut field) is left alone.  Fail-soft
throughout: any problem leaves the files untouched.

    python scripts/arvexq_original_bias_refresh.py [--date YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arvexq_four_pillar as fp  # noqa: E402

JST = timezone(timedelta(hours=9))
ROOT = HERE.parent


def _start_dt(detail: dict, date: str):
    """The race's scheduled start as an aware datetime, or None."""
    raw = str(detail.get("startTime") or "").strip()
    try:
        hh, mm = (int(x) for x in raw.split(":")[:2])
        d = datetime.strptime(date, "%Y-%m-%d").date()
        return datetime.combine(d, time(hh, mm), tzinfo=JST)
    except Exception:
        return None


def _has_result(detail: dict) -> bool:
    res = detail.get("result") or {}
    return any(isinstance(f, dict) and f.get("finish") is not None
               for f in (res.get("finishers") or []))


def _step3_bias(detail: dict, agg, today_bias) -> dict:
    """Procedure step 3 exactly as evaluate_detail computes it:
    history first, today's measured call on top where it fires."""
    hist = fp._history_bias(agg, detail.get("track"),
                            detail.get("surface"),
                            fp._dist_band(detail.get("distance")))
    bias = {"frontBack": hist["frontBack"], "frontBackSource": "history",
            "innerOuter": hist["innerOuter"], "innerOuterSource": "history",
            "todayRaces": 0}
    if today_bias:
        bias["todayRaces"] = today_bias.get("races", 0)
        if today_bias.get("frontBack"):
            bias["frontBack"] = today_bias["frontBack"]
            bias["frontBackSource"] = "today"
        if today_bias.get("innerOuter"):
            bias["innerOuter"] = today_bias["innerOuter"]
            bias["innerOuterSource"] = "today"
    return bias


def _load_details(out_dir: Path, date: str) -> dict:
    details = {}
    race_dir = out_dir / "race"
    if not race_dir.is_dir():
        return details
    for f in sorted(race_dir.glob(f"*-{date}-*.json")):
        try:
            pack = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        det = pack.get("detail") if isinstance(pack, dict) else None
        if isinstance(det, dict) and det.get("id"):
            details[str(det["id"])] = det
    return details


def refresh_day(date: str, root: Path = ROOT, now: datetime = None,
                graft: bool = True) -> dict:
    """Recompute the bias of every not-yet-started race of the
    date from the results the packs carry now.  Returns counts."""
    report = {"date": date, "races": 0, "updated": 0, "started": 0,
              "resulted": 0, "noBias": 0, "missing": 0}
    now = now or datetime.now(JST)
    res_path = root / "rewrite" / "data" / "original_researched" \
        / f"{date}.json"
    if not res_path.is_file():
        print("ORIGINAL_BIAS_REFRESH", date, "no researched file")
        return report
    try:
        body = json.loads(res_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print("ORIGINAL_BIAS_REFRESH_WARN", date, repr(exc))
        return report
    races = body.get("races") if isinstance(body, dict) else None
    if not isinstance(races, dict) or not races:
        return report
    out_dir = root / "arvexq" / "ui" / "static" / "api-static"
    details = _load_details(out_dir, date)
    results_dir = fp._results_dir(out_dir)
    agg = fp._load_aggregates(results_dir, date) if results_dir else None
    stamp = now.isoformat(timespec="seconds")
    changed = []
    for rid, block in races.items():
        if not isinstance(block, dict):
            continue
        report["races"] += 1
        stored = block.get("bias")
        if not (isinstance(stored, dict) and stored):
            report["noBias"] += 1
            continue
        detail = details.get(str(rid))
        if detail is None:
            report["missing"] += 1
            continue
        if _has_result(detail):
            report["resulted"] += 1
            continue
        start = _start_dt(detail, date)
        if start is None or start <= now:
            report["started"] += 1
            continue
        try:
            tb = fp._today_bias(details, detail.get("track"),
                                detail.get("surface"), str(rid))
            new_bias = _step3_bias(detail, agg, tb)
        except Exception as exc:  # one race never blocks the pass
            print("ORIGINAL_BIAS_REFRESH_WARN", rid, repr(exc))
            continue
        # Only the five step-3 keys are this pass's to rewrite.
        # A researched block's bias carries the reading's own
        # fields on top of them (the diagnosis notes, and the
        # bias-reread lane's stamp at bias.reread): those belong
        # to the reading, and replacing the whole bias object
        # would strip the stamp the publish lane's singles gate
        # waits for before composing a researched single
        # (2026-12-26, the Hanshin Cup ordering fix). Compare and
        # merge on the owned keys only, so a block whose step-3
        # call did not change is left untouched as before.
        owned = ("frontBack", "frontBackSource", "innerOuter",
                 "innerOuterSource", "todayRaces")
        if any(stored.get(k) != new_bias.get(k) for k in owned):
            merged = {k: v for k, v in stored.items() if k not in owned}
            merged.update(new_bias)
            block["bias"] = merged
            block["biasRefreshedAt"] = stamp
            changed.append(str(rid))
            report["updated"] += 1
    if changed:
        res_path.write_text(json.dumps(body, ensure_ascii=False,
                                       indent=1), encoding="utf-8")
        if graft:
            try:
                import arvexq_attach_original_packs as graft_mod
                graft_mod.run(date, out_dir)
            except Exception as exc:  # grafting never blocks
                print("ORIGINAL_BIAS_REFRESH_GRAFT_WARN", repr(exc))
    print("ORIGINAL_BIAS_REFRESH", date,
          "races", report["races"], "updated", report["updated"],
          "started", report["started"], "resulted", report["resulted"],
          "noBias", report["noBias"], "missing", report["missing"],
          "changed", ",".join(changed) if changed else "-")
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="",
                    help="Race date (YYYY-MM-DD); empty = today JST")
    ap.add_argument("--no-graft", action="store_true",
                    help="Update the researched file only")
    a = ap.parse_args()
    date = a.date or datetime.now(JST).strftime("%Y-%m-%d")
    refresh_day(date, graft=not a.no_graft)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
