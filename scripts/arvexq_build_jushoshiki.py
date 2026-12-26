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
here from the candidate pools -- each leg starts from its most
likely winner, then horses are added where the hit chance rises
most per extra point, within the point cap.  The app and the X post
both render this plan as published; neither rebuilds its own (the
app used to rebuild it from live odds, so the screen and the post
could disagree -- 2026-12-03, user order).  Each pick carries the
reason it was picked: the review step's reason when the runner is
one of the race's "selected" entries, otherwise a plain statement
of the figure it was picked on and its rank.  No figure is invented
here either.

Bet-plan basis (2026-12-04 rework, user order): the engine's win
probabilities lose to the market in the user's own verification
(11/21--12/4), so both products' plans are now built on the market
-- each race's win odds in the pack, normalised to implied
probabilities with the takeout removed -- with the shared logic in
scripts/arvexq_jushoshiki_plan.py (exhaustive-search allocation
maximising the all-legs hit probability; two versions, 本線版 and
高配当版; hard caps:
WIN5 50 points at 100 yen, triple-umantan 100 points at 50 yen,
each 5,000 yen at most).  The candidate pool still carries the
engine's published win probability, and now also the pack's win
odds and the normalised market probability beside it.  A race
whose pack carries no usable odds falls back to the engine
probabilities for that race, and the plan records the fallback in
its "basis" -- the figures are never silently mixed.

Either product may be omitted; only the requested files are written.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arvexq_jushoshiki_plan as planmod

VERSION = "arvexq-jushoshiki-v1"
WIN5_POINT_CAP = planmod.WIN5_CAP_POINTS
TRIPLE_VENUES = ("大井", "川崎", "船橋", "浦和", "門別")
MARK_SYMBOLS = ("◎", "○", "▲", "△", "☆")

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PACKS_DIR = ROOT / "arvexq" / "ui" / "static" / "api-static" / "race"
LIVE_ODDS_DIR = ROOT / "arvexq" / "ui" / "static" / "api-static" / "live-odds"


def _overlay_live_odds(race_id, detail, win_odds, scratched):
    import datetime as _dt
    try:
        live = json.loads((LIVE_ODDS_DIR / f"{race_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return detail
    if not live.get("ok") or str(live.get("race_id") or "") != str(race_id):
        return detail
    try:
        live_at = _dt.datetime.fromisoformat(str(live.get("oddsUpdatedAt")).replace("Z", "+00:00"))
    except ValueError:
        return detail
    jst = _dt.timezone(_dt.timedelta(hours=9))
    stamp = str(detail.get("oddsUpdatedAt") or "")
    pack_at = None
    try:
        if len(stamp) >= 5 and stamp[2] == ":" and detail.get("date"):
            pack_at = _dt.datetime.fromisoformat(f"{detail['date']}T{stamp if len(stamp) == 8 else stamp + ':00'}+09:00")
        elif stamp:
            pack_at = _dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        pack_at = None
    if pack_at is not None and pack_at >= live_at:
        return detail
    used = 0
    seen: set[int] = set()
    for o in live.get("odds") or []:
        try:
            n = int(o.get("horse_no"))
        except (TypeError, ValueError):
            continue
        seen.add(n)
        if o.get("scratched"):
            scratched.add(n)
            win_odds.pop(n, None)
            used += 1
            continue
        w = o.get("win_odds")
        if isinstance(w, (int, float)) and not isinstance(w, bool) and w > 1.0:
            win_odds[n] = float(w)
            used += 1
    if used:
        # The official feed lists only horses still running; a pack
        # runner missing from a newer live file was scratched or
        # excluded after the pack was built, so it is out as well.
        for n in list(win_odds):
            if n not in seen:
                scratched.add(n)
                win_odds.pop(n, None)
    if not used:
        return detail
    detail = dict(detail)
    detail["oddsUpdatedAt"] = live_at.astimezone(jst).strftime("%H:%M:%S")
    detail["oddsSource"] = "公式オッズ（直近）"
    return detail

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


def _fallback_diagnosis(race_id: str, win_odds: dict, scratched: set) -> list:
    date = race_id[4:14]
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "rewrite", "data", "original_researched", f"{date}.json")
    try:
        with open(path, encoding="utf-8") as f:
            block = (json.load(f).get("races") or {}).get(race_id) or {}
        rows = [{"horseNumber": h["horseNumber"], "winProbability": h["probability"]}
                for h in block.get("horses") or []
                if isinstance(h, dict) and isinstance(h.get("probability"), (int, float))]
        if len(rows) >= 2:
            print(f"arvexq_build_jushoshiki: {race_id}: no unified forecast; using the original engine")
            return rows
    except (OSError, ValueError):
        pass
    live = {n: o for n, o in win_odds.items() if n not in scratched}
    if len(live) >= 2:
        inv = {n: 1.0 / o for n, o in live.items()}
        tot = sum(inv.values())
        print(f"arvexq_build_jushoshiki: {race_id}: no unified forecast; using the win odds")
        return [{"horseNumber": n, "winProbability": v / tot} for n, v in inv.items()]
    return []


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


def _identity_maps(detail: dict) -> dict[str, dict[int, str]]:
    """Per-source {horse number: name} maps for every roster-shaped
    reading the pack carries: the race card view, the horse list,
    the odds view and the unified forecast's own roster.  These are
    independent readings of the same racecard, so wherever two of
    them carry the same number they must name the same horse."""
    maps: dict[str, dict[int, str]] = {}

    def collect(label: str, rows, num_key: str) -> None:
        out: dict[int, str] = {}
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            try:
                number = int(row.get(num_key))
            except (TypeError, ValueError):
                continue
            name = str(row.get("name") or "")
            if not name:
                continue
            if number in out and out[number] != name:
                raise _fail(
                    f"identity check: {label} carries number {number} "
                    f"as both {out[number]!r} and {name!r}")
            out[number] = name
        if out:
            maps[label] = out

    collect("raceCardView", detail.get("raceCardView"), "number")
    collect("horses", detail.get("horses"), "horseNumber")
    collect("oddsView", detail.get("oddsView"), "number")
    forecast = detail.get("unifiedForecast") or {}
    collect("unifiedForecast.roster", forecast.get("roster"), "horseNumber")
    return maps


def _check_identity_agreement(race_id: str, detail: dict) -> None:
    """Refuse to build from a pack whose own readings disagree on
    which horse carries which number (2026-12-13 WIN5 incident,
    second half): the early packs' roster was a differently ordered
    reading, so joining name (card), odds (horse list) and
    probability (forecast) by number alone silently attached one
    horse's figures to another horse's name -- every number stayed
    inside the field, so the field-size guard could not see it.
    The joins in _race_entry are by number across these readings,
    so any disagreement -- the same number naming different horses
    in two readings, or the same name under two numbers -- fails
    the build and the lane keeps the previous file instead of
    publishing wrong bets."""
    maps = _identity_maps(detail)
    by_number: dict[int, dict[str, str]] = {}
    by_name: dict[str, dict[str, int]] = {}
    for label, m in maps.items():
        for number, name in m.items():
            by_number.setdefault(number, {})[label] = name
            by_name.setdefault(name, {})[label] = number
    for number, named in sorted(by_number.items()):
        if len(set(named.values())) > 1:
            raise _fail(
                f"{race_id}: horse {number} is named differently "
                f"across the pack's readings {named}; refusing to build")
    for name, numbered in sorted(by_name.items()):
        if len(set(numbered.values())) > 1:
            raise _fail(
                f"{race_id}: {name} carries different numbers across "
                f"the pack's readings {numbered}; refusing to build")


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

    # Win odds per runner, from the pack's horse list (the odds the
    # pack itself publishes; oddsUpdatedAt in the pack says when
    # they were captured).
    win_odds: dict[int, float] = {}
    for horse in detail.get("horses") or []:
        if not isinstance(horse, dict):
            continue
        try:
            number = int(horse.get("horseNumber"))
        except (TypeError, ValueError):
            continue
        o = horse.get("winOdds")
        if isinstance(o, (int, float)) and not isinstance(o, bool) and o > 1.0:
            win_odds[number] = float(o)
    # Frame numbers (枠番) per runner, for the method candidate
    # display's frame-coloured chips (2026-12-26); the pack's
    # horse list is the only reading that carries them.
    frames: dict[int, int] = {}
    for horse in detail.get("horses") or []:
        if not isinstance(horse, dict):
            continue
        try:
            number = int(horse.get("horseNumber"))
        except (TypeError, ValueError):
            continue
        fr = horse.get("frameNumber")
        if isinstance(fr, int) and not isinstance(fr, bool) and 1 <= fr <= 8:
            frames[number] = fr
    # Latest odds (owner, 2026-12-10: "投稿に合わせて最新オッズを反映させよ"):
    # the odds job republishes the official odds under live-odds/
    # every few minutes; when that file is newer than the pack's
    # stamp its odds and scratches replace the pack's, and its time
    # becomes the plan's oddsUpdatedAt.  The odds job rebuilds the
    # triple until the formal post is due (then the file is frozen).
    detail = _overlay_live_odds(race_id, detail, win_odds, scratched)

    # Identity agreement (2026-12-13 WIN5 incident): the name, odds
    # and probability joined below come from different readings of
    # the pack (card / horse list / odds view / forecast roster);
    # if those readings disagree on a horse's number the join is
    # wrong even when every number is inside the field, so check
    # before anything is joined.
    _check_identity_agreement(race_id, detail)

    forecast = detail.get("unifiedForecast") or {}
    diagnosis = forecast.get("diagnosis") or []
    if not diagnosis:
        # 2026-12-12 (WIN5 not built: jra-2026-12-12-中山-11 had no
        # unified forecast): fall back to the original engine's
        # probabilities, then to the pack's win odds
        diagnosis = _fallback_diagnosis(race_id, win_odds, scratched)
    # Card sanity (2026-12-13 WIN5 incident): the early packs for
    # 2026-12-13 carried a roster whose numbering disagreed with
    # the pack's own field size (numbers up to 18 for a 16-horse
    # race, names joined from a differently ordered reading), and
    # the plans built from them pointed at the wrong horses.  A
    # horse number outside the field can never be a runner, so
    # refuse to build from such a pack -- the lane keeps the
    # previous file instead of publishing wrong bets.
    field_size = detail.get("fieldSize")
    if isinstance(field_size, int) and not isinstance(field_size, bool) \
            and field_size > 0:
        bad = sorted(
            n for n in set(names) | set(win_odds)
            if n < 1 or n > field_size
        )
        if bad:
            raise _fail(
                f"{race_id}: horse numbers {bad} are outside the "
                f"field of {field_size}; the pack's card is "
                f"inconsistent, refusing to build")
        if len(names) < field_size:
            print(f"arvexq_build_jushoshiki: {race_id}: card lists "
                  f"{len(names)} of {field_size} runners")
    horses = []
    for diag in diagnosis:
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
            # 2026-12-12: a forecast left over from a bigger entry list
            # (jra-2026-12-12-阪神-11 had 16 runners, the forecast a 17th):
            # a number outside the card is not a runner, so skip it
            if number not in names:
                print(f"arvexq_build_jushoshiki: {race_id}: horse {number} is not on the card; skipped")
                continue
            raise _fail(f"{race_id}: no name for horse {number}; refusing to guess")
        horses.append(
            {"number": number, "name": name, "winProbability": round(float(prob), 6)}
        )
    if len(horses) < 2:
        raise _fail(f"{race_id}: only {len(horses)} runners with win probabilities")
    horses.sort(key=lambda h: (-h["winProbability"], h["number"]))
    # Market probabilities for the runners that carry odds,
    # normalised over those runners (takeout removed).  A runner
    # without odds gets no marketProbability key.
    market = planmod.market_probabilities(
        {h["number"]: win_odds[h["number"]] for h in horses if h["number"] in win_odds}
    )
    for h in horses:
        if h["number"] in win_odds:
            h["winOdds"] = win_odds[h["number"]]
        if h["number"] in market:
            h["marketProbability"] = round(market[h["number"]], 6)
        if h["number"] in frames:
            h["frame"] = frames[h["number"]]
    marks_by_name = _marks_by_name(detail, race_id, names) if kind == "win5" else {}
    entry = {
        "raceId": str(detail.get("id") or race_id),
        "track": str(detail.get("track") or ""),
        "raceNumber": detail.get("raceNumber"),
        "title": str(detail.get("title") or ""),
        "startTime": str(detail.get("startTime") or detail.get("scheduledStartTime") or ""),
        "candidates": horses,
    }
    # Which odds the plan basis rests on (2026-12-04, user order):
    # generation runs before the closing odds exist, so the pack's
    # latest captured odds are used and their capture stamp is
    # carried into the file (and from there into the nightly
    # report) -- never silently presented as closing odds.
    for key in ("oddsUpdatedAt", "oddsSource", "oddsType"):
        if detail.get(key) not in (None, ""):
            entry[key] = detail[key]
    if kind == "win5":
        # The 本命 line follows the plan basis (2026-12-04): the
        # market's top runner when every runner carries a market
        # probability, otherwise the pool's engine top, as before.
        if len(market) == len(horses):
            top = max(horses, key=lambda h: (market[h["number"]], -h["number"]))
        else:
            top = horses[0]
        honsen = {"number": top["number"], "name": top["name"]}
        mark = marks_by_name.get(top["name"])
        if mark:
            honsen["mark"] = mark
        honsen["winProbability"] = top["winProbability"]
        if top.get("marketProbability") is not None:
            honsen["marketProbability"] = top["marketProbability"]
        entry["honsen"] = honsen
    entry["selected"] = []
    return entry, marks_by_name


def _leg_base_probs(race: dict, date: str | None) -> tuple[dict, str, list]:
    """One race's base probabilities for the plans, on the
    2026-12-04 basis: the normalised market probabilities when
    every candidate carries one, otherwise the engine's published
    win probabilities (recorded as an engine fallback -- the two
    are never mixed inside one race).  Validated corrections
    (late money, when a reference snapshot exists) are applied on
    top.  Returns (probabilities by number, basis, boosted
    numbers)."""
    cands = race.get("candidates") or []
    if cands and all(c.get("marketProbability") is not None for c in cands):
        base = {int(c["number"]): float(c["marketProbability"]) for c in cands}
        # No correction is applied (2026-12-04, user order): both
        # candidates (late money / layoff+weight) are still under
        # tracking and unjudged until 2026-12-20, so the plans are
        # odds-only.  The gated machinery lives in
        # arvexq_jushoshiki_plan.CORRECTION_REGISTRY.
        return base, "market", []
    base = {int(c["number"]): float(c.get("winProbability") or 0) for c in cands}
    return base, "engine-fallback", []


def _apply_selected(
    races: list[dict], selected_map: dict, kind: str, marks_by_id: dict | None = None,
    date: str | None = None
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
                # Exacta probability on the plan basis (2026-12-04):
                # the shared discounted-Harville formula over the
                # race's base probabilities (market, or the engine
                # fallback when the pack carries no full odds).
                base, _basis, _corr = _leg_base_probs(race, date)
                pair_probs = {(a, b): p for p, a, b in planmod.exacta_pairs(base)}
                p = pair_probs.get((first["number"], second["number"]))
                if p is None:
                    raise _fail(f"--selected exacta for {race_id} cannot be priced")
                merged.append(
                    {
                        "firstNumber": first["number"],
                        "firstName": first["name"],
                        "secondNumber": second["number"],
                        "secondName": second["name"],
                        "prob": round(p, 6),
                        "reason": reason,
                    }
                )
        race["selected"] = merged
    return consumed


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _plan_meta(plans_raw: dict, bases: list, boosted_by_race: list) -> dict:
    """Shared plan metadata: the probability basis (any leg on the
    engine fallback marks the whole plan) and the corrections that
    actually fired, per race."""
    basis = "market" if all(b == "market" for _, b, _ in bases) else "engine-fallback"
    corrections = [
        {"raceId": race_id, "numbers": boosted}
        for (race_id, _, _), boosted in zip(bases, boosted_by_race)
        if boosted
    ]
    meta = {"basis": basis}
    if corrections:
        meta["corrections"] = corrections
    return meta



# 2026-12-09 (owner: 合わせ技): the WIN5 and triple legs are chosen on an
# even blend of the original and the market — sqrt(p_original x p_market),
# renormalised.  On 504 settled races (11/19-12/08) this hit the most in
# every simulated size: triple 64pt 5.4% (original 3.8%, market 4.4%),
# WIN5 32pt 5.3% (2.3% / 4.8%).  The marks stay the original's own.
def _original_race_probs(date: str) -> dict:
    path = ROOT / "rewrite" / "data" / "original_researched" / f"{date}.json"
    try:
        blocks = json.loads(path.read_text(encoding="utf-8")).get("races") or {}
    except (OSError, ValueError):
        return {}
    out = {}
    for rid, blk in blocks.items():
        if isinstance(blk, dict) and blk.get("oddsUsed") is False:
            out[rid] = {int(h["horseNumber"]): float(h.get("probability") or 0)
                        for h in blk.get("horses") or []
                        if isinstance(h, dict) and h.get("horseNumber")}
    return out


#: The app's 勝率 mix (owner 2026-12-12: "アプリに揃えて", WIN5 and the
#: triple too). 地方: half and half, P ∝ sqrt(p_original / odds).
#: 中央: P ∝ p_original^w / odds, w = 0.4 two hours or more before the
#: race's own off, falling to 0 at the off (arvexq/ui/static/app.js
#: JRA_MORNING_WEIGHT / JRA_FADE_MINUTES). The plan is rebuilt until the
#: sale closes, so the closing plan uses the weights of that moment.
JRA_MORNING_WEIGHT, JRA_FADE_MINUTES = 0.4, 120.0


def rid_is_nar(race: dict | None) -> bool:
    return not str((race or {}).get("raceId") or "").startswith("jra-")


def _app_weight(race: dict | None) -> float:
    rid = str((race or {}).get("raceId") or "")
    if not rid.startswith("jra-"):
        return 0.5
    start = str((race or {}).get("startTime") or "")[:5]
    try:
        now = datetime.now(timezone(timedelta(hours=9)))
        off = now.replace(hour=int(start[:2]), minute=int(start[3:5]), second=0, microsecond=0)
        if rid[4:14] != now.strftime("%Y-%m-%d"):
            return JRA_MORNING_WEIGHT if rid[4:14] > now.strftime("%Y-%m-%d") else 0.0
        mins = (off - now).total_seconds() / 60
    except (ValueError, IndexError):
        return JRA_MORNING_WEIGHT
    return JRA_MORNING_WEIGHT * max(0.0, min(1.0, mins / JRA_FADE_MINUTES))


def _blend(market: dict, original: dict | None, race: dict | None = None) -> tuple[dict, bool]:
    """The app's mix over the leg's candidates (see _app_weight); the
    market alone when the original does not cover every candidate.
    (market is normalised 1/odds, so market x p^w matches the app's
    p^w / odds after normalising; 地方 w = 0.5 is sqrt(market x p).)"""
    if not original or any(original.get(n, 0) <= 0 for n in market) or \
            any(v <= 0 for v in market.values()):
        return market, False
    w = _app_weight(race)
    if rid_is_nar(race):
        raw = {n: (market[n] * original[n]) ** 0.5 for n in market}
    else:
        raw = {n: market[n] * original[n] ** w for n in market}
    tot = sum(raw.values())
    return {n: v / tot for n, v in raw.items()}, True

def _original_marks(date: str) -> dict:
    """{race id: {horse number: mark}} from the app's own marks (the
    original engine, no odds) -- the WIN5 picks show the same marks as
    the race card (owner 2026-12-12: "ウィン5もちゃんとしてよ")."""
    path = ROOT / "rewrite" / "data" / "original_researched" / f"{date}.json"
    try:
        blocks = json.loads(path.read_text(encoding="utf-8")).get("races") or {}
    except (OSError, ValueError):
        return {}
    return {rid: {int(h["horseNumber"]): str(h.get("mark") or "")
                  for h in blk.get("horses") or [] if isinstance(h, dict) and h.get("horseNumber")}
            for rid, blk in blocks.items() if isinstance(blk, dict)}


def _researched_method(date: str) -> tuple[dict, dict]:
    """({race id: {number: probability}}, {race id: {number: mark}})
    from the researched diagnosis file the app publishes
    (api-static/method/<date>.json, built from the one-by-one
    diagnoses whose winProbabilities are fixed before odds are
    looked at -- oddsUsed=False by construction; an entry that
    ever carries oddsUsed other than False is refused).  This is
    the owner's own reading, so the method rule prefers it over
    the original model's probabilities (2026-12-26 owner:
    「夜中きめたやんけ」「全部いれたか」)."""
    path = (ROOT / "arvexq" / "ui" / "static" / "api-static"
            / "method" / f"{date}.json")
    try:
        blocks = json.loads(path.read_text(encoding="utf-8")).get("races") or {}
    except (OSError, ValueError):
        return {}, {}
    probs, marks = {}, {}
    for rid, blk in blocks.items():
        if not isinstance(blk, dict) or blk.get("oddsUsed") not in (None, False):
            continue
        own = {}
        for h in blk.get("winProbabilities") or []:
            if not isinstance(h, dict):
                continue
            pct = h.get("percent")
            if isinstance(pct, (int, float)) and not isinstance(pct, bool) \
                    and pct >= 0 and h.get("number"):
                own[int(h["number"])] = float(pct) / 100.0
        if sum(1 for v in own.values() if v > 0) >= 2 \
                and 0.9 <= sum(own.values()) <= 1.1:
            probs[rid] = own
            marks[rid] = {int(m["number"]): str(m.get("mark") or "")
                          for m in blk.get("marks") or []
                          if isinstance(m, dict) and m.get("number")}
    return probs, marks


def _method_legs(races: list[dict], orig_all: dict,
                 researched: dict | None = None) -> tuple[list | None, str | None]:
    """Inputs for the 2026-12-26 method rule (see
    arvexq_jushoshiki_plan.build_method_*_plan): per leg, the own
    win probabilities and the candidates' win odds (the pack odds
    with the live-odds overlay already applied, so the market
    axis is read from the latest snapshot the lane has).  The
    researched diagnosis probabilities win when they cover every
    leg; only when any leg lacks them does the original model's
    odds-blind estimate stand in, and only when that also fails
    does the caller keep the previous plans -- the method never
    runs on half inputs or on a mix of the two sources.
    Returns (legs, source) with source "researched" or
    "original", or (None, None)."""
    odds_by_race = []
    for race in races:
        odds = {}
        for c in race.get("candidates") or []:
            if c.get("winOdds"):
                odds[int(c["number"])] = float(c["winOdds"])
        if len(odds) < 2:
            return None, None
        odds_by_race.append(odds)
    for source, table in (("researched", researched), ("original", orig_all)):
        legs = []
        for race, odds in zip(races, odds_by_race):
            own = (table or {}).get(race["raceId"])
            if not own or any(n not in own for n in odds):
                legs = None
                break
            legs.append({"own": own, "odds": odds})
        if legs is not None:
            return legs, source
    return None, None


def _method_meta(method: dict, races: list[dict]) -> dict:
    """The method rule's audit trail for a published plan: which
    legs had their market favourite cut (and how large the gap
    was) and the finished combinations' popularity-rank sums."""
    names = {}
    for race in races:
        for c in race.get("candidates") or []:
            names[(race["raceId"], int(c["number"]))] = str(c.get("name") or "")
    cuts = []
    for cut in method["cutLegs"]:
        race = races[cut["legIndex"]]
        cuts.append({
            "raceId": race["raceId"], "number": cut["number"],
            "name": names.get((race["raceId"], cut["number"]), ""),
            "gapRatio": cut["gapRatio"], "marketRaw": cut["marketRaw"],
            "own": cut["own"],
        })
    return {"rule": method["rule"], "cutLegs": cuts, "popSums": method["popSums"]}


def _attach_method_candidates(races: list[dict], method: dict) -> None:
    """The method rule's stage-1 candidate pool, published on
    each race entry as "methodCandidates" (2026-12-26, owner:
    the WIN5 / triple screens show the candidates in the form
    settled the night before -- frame-coloured number, name,
    the own win percentage, the win odds and the stage-1 role
    tag 的中率／配当／市場／両方).  The figures are the prepared
    leg's own, i.e. exactly the pool the published plan was
    narrowed from, so the candidate list and the plan rest on
    one base and can no longer disagree (the file used to carry
    the model pool beside a researched plan).  Pool order is
    the own-probability order; a leg whose favourite was cut
    still lists the favourite as a candidate -- the cut is a
    property of the narrowed plan, not of the pool."""
    for race, leg in zip(races, method["legs"]):
        by_number = {int(c["number"]): c for c in race.get("candidates") or []}
        rows = []
        for n in leg["byOwn"]:
            if n not in leg["pool"]:
                continue
            c = by_number.get(n)
            if c is None:
                continue
            row = {
                "number": n,
                "name": str(c.get("name") or ""),
                "winProbability": round(leg["own"][n], 6),
                "marketProbability": round(leg["market"][n], 6),
                "rank": leg["ranks"].get(n),
                "role": planmod.method_role(leg, n),
            }
            if c.get("winOdds") is not None:
                row["winOdds"] = c["winOdds"]
            if c.get("frame") is not None:
                row["frame"] = c["frame"]
            rows.append(row)
        if rows:
            race["methodCandidates"] = rows


def _render_method_win5(races: list[dict], method: dict, meta: dict,
                        orig_marks: dict, marks_by_id: dict,
                        source: str = "original") -> dict:
    """The method rule's WIN5 plan in the published shape.  Pick
    reasons state the two figures and the stage-1 role the pick
    was chosen on; a leg whose market favourite was cut says so
    on the leg itself."""
    cut_by_leg = {c["legIndex"]: c for c in method["cutLegs"]}
    out_legs = []
    for i, (race, leg, picks) in enumerate(
            zip(races, method["legs"], method["picks"])):
        by_number = {int(c["number"]): c for c in race.get("candidates") or []}
        own_rank = {n: r + 1 for r, n in enumerate(leg["byOwn"])}
        own_marks = orig_marks.get(race["raceId"]) or {}
        marks_by_name = marks_by_id.get(race["raceId"], {})
        rows = []
        for n in picks:
            c = by_number[n]
            role = planmod.method_role(leg, n)
            pick = {
                "number": n,
                "name": str(c.get("name") or ""),
                "winProbability": round(leg["own"][n], 6),
                "marketProbability": round(leg["market"][n], 6),
                "rank": own_rank[n],
                "role": role,
                "reason": (f"{n}番{c.get('name') or ''}。自分の勝率"
                           f"{_pct(leg['own'][n])}・市場{_pct(leg['market'][n])}で、"
                           f"{role}の候補として選んだ。"),
            }
            if c.get("winOdds") is not None:
                pick["winOdds"] = c["winOdds"]
            mark = own_marks.get(n) if own_marks else marks_by_name.get(str(c.get("name") or ""))
            if mark:
                pick["mark"] = mark
            rows.append(pick)
        leg_out = {"raceId": race["raceId"], "picks": rows}
        if i in cut_by_leg:
            cut = cut_by_leg[i]
            fav = by_number[cut["number"]]
            leg_out["methodCut"] = {
                "number": cut["number"],
                "name": str(fav.get("name") or ""),
                "gapRatio": cut["gapRatio"],
                "note": (f"市場の軸{cut['number']}番{fav.get('name') or ''}は、"
                         f"自分の勝率{_pct(cut['own'])}に対して市場が"
                         f"{cut['gapRatio']:.1f}倍に評価するズレが大きいため、"
                         f"このレグでは外した。"),
            }
        for key in ("oddsUpdatedAt", "oddsSource", "oddsType"):
            if race.get(key) not in (None, ""):
                leg_out[key] = race[key]
        out_legs.append(leg_out)
    plan = {
        "points": method["points"], "amount": method["amount"],
        "unitYen": method["unitYen"],
        "hitProbability": round(method["hitProbability"], 6),
        "legs": out_legs,
    }
    plan.update(meta)
    plan["basis"] = f"method-{source}+market"
    plan["ownSource"] = source
    plan["method"] = _method_meta(method, races)
    return plan


def _render_method_triple(races: list[dict], method: dict, meta: dict,
                          source: str = "original") -> dict:
    """The method rule's triple-umantan plan in the published
    shape (pair probabilities on the user's own estimates)."""
    cut_by_leg = {c["legIndex"]: c for c in method["cutLegs"]}
    out_legs = []
    for i, (race, leg, pairs, probs) in enumerate(zip(
            races, method["legs"], method["pairs"], method["pairProbs"])):
        by_number = {int(c["number"]): c for c in race.get("candidates") or []}
        selected_reasons = {
            (int(s["firstNumber"]), int(s["secondNumber"])): str(s["reason"])
            for s in race.get("selected") or []
            if isinstance(s, dict) and s.get("reason")
        }
        rows = []
        for (a, b), p in zip(pairs, probs):
            reason = selected_reasons.get((a, b))
            if not reason:
                reason = (f"1着→2着の推定{_pct(p)}（自分の勝率ベース・"
                          f"2026-12-26の方法版）の組み合わせ。")
            rows.append({
                "firstNumber": a,
                "firstName": str(by_number[a].get("name") or ""),
                "secondNumber": b,
                "secondName": str(by_number[b].get("name") or ""),
                "prob": round(p, 6),
                "reason": reason,
            })
        leg_out = {"raceId": race["raceId"], "pairs": rows}
        if i in cut_by_leg:
            cut = cut_by_leg[i]
            fav = by_number[cut["number"]]
            leg_out["methodCut"] = {
                "number": cut["number"],
                "name": str(fav.get("name") or ""),
                "gapRatio": cut["gapRatio"],
                "note": (f"市場の軸{cut['number']}番{fav.get('name') or ''}は、"
                         f"自分の勝率{_pct(cut['own'])}に対して市場が"
                         f"{cut['gapRatio']:.1f}倍に評価するズレが一番大きいため、"
                         f"1着から外し、2着にだけ残した。"),
            }
        for key in ("oddsUpdatedAt", "oddsSource", "oddsType"):
            if race.get(key) not in (None, ""):
                leg_out[key] = race[key]
        out_legs.append(leg_out)
    plan = {
        "points": method["points"], "amount": method["amount"],
        "unitYen": method["unitYen"],
        "hitProbability": round(method["hitProbability"], 6),
        "legs": out_legs,
    }
    plan.update(meta)
    plan["basis"] = f"method-{source}+market"
    plan["ownSource"] = source
    plan["method"] = _method_meta(method, races)
    return plan


def _win5_plans(races: list[dict], marks_by_id: dict, date: str) -> dict:
    """The published WIN5 bet plans (2026-12-04 basis): 本線版 and
    高配当版, built by the shared allocator on each race's base
    probabilities (market; engine fallback per race when the pack
    has no full odds).  "plan" in the file stays the 本線版, so
    existing readers keep working."""
    bases = []
    leg_probs = []
    movements = []
    for race in races:
        probs, basis, boosted = _leg_base_probs(race, date)
        bases.append((race["raceId"], basis, boosted))
        leg_probs.append(probs)
        # No correction is enabled (2026-12-04); the shared
        # builder receives no movements.
        movements.append({})
    orig_all = _original_race_probs(date)
    orig_marks = _original_marks(date)
    blended_any = False
    for i, race in enumerate(races):
        b, ok = _blend(leg_probs[i], orig_all.get(race["raceId"]), race)
        if ok:
            leg_probs[i] = b
            blended_any = True
    raw = planmod.build_win5_plans(leg_probs, movements)
    meta = _plan_meta(raw, bases, [b for _, _, b in bases])

    def render(raw_plan: dict, drop_top: bool) -> dict:
        out_legs = []
        for race, probs, count in zip(races, leg_probs, raw_plan["counts"]):
            by_number = {int(c["number"]): c for c in race.get("candidates") or []}
            order = sorted(probs.items(), key=lambda kv: (-kv[1], kv[0]))
            rank = {n: i + 1 for i, (n, _) in enumerate(order)}
            if drop_top:
                order = order[1:]
            selected_reasons = {
                int(s["number"]): str(s["reason"])
                for s in race.get("selected") or []
                if isinstance(s, dict) and s.get("number") is not None and s.get("reason")
            }
            marks_by_name = marks_by_id.get(race["raceId"], {})
            own_marks = orig_marks.get(race["raceId"]) or {}
            own_probs = orig_all.get(race["raceId"]) or {}
            picks = []
            for n, p in order[:count]:
                c = by_number[n]
                reason = None
                if blended_any and own_probs.get(n):
                    mk = own_marks.get(n) or "無印"
                    odds_txt = f"・単勝{c['winOdds']}倍" if c.get("winOdds") else ""
                    # owner 2026-12-12: show the mixed estimate, not the
                    # original's own %
                    odds_txt = f"単勝{c['winOdds']}倍、" if c.get("winOdds") else ""
                    reason = (f"{n}番{c.get('name') or ''}。印{mk}・{odds_txt}"
                              f"オッズと合わせた勝率{_pct(p)}でこのレースの{rank[n]}番手。")
                if not reason:
                    reason = selected_reasons.get(n)
                if not reason:
                    if blended_any:
                        reason = (f"オリジナルとオッズを半々で合わせた推定{_pct(p)}で、"
                                  f"このレースの{rank[n]}番手。")
                    elif basis_of(bases, race) == "market":
                        odds_txt = f"・単勝{c['winOdds']}倍" if c.get("winOdds") else ""
                        reason = (f"市場確率{_pct(p)}{odds_txt}で、"
                                  f"このレースの市場{rank[n]}番手。")
                    else:
                        reason = (f"勝率推定{_pct(float(c.get('winProbability') or 0))}で、"
                                  f"このレースの{rank[n]}番手の評価。")
                pick = {
                    "number": n,
                    "name": str(c.get("name") or ""),
                    "winProbability": float(own_probs.get(n) or c.get("winProbability") or 0),
                    "marketProbability": round(p, 6),
                    "rank": rank[n],
                }
                if c.get("winOdds") is not None:
                    pick["winOdds"] = c["winOdds"]
                mark = own_marks.get(n) if own_marks else marks_by_name.get(str(c.get("name") or ""))
                if mark:
                    pick["mark"] = mark
                pick["reason"] = reason
                picks.append(pick)
            leg_out = {"raceId": race["raceId"], "picks": picks}
            for key in ("oddsUpdatedAt", "oddsSource", "oddsType"):
                if race.get(key) not in (None, ""):
                    leg_out[key] = race[key]
            out_legs.append(leg_out)
        plan = {
            "points": raw_plan["points"],
            "amount": raw_plan["amount"],
            "unitYen": raw_plan["unitYen"],
            "hitProbability": round(raw_plan["hitProbability"], 6),
            "legs": out_legs,
        }
        plan.update(meta)
        if blended_any:
            plan["basis"] = "original+market"
        return plan

    def basis_of(bases_list, race):
        for race_id, basis, _ in bases_list:
            if race_id == race["raceId"]:
                return basis
        return "engine-fallback"

    # The formal plan is the 2026-12-26 method rule's plan when
    # its inputs cover all five legs -- the researched diagnosis
    # probabilities first, the original model's only as fallback
    # (see _method_legs); otherwise the previous blend plan
    # stays the 本線版.
    method = None
    researched, researched_marks = _researched_method(date)
    method_legs, source = _method_legs(races, orig_all, researched)
    if method_legs is not None:
        method = planmod.build_method_win5_plan(method_legs)
    if method is not None:
        _attach_method_candidates(races, method)
        plans = {"honsen": _render_method_win5(
            races, method, meta,
            researched_marks if source == "researched" else orig_marks,
            marks_by_id, source)}
    else:
        plans = {"honsen": render(raw["honsen"], drop_top=False)}
    if "highPayout" in raw:
        plans["highPayout"] = render(raw["highPayout"], drop_top=True)
    return plans


def _triple_plans(races: list[dict], date: str) -> dict:
    """The published triple-umantan bet plans (2026-12-04 basis):
    本線版 and 高配当版 over the shared exacta allocator.  The
    races' "selected" pairs stay the 本線版's pairs (the review
    step's file contract is unchanged); the plans add the totals,
    the unit price (50 yen) and the second version."""
    bases = []
    leg_probs = []
    movements = []
    orig_all = _original_race_probs(date)
    for race in races:
        probs, basis, boosted = _leg_base_probs(race, date)
        bases.append((race["raceId"], basis, boosted))
        # the app's mix (2026-12-12, owner "アプリに揃えて")
        probs, _ = _blend(probs, orig_all.get(race["raceId"]), race)
        leg_probs.append(probs)
        movements.append({})
    raw = planmod.build_triple_plans(leg_probs, movements)
    meta = _plan_meta(raw, bases, [b for _, _, b in bases])

    def render(raw_plan: dict, drop_top: bool) -> dict:
        out_legs = []
        for race, probs in zip(races, leg_probs):
            by_number = {int(c["number"]): c for c in race.get("candidates") or []}
            pair_list = planmod.exacta_pairs(probs)
            if drop_top:
                pair_list = pair_list[1:]
            count = raw_plan["counts"][len(out_legs)]
            selected_reasons = {
                (int(s["firstNumber"]), int(s["secondNumber"])): str(s["reason"])
                for s in race.get("selected") or []
                if isinstance(s, dict) and s.get("reason")
            }
            pairs = []
            for p, a, b in pair_list[:count]:
                reason = selected_reasons.get((a, b))
                if not reason:
                    reason = f"1着→2着の推定{_pct(p)}（オリジナルとオッズを合わせた数字）の組み合わせ。"
                pairs.append({
                    "firstNumber": a,
                    "firstName": str(by_number[a].get("name") or ""),
                    "secondNumber": b,
                    "secondName": str(by_number[b].get("name") or ""),
                    "prob": round(p, 6),
                    "reason": reason,
                })
            leg_out = {"raceId": race["raceId"], "pairs": pairs}
            for key in ("oddsUpdatedAt", "oddsSource", "oddsType"):
                if race.get(key) not in (None, ""):
                    leg_out[key] = race[key]
            out_legs.append(leg_out)
        plan = {
            "points": raw_plan["points"],
            "amount": raw_plan["amount"],
            "unitYen": raw_plan["unitYen"],
            "hitProbability": round(raw_plan["hitProbability"], 6),
            "legs": out_legs,
        }
        plan.update(meta)
        return plan

    # The formal plan is the 2026-12-26 method rule's plan when
    # its inputs cover all three legs (the market figures come
    # from the pack odds with the live-odds overlay, so the
    # final pre-freeze build reads the market at the deadline,
    # as the rule requires for the triple); otherwise the
    # previous blend plan stays the 本線版.
    method = None
    researched, _marks = _researched_method(date)
    method_legs, source = _method_legs(races, orig_all, researched)
    if method_legs is not None:
        method = planmod.build_method_triple_plan(method_legs)
    if method is not None:
        _attach_method_candidates(races, method)
        plans = {"honsen": _render_method_triple(races, method, meta, source)}
    else:
        plans = {"honsen": render(raw["honsen"], drop_top=False)}
    if "highPayout" in raw:
        plans["highPayout"] = render(raw["highPayout"], drop_top=True)
    orig = _triple_original_plan(races, date)
    if orig:
        plans["original"] = orig
    return plans


def _triple_original_plan(races: list[dict], date: str) -> dict | None:
    """オリジナル版 (2026-12-08, owner order "トリプル馬単もオリジナルで
    選んだ買い目だして"): the same allocator (50 yen, at most 100
    points) on the ORIGINAL's win probabilities -- the netkeiba-all
    model, no odds -- instead of the market's.  Shown next to the
    market plans, never instead of them: the original is not yet
    shown to beat the odds (rewrite/data/original_scorecard).
    None when any leg has no original block."""
    path = ROOT / "rewrite" / "data" / "original_researched" / f"{date}.json"
    try:
        blocks = (json.loads(path.read_text(encoding="utf-8")).get("races") or {})
    except (OSError, ValueError):
        return None
    leg_probs, by_numbers = [], []
    for race in races:
        blk = blocks.get(race["raceId"])
        cands = {int(c["number"]): c for c in race.get("candidates") or []}
        if not isinstance(blk, dict):
            return None
        probs = {int(h["horseNumber"]): float(h.get("probability") or 0)
                 for h in blk.get("horses") or []
                 if isinstance(h, dict) and int(h.get("horseNumber") or 0) in cands}
        total = sum(probs.values())
        if len(probs) < 2 or total <= 0:
            return None
        orig = {n: p / total for n, p in probs.items()}
        market = {n: float(c.get("marketProbability") or 0) for n, c in cands.items()}
        mt = sum(market.values())
        if mt > 0 and all(v > 0 for v in market.values()):
            market = {n: v / mt for n, v in market.items()}
            orig, _ = _blend(market, orig, race)
        leg_probs.append(orig)
        by_numbers.append(cands)
    raw = planmod.build_triple_plans(leg_probs, [{}] * len(leg_probs))["honsen"]
    legs = []
    for race, probs, cands, count in zip(races, leg_probs, by_numbers, raw["counts"]):
        pairs = []
        for p, a, b in planmod.exacta_pairs(probs)[:count]:
            pairs.append({
                "firstNumber": a, "firstName": str(cands[a].get("name") or ""),
                "secondNumber": b, "secondName": str(cands[b].get("name") or ""),
                "prob": round(p, 6),
                "reason": f"オリジナルとオッズを半々で合わせた推定で1着→2着{_pct(p)}の組み合わせ。",
            })
        legs.append({"raceId": race["raceId"], "pairs": pairs})
    return {"points": raw["points"], "amount": raw["amount"], "unitYen": raw["unitYen"],
            "hitProbability": round(raw["hitProbability"], 6), "legs": legs,
            "basis": "original+market", "method": "arvexq-original-model-v1"}


def verify_plans_against_candidates(races: list[dict], plans: dict) -> None:
    """Final gate before a file is written (2026-12-13 WIN5
    incident): every pick / pair in every published plan must
    resolve, by horse number, to the candidate of the same leg
    carrying the same name (and the same win odds where both carry
    them).  A mismatch means a join slipped somewhere between the
    pack and the plan, and the file is refused rather than
    published with one horse's name on another horse's figures."""
    cand = {
        race["raceId"]: {int(c["number"]): c for c in race.get("candidates") or []}
        for race in races
    }
    for plan_name, plan in (plans or {}).items():
        for leg in plan.get("legs") or []:
            pool = cand.get(leg.get("raceId")) or {}
            for pick in leg.get("picks") or []:
                c = pool.get(int(pick.get("number") or 0))
                if c is None:
                    raise _fail(
                        f"plan check: {plan_name} pick {pick.get('number')} "
                        f"is not a candidate of {leg.get('raceId')}")
                if str(pick.get("name") or "") != str(c.get("name") or ""):
                    raise _fail(
                        f"plan check: {plan_name} {leg.get('raceId')} "
                        f"number {pick.get('number')} is {pick.get('name')!r} "
                        f"in the plan but {c.get('name')!r} in the candidates")
                if pick.get("winOdds") is not None and c.get("winOdds") is not None \
                        and float(pick["winOdds"]) != float(c["winOdds"]):
                    raise _fail(
                        f"plan check: {plan_name} {leg.get('raceId')} "
                        f"number {pick.get('number')} carries odds "
                        f"{pick.get('winOdds')} in the plan but "
                        f"{c.get('winOdds')} in the candidates")
            for pair in leg.get("pairs") or []:
                for num_key, name_key in (("firstNumber", "firstName"),
                                          ("secondNumber", "secondName")):
                    c = pool.get(int(pair.get(num_key) or 0))
                    if c is None:
                        raise _fail(
                            f"plan check: {plan_name} pair horse "
                            f"{pair.get(num_key)} is not a candidate of "
                            f"{leg.get('raceId')}")
                    if str(pair.get(name_key) or "") != str(c.get("name") or ""):
                        raise _fail(
                            f"plan check: {plan_name} {leg.get('raceId')} "
                            f"number {pair.get(num_key)} is "
                            f"{pair.get(name_key)!r} in the plan but "
                            f"{c.get('name')!r} in the candidates")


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
        consumed_selected |= _apply_selected(races, selected_map, "win5", marks_by_id, date)
        plans = _win5_plans(races, marks_by_id, date)
        verify_plans_against_candidates(races, plans)
        for name, plan in plans.items():
            if plan["points"] > planmod.WIN5_CAP_POINTS or plan["amount"] > planmod.BUDGET_YEN:
                raise _fail(
                    f"WIN5 {name} plan over the hard cap: "
                    f"{plan['points']} points / {plan['amount']} yen")
        out = {
            "version": VERSION,
            "kind": "win5",
            "date": date,
            "races": races,
            "plan": plans["honsen"],
            "plans": plans,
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
        consumed_selected |= _apply_selected(races, selected_map, "triple-umantan", date=date)
        plans = _triple_plans(races, date)
        verify_plans_against_candidates(races, plans)
        for name, plan in plans.items():
            if plan["points"] > planmod.TRIPLE_CAP_POINTS or plan["amount"] > planmod.BUDGET_YEN:
                raise _fail(
                    f"triple-umantan {name} plan over the hard cap: "
                    f"{plan['points']} points / {plan['amount']} yen")
        out = {
            "version": VERSION,
            "kind": "triple-umantan",
            "date": date,
            "venue": args.triple_venue,
            "races": races,
            "plans": plans,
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
