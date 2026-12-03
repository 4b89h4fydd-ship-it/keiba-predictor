"""Build the daily jushoshiki (multi-race win) data files for the app.

Reads the day's static race packs (arvexq/ui/static/api-static/race/
<raceId>.json) and writes the two home-screen data files:

  arvexq/ui/static/api-static/win5/<date>.json
  arvexq/ui/static/api-static/triple-umantan/<date>.json

Each output race carries a candidate pool: every runner that has a
forecast win probability (detail.unifiedForecast.diagnosis), joined
to its name from detail.raceCardView / detail.horses, sorted by win
probability descending.  The pool is all this script produces on its
own -- the horses actually shown in the app are the curated
"selected" entries, which a separate review step supplies through
--selected (see below).  This script never invents probabilities,
never guesses the target races, and never writes selection reasons.

Target races are always passed explicitly (the JRA / NAR published
designations); there is deliberately no auto-detection:

  python3 scripts/arvexq_build_jushoshiki.py --date 2026-11-29 \
      --win5 jra-2026-11-29-東京-10,jra-2026-11-29-京都-10,\
jra-2026-11-29-東京-11,jra-2026-11-29-京都-11,jra-2026-11-29-東京-12 \
      --selected selected-2026-11-29.json

  python3 scripts/arvexq_build_jushoshiki.py --date 2026-12-01 \
      --triple-venue 大井 \
      --triple nar-2026-12-01-大井-10,nar-2026-12-01-大井-11,nar-2026-12-01-大井-12

The --selected file is a JSON object keyed by race id, written by
the review step.  WIN5 entries are {"number": n, "reason": "..."}
in confidence order; triple-umantan entries are {"first": n,
"second": m, "reason": "..."}.  The script validates the numbers
against the pool and fills in the name and probability (win
probability for WIN5, the Harville exacta probability for
triple-umantan) from the pool, so the displayed figures always
match the forecast.  Without --selected, races carry an empty
"selected" list.

Each WIN5 race also carries a "honsen" entry: a plain copy of the
candidate pool's top win-probability runner (number, name, win
probability).  The app shows the five honsen runners as the main
line at the top of the WIN5 screen, above the curated "selected"
entries.  It is never a new figure -- just the pool's first entry
under its own key, so a rebuild keeps it next to the pool it was
taken from.

WIN5 "honsen" and "selected" entries also carry the runner's
forecast mark ("mark": one of ◎○▲△☆) when the pack's
predictionMarks give it one.  The marks are joined by horse name
through the pack's own name table (never re-derived here), and
the app shows the mark beside the name on the WIN5 list.  A
runner without a mark gets no "mark" key.  Triple-umantan
entries are exacta pairs and carry no marks.

What the review step looks for: horses whose win probability is
low but that can plausibly win (for triple-umantan, exacta pairs
that can plausibly finish 1st-2nd) -- this screen is not a list
of favourites.  Reasons must weigh the jockey as well as the
horse: why this jockey is riding this horse at this venue today
(travelled for the mount; a visiting rider who chose this
horse), the horse-and-jockey combination's record together, the
jockey's record at the course or in big races, and what a rider
change means (a substitute for the regular jockey, or a booking
the stable made to win).

The WIN5 file also carries a "plan": the bet plan itself, computed
here from the candidate pools (model win probabilities only, no
market figures) -- each leg starts from its most likely winner,
then horses are added where the model hit chance rises most per
extra point, within WIN5_POINT_CAP points.  The app and the X post
both render this plan as published; neither rebuilds its own (the
app used to rebuild it from live odds, so the screen and the post
could disagree -- 2026-12-03, user order).  Each pick carries the
reason it was picked: the review step's reason when the runner is
one of the race's "selected" entries, otherwise a plain statement
of its published win probability and its rank in the pool.  No
figure is invented here either.

Either product may be omitted; only the requested files are written.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

VERSION = "arvexq-jushoshiki-v1"
WIN5_POINT_CAP = 50
TRIPLE_VENUES = ("大井", "川崎", "船橋", "浦和", "門別")
MARK_SYMBOLS = ("◎", "○", "▲", "△", "☆")

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PACKS_DIR = ROOT / "arvexq" / "ui" / "static" / "api-static" / "race"
DEFAULT_OUT_DIR = ROOT / "arvexq" / "ui" / "static" / "api-static"


def _fail(message: str) -> SystemExit:
    return SystemExit(f"arvexq_build_jushoshiki: {message}")


def _split_ids(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def _load_pack(packs_dir: Path, race_id: str) -> dict:
    path = packs_dir / f"{race_id}.json"
    if not path.is_file():
        raise _fail(f"race pack not found: {path}")
    try:
        pack = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise _fail(f"race pack unreadable: {path}: {exc}")
    detail = pack.get("detail") if isinstance(pack, dict) else None
    if not isinstance(detail, dict):
        raise _fail(f"race pack has no detail object: {path}")
    return detail


def _marks_by_name(detail: dict, race_id: str, names: dict[int, str]) -> dict[str, str]:
    """Forecast marks keyed by horse name, from the pack's
    predictionMarks joined through the pack's own name table.
    A mark whose number has no name (or whose symbol is not one
    of the five forecast marks) fails, like any other runner
    this script cannot resolve -- it never guesses."""
    marks: dict[str, str] = {}
    for row in detail.get("predictionMarks") or []:
        if not isinstance(row, dict):
            continue
        try:
            number = int(row.get("horseNumber"))
        except (TypeError, ValueError):
            continue
        symbol = str(row.get("mark") or "")
        if not symbol:
            continue
        if symbol not in MARK_SYMBOLS:
            raise _fail(f"{race_id}: unknown prediction mark {symbol!r}")
        name = names.get(number)
        if not name:
            raise _fail(f"{race_id}: no name for marked horse {number}; refusing to guess")
        marks[name] = symbol
    return marks


def _race_entry(detail: dict, race_id: str, date: str, kind: str) -> tuple[dict, dict]:
    if f"-{date}-" not in race_id:
        raise _fail(f"race id {race_id} does not belong to {date}")
    # Names and scratch flags: raceCardView is authoritative when the
    # pack carries it; detail.horses is the fallback (raceCardView is
    # empty in some packs).  A horse scratched in either source is out.
    names: dict[int, str] = {}
    scratched: set[int] = set()
    for row in detail.get("raceCardView") or []:
        if not isinstance(row, dict):
            continue
        try:
            number = int(row.get("number"))
        except (TypeError, ValueError):
            continue
        if row.get("name"):
            names[number] = str(row["name"])
        if row.get("scratched"):
            scratched.add(number)
    for horse in detail.get("horses") or []:
        if not isinstance(horse, dict):
            continue
        try:
            number = int(horse.get("horseNumber"))
        except (TypeError, ValueError):
            continue
        if horse.get("name"):
            names.setdefault(number, str(horse["name"]))
        if horse.get("scratched"):
            scratched.add(number)

    forecast = detail.get("unifiedForecast") or {}
    horses = []
    for diag in forecast.get("diagnosis") or []:
        if not isinstance(diag, dict):
            continue
        try:
            number = int(diag.get("horseNumber"))
        except (TypeError, ValueError):
            continue
        prob = diag.get("winProbability")
        if not isinstance(prob, (int, float)) or isinstance(prob, bool):
            continue
        if number in scratched:
            continue
        name = names.get(number)
        if not name:
            raise _fail(f"{race_id}: no name for horse {number}; refusing to guess")
        horses.append(
            {"number": number, "name": name, "winProbability": round(float(prob), 6)}
        )
    if len(horses) < 2:
        raise _fail(f"{race_id}: only {len(horses)} runners with win probabilities")
    horses.sort(key=lambda h: (-h["winProbability"], h["number"]))
    marks_by_name = _marks_by_name(detail, race_id, names) if kind == "win5" else {}
    entry = {
        "raceId": str(detail.get("id") or race_id),
        "track": str(detail.get("track") or ""),
        "raceNumber": detail.get("raceNumber"),
        "title": str(detail.get("title") or ""),
        "startTime": str(detail.get("startTime") or detail.get("scheduledStartTime") or ""),
        "candidates": horses,
    }
    if kind == "win5":
        top = horses[0]
        honsen = {"number": top["number"], "name": top["name"]}
        mark = marks_by_name.get(top["name"])
        if mark:
            honsen["mark"] = mark
        honsen["winProbability"] = top["winProbability"]
        entry["honsen"] = honsen
    entry["selected"] = []
    return entry, marks_by_name


def _apply_selected(
    races: list[dict], selected_map: dict, kind: str, marks_by_id: dict | None = None
) -> set:
    """Merge review-step selections into the built races.

    Only the numbers and the reason come from the review step; names
    and probabilities are filled from the candidate pool so the app
    always shows the forecast's own figures.  WIN5 entries also get
    the runner's forecast mark from marks_by_id (keyed by race id,
    then horse name) when it carries one.  Entries for races of
    the other product are skipped here; the caller verifies at the
    end that every entry was consumed by some product.
    """
    by_id = {race["raceId"]: race for race in races}
    consumed = set()
    for race_id, entries in selected_map.items():
        race = by_id.get(race_id)
        if race is None:
            continue
        consumed.add(race_id)
        if not isinstance(entries, list) or not entries:
            raise _fail(f"--selected for {race_id} must be a non-empty list")
        pool = {h["number"]: h for h in race["candidates"]}
        merged = []
        for entry in entries:
            if not isinstance(entry, dict) or not str(entry.get("reason") or "").strip():
                raise _fail(f"--selected entry for {race_id} lacks a reason: {entry!r}")
            reason = str(entry["reason"])
            if kind == "win5":
                number = entry.get("number")
                horse = pool.get(number)
                if horse is None:
                    raise _fail(f"--selected horse {number} is not in the pool for {race_id}")
                picked = {"number": horse["number"], "name": horse["name"]}
                mark = (marks_by_id or {}).get(race_id, {}).get(horse["name"])
                if mark:
                    picked["mark"] = mark
                picked["winProb"] = horse["winProbability"]
                picked["reason"] = reason
                merged.append(picked)
            else:
                first = pool.get(entry.get("first"))
                second = pool.get(entry.get("second"))
                if first is None or second is None:
                    raise _fail(f"--selected exacta {entry!r} is not in the pool for {race_id}")
                if first["number"] == second["number"]:
                    raise _fail(f"--selected exacta for {race_id} has first == second")
                denom = 1.0 - first["winProbability"]
                if denom <= 0:
                    raise _fail(f"--selected exacta for {race_id} cannot be priced (p_first >= 1)")
                merged.append(
                    {
                        "firstNumber": first["number"],
                        "firstName": first["name"],
                        "secondNumber": second["number"],
                        "secondName": second["name"],
                        # discounted Harville, 2nd ∝ p^0.75 (2026-12-02)
                        "prob": round(first["winProbability"] * second["winProbability"] ** 0.75
                                      / max(sum((c.get("winProbability") or 0) ** 0.75
                                                for c in race.get("candidates") or []
                                                if c.get("number") != first["number"]), 1e-12), 6),
                        "reason": reason,
                    }
                )
        race["selected"] = merged
    return consumed


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _win5_plan(races: list[dict], marks_by_id: dict) -> dict:
    """The published WIN5 bet plan, from the candidate pools only.

    Each leg starts from its most likely winner; horses are then
    added one at a time where the model hit chance rises most per
    extra point, among runners with win probability >= 5%, while
    the combination total stays within WIN5_POINT_CAP points
    (50 points = 5,000 yen at 100 yen a point).  This is the one
    plan: the app and the X post render it as written here.
    """
    legs = []
    for race in races:
        pool = [
            {"number": int(c["number"]), "name": str(c.get("name") or ""),
             "p": float(c.get("winProbability") or 0)}
            for c in race.get("candidates") or []
        ]
        pool = [x for x in pool if x["p"] > 0]
        pool.sort(key=lambda x: (-x["p"], x["number"]))
        start = pool[0] if pool else None
        rest = [x for x in pool if x is not start and x["p"] >= 0.05]
        legs.append({"race": race, "pool": pool,
                     "chosen": [start] if start else [], "rest": rest})

    def points() -> int:
        n = 1
        for leg in legs:
            n *= max(1, len(leg["chosen"]))
        return n

    def sump(arr: list[dict]) -> float:
        return sum(x["p"] for x in arr)

    while True:
        best = None
        best_ratio = 0.0
        for leg in legs:
            if not leg["rest"]:
                continue
            k = len(leg["chosen"])
            if points() / k * (k + 1) > WIN5_POINT_CAP:
                continue
            a = sump(leg["chosen"])
            b = a + leg["rest"][0]["p"]
            if not a > 0:
                continue
            ratio = math.log(b / a) / math.log((k + 1) / k)
            if ratio > best_ratio:
                best_ratio, best = ratio, leg
        if best is None:
            break
        best["chosen"].append(best["rest"].pop(0))

    out_legs = []
    for leg in legs:
        race = leg["race"]
        rank = {x["number"]: i + 1 for i, x in enumerate(leg["pool"])}
        selected_reasons = {
            int(s["number"]): str(s["reason"])
            for s in race.get("selected") or []
            if isinstance(s, dict) and s.get("number") is not None and s.get("reason")
        }
        marks_by_name = marks_by_id.get(race["raceId"], {})
        picks = []
        for x in leg["chosen"]:
            r = rank[x["number"]]
            reason = selected_reasons.get(x["number"])
            if not reason:
                if r == 1:
                    reason = f"勝率推定{_pct(x['p'])}で、このレースの1番手。"
                else:
                    reason = f"勝率推定{_pct(x['p'])}で、このレースの{r}番手の評価。"
            pick = {
                "number": x["number"],
                "name": x["name"],
                "winProbability": x["p"],
                "rank": r,
            }
            mark = marks_by_name.get(x["name"])
            if mark:
                pick["mark"] = mark
            pick["reason"] = reason
            picks.append(pick)
        out_legs.append({"raceId": race["raceId"], "picks": picks})
    return {"points": points(), "legs": out_legs}


def _build(
    date: str, race_ids: list[str], packs_dir: Path, kind: str
) -> tuple[list[dict], dict]:
    races: list[dict] = []
    marks_by_id: dict = {}
    for rid in race_ids:
        entry, marks_by_name = _race_entry(_load_pack(packs_dir, rid), rid, date, kind)
        races.append(entry)
        marks_by_id[entry["raceId"]] = marks_by_name
    return races, marks_by_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, help="target date, YYYY-MM-DD")
    parser.add_argument("--win5", default="", help="comma-separated 5 JRA race ids")
    parser.add_argument("--triple-venue", default="", help="triple-umantan venue")
    parser.add_argument("--triple", default="", help="comma-separated 3 NAR race ids")
    parser.add_argument("--packs-dir", type=Path, default=DEFAULT_PACKS_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument(
        "--selected",
        type=Path,
        default=None,
        help="review-step selections JSON, keyed by race id (numbers + reasons only)",
    )
    args = parser.parse_args(argv)

    selected_map: dict = {}
    if args.selected is not None:
        try:
            selected_map = json.loads(args.selected.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise _fail(f"--selected file unreadable: {args.selected}: {exc}")
        if not isinstance(selected_map, dict):
            raise _fail("--selected file must be a JSON object keyed by race id")

    date = args.date
    consumed_selected: set = set()
    win5_ids = _split_ids(args.win5)
    triple_ids = _split_ids(args.triple)
    if not win5_ids and not triple_ids:
        raise _fail("nothing to build: pass --win5 and/or --triple")

    if win5_ids:
        if len(win5_ids) != 5:
            raise _fail(f"WIN5 needs exactly 5 race ids, got {len(win5_ids)}")
        if any(not rid.startswith("jra-") for rid in win5_ids):
            raise _fail("WIN5 race ids must all be JRA (jra-...)")
        races, marks_by_id = _build(date, win5_ids, args.packs_dir, "win5")
        consumed_selected |= _apply_selected(races, selected_map, "win5", marks_by_id)
        out = {
            "version": VERSION,
            "kind": "win5",
            "date": date,
            "races": races,
            "plan": _win5_plan(races, marks_by_id),
        }
        target = args.out_dir / "win5" / f"{date}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"win5: wrote {target} ({len(races)} races)")

    if triple_ids or args.triple_venue:
        if not triple_ids or not args.triple_venue:
            raise _fail("--triple and --triple-venue must be given together")
        if args.triple_venue not in TRIPLE_VENUES:
            raise _fail(
                f"triple-umantan venue must be one of {TRIPLE_VENUES}, got {args.triple_venue}"
            )
        if len(triple_ids) != 3:
            raise _fail(f"triple-umantan needs exactly 3 race ids, got {len(triple_ids)}")
        if any(not rid.startswith("nar-") for rid in triple_ids):
            raise _fail("triple-umantan race ids must all be NAR (nar-...)")
        races, _marks = _build(date, triple_ids, args.packs_dir, "triple-umantan")
        consumed_selected |= _apply_selected(races, selected_map, "triple-umantan")
        out = {
            "version": VERSION,
            "kind": "triple-umantan",
            "date": date,
            "venue": args.triple_venue,
            "races": races,
        }
        target = args.out_dir / "triple-umantan" / f"{date}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"triple-umantan: wrote {target} ({len(races)} races at {args.triple_venue})")

    leftover = sorted(set(selected_map) - consumed_selected)
    if leftover:
        raise _fail(f"--selected entries were not consumed by any built race: {leftover}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
