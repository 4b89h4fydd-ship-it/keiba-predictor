#!/usr/bin/env python3
"""Foundation precompute for the adopted form (採用形, v52).

Owner decision (2026-12-22): the adopted own-data form — the
rank-sum of best52 / recent52 / rate34 / [lastGood37] / nkBest /
[prodTop3] over the cand37 candidate set, measured in the
speed-index research chain (v31 base -> v37 content lastGood ->
v39 mid-pack closer -> v42 NAR-debut -> v45 front-runner ->
v52 mid-pack style) — is wired into the production original
generator as the mark-dealing order for NAR races.  The chain
itself runs on the research archives (official results history +
NK packs), which the generation lane does not read, so the
member values are precomputed here, per date, into

    rewrite/data/original_foundation/<date>.json

and the generator (arvexq_netkeiba_original.py, switch
ARVEXQ_ORIGINAL_ADOPTED_MARKS=1) deals its NAR marks from the
rank-sum of these values.  prodTop3 is NOT baked in: the
generator supplies it live from its own first-stage block (the
two-stage design of v48); the file only records whether the
member was active in the measurement for that race (hasProdTop3).

The computation reuses the measurement chain verbatim: this
script execs speed-index-v52-diagnosis.py (which reproduces
v45-senkou -> v45-diagnosis -> v37 -> ... in-process and
attaches prodTop3 / linkProb), then applies the v52 stage-2
mid-pack-style delta exactly as speed-index-v52-chudan-style.py
does, and records the chain's own _order52 per race as
"chainOrder" so the generator's re-deal can be audited against
the measurement without re-running the chain.  linkProb is
deliberately excluded (owner: not this time) — races whose
measured marks used it are flagged "chainUsedLink": true so a
mismatch against the saved picks on those races is explained,
not hidden.

    python scripts/arvexq_original_foundation.py --date 2026-12-21

Live path (2026-12-22+, --live): dates the measurement sample
does not cover are built from the day's own materials instead —
the static-API day pack + race packs supply the race card
(entries, jockey / trainer / frame, distance, going, weather)
and the nk_materials pack supplies nk_best, while the chain's
history (official archives, extended into nkext/arch2 from the
production research/results) supplies every horse's past runs.
The card is injected into the chain through the same patch
points the measurement scripts themselves use (the v15 picks'
longrunEnsD6 list and the archive glob), so the per-horse
member values are computed by the chain's own code, not by a
re-implementation; only the v39 / v42 / v45 delta loops and the
nkBest attachment are re-applied here, verbatim.  A date whose
results are already in the archive uses the archive's own race
(the measured conditions); a date not yet run uses the card.
prodTop3 is active for live dates (the generator supplies it
from its first stage, the v48 two-stage design); linkProb
stays excluded.

    python scripts/arvexq_original_foundation.py \
        --date 2026-12-23 --live --repo <keiba-predictor checkout>
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "rewrite" / "data"
OUT_DIR = DATA / "original_foundation"

CHAIN_DIR = Path(os.environ.get(
    "ARVEXQ_CHAIN_DIR",
    str(Path.home() / "workspace" / "goals"
        / "proprietary-betting-data-creation" / "hidden_files"
        / "speed-index")))

BONUS52 = 1.0  # v52 mid-pack style delta, as measured


def _exec_chain() -> dict:
    diag_path = CHAIN_DIR / "speed-index-v52-diagnosis.py"
    # The diagnosis script rewrites speed-index-v52-picks.json
    # in its own (stage-1) format as a side effect; the stage-2
    # script's richer format is the one other work reads, so
    # whatever was there is put back afterwards.
    picks_path = CHAIN_DIR / "speed-index-v52-picks.json"
    saved = picks_path.read_bytes() if picks_path.exists() else None
    ns = {"__name__": "v52diag_foundation", "__file__": str(diag_path)}
    buf = io.StringIO()
    try:
        with redirect_stdout(buf), redirect_stderr(buf):
            exec(compile(open(diag_path, encoding="utf-8").read(),
                         str(diag_path), "exec"), ns)
    finally:
        if saved is not None:
            picks_path.write_bytes(saved)
    return ns


def _apply_v52(ns: dict) -> None:
    """best52 / recent52 on every horse of ns['subset'], exactly
    as speed-index-v52-chudan-style.py stage 2 computes them."""
    _apply_v52_races(ns, ns["subset"])


def _apply_v52_races(ns: dict, races) -> None:
    style_of = ns["style_of"]
    hist34_before = ns["sns"]["hist34_before"]

    def chudan_style_for(name, day):
        if style_of(name, day) != "中団":
            return False, []
        rows34 = hist34_before(name, day)
        evs = [x[1] for x in rows34 if x[1] is not None]
        return len(evs) >= 1, evs

    for race in races:
        day = race["date"]
        for h in race["horses"]:
            if h.get("best45") is None or h.get("recent45") is None:
                h["best52"] = h.get("best45")
                h["recent52"] = h.get("recent45")
                h["chudanStyleTyped"] = False
                continue
            typed, evs = chudan_style_for(h["name"], day)
            h["chudanStyleTyped"] = typed
            if not typed:
                h["best52"] = h["best45"]
                h["recent52"] = h["recent45"]
                continue
            last8 = evs[-8:]
            adj = [e + BONUS52 for e in evs] if len(evs) <= 8 else \
                evs[:-8] + [e + BONUS52 for e in last8]
            d_best = max(adj) - max(evs)
            d_rec = (sum(adj[-8:]) / len(adj[-8:])
                     - sum(last8) / len(last8))
            h["best52"] = round(h["best45"] + d_best, 1)
            h["recent52"] = round(h["recent45"] + d_rec, 1)


def _order52(ns: dict, race: dict, with_link: bool):
    cand37 = ns["cand37"]
    ranksum_order = ns["_ranksum_order"]
    cand, use4 = cand37(race)
    if len(cand) < 2:
        return None, cand, use4
    keys = ["best52", "recent52", "rate34"]
    if use4:
        keys.append("lastGood37")
    keys.append("nkBest")
    if race.get("hasProd"):
        keys.append("prodTop3")
    if with_link and race.get("hasLink"):
        keys.append("linkProb")
    order, _rs = ranksum_order(race, cand, tuple(keys))
    return order, cand, use4


def build_foundation(date: str) -> dict:
    ns = _exec_chain()
    _apply_v52(ns)
    races = {}
    for race in ns["subset"]:
        if race["date"] != date:
            continue
        order, cand, use4 = _order52(ns, race, with_link=False)
        order_link, _, _ = _order52(ns, race, with_link=True)
        if order is None:
            continue
        hs = race["horses"]
        rid = (f"nar-{race['date']}-{race['track']}-"
               f"{int(race['raceNumber']):02d}")
        races[rid] = {
            "track": race["track"],
            "raceNumber": int(race["raceNumber"]),
            "useLastGood": bool(use4),
            "hasProdTop3": bool(race.get("hasProd")),
            "chainUsedLink": bool(race.get("hasLink")),
            "candidates": [
                {"num": int(hs[i]["num"]),
                 "name": hs[i]["name"],
                 "best52": hs[i].get("best52"),
                 "recent52": hs[i].get("recent52"),
                 "rate34": hs[i].get("rate34"),
                 "lastGood37": hs[i].get("lastGood37"),
                 "nkBest": hs[i].get("nkBest")}
                for i in cand],
            "chainOrder": [int(hs[i]["num"]) for i in order],
            "chainOrderWithLink": (
                [int(hs[i]["num"]) for i in order_link]
                if order_link is not None else None),
        }
    return {"date": date, "form": "adopted-v52",
            "members": ["best52", "recent52", "rate34",
                        "lastGood37 (when useLastGood)", "nkBest",
                        "prodTop3 (when hasProdTop3; supplied by "
                        "the generator's first stage)"],
            "linkProb": "excluded (owner 2026-12-22)",
            "races": races}


# ---------------------------------------------------------- live path
#: The chain's extended history archive (day files copied from the
#: production research/results) and the base official archive.
ARCH2_DIR = CHAIN_DIR / "nkext" / "arch2"
ARCH_DIR = Path("/home/hatch/workspace/longshot-full/data/results")


def _sync_arch2(repo: Path, date: str) -> list[str]:
    """Extend nkext/arch2 past its current frontier with the
    production research/results day files (up to `date`).
    Only dates NEWER than every day file already in arch2 are
    added: older dates are the base archive's territory, and a
    second copy of a date would enter the chain's history twice
    and shift every member value.  Idempotent."""
    src_dir = repo / "rewrite" / "data" / "research" / "results"
    added = []
    if not src_dir.is_dir():
        return added
    have = sorted(p.name[:10] for p in ARCH2_DIR.glob("*.json"))
    frontier = have[-1] if have else ""
    for src in sorted(src_dir.glob("2026-*.json")):
        d = src.name[:10]
        if d <= frontier or d >= date:
            continue
        dst = ARCH2_DIR / src.name
        if dst.exists():
            continue
        try:
            doc = json.loads(src.read_text(encoding="utf-8"))
        except Exception:
            continue
        if doc.get("date") != d or not isinstance(doc.get("races"), dict):
            continue
        dst.write_text(src.read_text(encoding="utf-8"),
                       encoding="utf-8")
        added.append(d)
    return added


def _load_card(repo: Path, date: str) -> dict:
    """{(track, raceNumber): card} for the date's NAR races, from
    the static-API day pack + race packs of a keiba-predictor
    checkout (the same packs the generator deals from)."""
    api = repo / "arvexq" / "ui" / "static" / "api-static"
    day = json.loads((api / "day" / f"{date}.json").read_text(
        encoding="utf-8"))
    cards = {}
    for r in day.get("races") or []:
        rid = r.get("id") or ""
        if not rid.startswith("nar-"):
            continue
        det = json.loads((api / "race" / f"{rid}.json").read_text(
            encoding="utf-8")).get("detail") or {}
        horses = []
        for h in det.get("horses") or []:
            if h.get("scratched"):
                continue
            horses.append({
                "num": h.get("horseNumber"), "name": h.get("name"),
                "jockey": h.get("jockey"),
                "trainer": h.get("trainer"),
                "frame": h.get("frameNumber"),
                "odds": h.get("winOdds")})
        horses = [h for h in horses if h["num"] and h["name"]]
        if len(horses) < 4:
            continue
        cards[(r["track"], int(r["raceNumber"]))] = {
            "raceId": rid, "track": r["track"],
            "raceNumber": int(r["raceNumber"]),
            "distance": det.get("distance") or r.get("distance"),
            "surface": det.get("surface") or r.get("surface"),
            "condition": det.get("condition") or r.get("condition"),
            "weather": r.get("weather"),
            "horses": horses}
    return cards


def _load_nkbest(repo: Path, date: str) -> dict:
    """{(track, raceNumber, num): nk_best} from the date's
    nk_materials pack (combined file first, then the nar split)."""
    out = {}
    mat = repo / "rewrite" / "data" / "nk_materials"
    for name in (f"{date}.json", f"{date}-nar.json"):
        p = mat / name
        if not p.exists():
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        if doc.get("date") != date:
            continue
        for key, r in (doc.get("races") or {}).items():
            if not key.startswith("nar-"):
                continue
            parts = key.split("-")
            track, rnum = parts[4], int(parts[5])
            for num, h in (r.get("horses") or {}).items():
                v = h.get("nk_best")
                if v is not None:
                    out.setdefault((track, rnum, int(num)), v)
    return out


def _live_targets(cards: dict, date: str) -> list:
    """Chain target entries for the date, in the exact shape the
    measurement scripts build theirs (v45-diagnosis): the card's
    runners, no finishes, no market probability."""
    targets = []
    for (track, rnum), card in sorted(cards.items()):
        horses = [{"name": h["name"], "finish": None,
                   "odds": h.get("odds"), "p": None,
                   "str8B": None, "bestA": None, "num": h["num"]}
                  for h in card["horses"]]
        targets.append({"date": date, "track": track,
                        "race_id": -(10 ** 9 + len(targets) + 1),
                        "raceNumber": rnum,
                        "distance": card["distance"],
                        "fieldSize": len(horses),
                        "priorRaces": 0, "fb": None, "io": None,
                        "fbDev": None, "ioDev": None, "fbPairs": 0,
                        "horses": horses})
    return targets


def _synthetic_archive(cards: dict, date: str, tmpdir: Path) -> Path:
    """A results-format day file carrying the card, for a date
    whose results are not in the archive yet.  finish is the
    horse's own number purely so the archive loader keeps the
    finisher (it drops non-int finishes); every time is None,
    so the race contributes no evaluated run to any history and
    no standard — it only supplies the race's own card facts
    (jockey / trainer / frame / going / weather) to the chain's
    per-horse computation, exactly as a results file does."""
    races = {}
    for (track, rnum), card in sorted(cards.items()):
        races[card["raceId"]] = {
            "track": track, "raceNumber": rnum,
            "distance": card["distance"],
            "surface": card["surface"],
            "condition": card["condition"] or "",
            "weather": card["weather"],
            "finishers": [
                {"name": h["name"], "horseNumber": h["num"],
                 "frameNumber": h["frame"],
                 "jockey": h["jockey"], "trainer": h["trainer"],
                 "finish": h["num"], "timeSeconds": None,
                 "cornerPositions": [], "winOdds": h.get("odds")}
                for h in card["horses"]]}
    path = tmpdir / f"{date}.json"
    path.write_text(json.dumps({"date": date, "races": races},
                               ensure_ascii=False), encoding="utf-8")
    return path


def _date_in_archive(date: str) -> bool:
    for d in (ARCH2_DIR, ARCH_DIR):
        p = d / f"{date}.json"
        if not p.exists():
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if any(k.startswith("nar-") for k in (doc.get("races") or {})):
            return True
    return False


def _exec_chain_live(targets: list, synthetic) -> dict:
    """Exec the measurement chain with the live date's targets
    appended to the v15 picks and (for a not-yet-run date) the
    synthetic card file added to the archive glob.  The chain's
    own scripts patch json.load / glob again inside; the patches
    nest (theirs wrap these), and everything is restored after."""
    import glob as glob_mod
    orig_glob = glob_mod.glob
    orig_load = json.load
    arch_pattern = str(ARCH_DIR) + "/*.json"

    def patched_glob(pattern, *a, **kw):
        out = orig_glob(pattern, *a, **kw)
        if synthetic is not None and pattern == arch_pattern:
            out = sorted(out + [str(synthetic)])
        return out

    def patched_load(fp, *a, **kw):
        data = orig_load(fp, *a, **kw)
        name = getattr(fp, "name", "") or ""
        if (name.endswith("speed-index-v15-picks.json")
                and isinstance(data, dict)
                and isinstance(data.get("longrunEnsD6"), list)
                and not any(isinstance(e, dict)
                            and e.get("race_id", 0) <= -(10 ** 9)
                            for e in data["longrunEnsD6"])):
            data = dict(data)
            data["longrunEnsD6"] = data["longrunEnsD6"] + targets
        return data

    glob_mod.glob = patched_glob
    json.load = patched_load
    try:
        return _exec_chain()
    finally:
        glob_mod.glob = orig_glob
        json.load = orig_load


def _apply_live_deltas(ns: dict, races, nkbest: dict) -> None:
    """The v39 / v42 / v45 delta loops and the nkBest attachment,
    re-applied to the live date's races exactly as
    v45-diagnosis (v39, v42) and v45-senkou (v45) apply them to
    the measured subset."""
    diag = ns["sns"]["ns"]
    hist34_before = diag["hist34_before"]
    hist_before = diag["hist_before"]
    chudan_type_for = diag["chudan_type_for"]
    debut_type_for = diag["debut_type_for"]

    def diff(best_key, recent_key, src_best, src_recent,
             typed, evs, h):
        if not typed or not evs:
            h[best_key] = h.get(src_best)
            h[recent_key] = h.get(src_recent)
            return
        last8 = evs[-8:]
        adj = [e + 1.0 for e in evs] if len(evs) <= 8 else \
            evs[:-8] + [e + 1.0 for e in last8]
        d_best = max(adj) - max(evs)
        d_rec = (sum(adj[-8:]) / len(adj[-8:])
                 - sum(last8) / len(last8))
        h[best_key] = round(h[src_best] + d_best, 1)
        h[recent_key] = round(h[src_recent] + d_rec, 1)

    for race in races:
        day = race["date"]
        for h in race["horses"]:
            if h.get("best34") is None or h.get("recent34") is None:
                h["best39"] = h.get("best34")
                h["recent39"] = h.get("recent34")
            else:
                rows34 = hist34_before(h["name"], day)
                typed, _q, evs = chudan_type_for(h["name"], rows34)
                diff("best39", "recent39", "best34", "recent34",
                     typed, evs, h)
            if h.get("best39") is None or h.get("recent39") is None:
                h["best42"] = h.get("best39")
                h["recent42"] = h.get("recent39")
            else:
                typed, evs = debut_type_for(h["name"], day)
                diff("best42", "recent42", "best39", "recent39",
                     typed, evs, h)
            if h.get("best42") is None or h.get("recent42") is None:
                h["best45"] = h.get("best42")
                h["recent45"] = h.get("recent42")
            else:
                rows = hist_before(h["name"], day)
                r4s = [r[3] for r in rows[-5:] if r[3] is not None]
                typed = bool(r4s) and sum(r4s) / len(r4s) <= 1 / 3
                evs = []
                if typed:
                    rows34 = hist34_before(h["name"], day)
                    evs = [x[1] for x in rows34 if x[1] is not None]
                    typed = len(evs) >= 1
                diff("best45", "recent45", "best42", "recent42",
                     typed, evs, h)
            h["nkBest"] = nkbest.get(
                (race["track"], race["raceNumber"], h.get("num")))


def build_foundation_live(date: str, repo: Path) -> dict:
    """The foundation for a date the measurement sample does not
    cover, built from the day's card + nk pack over the chain's
    history.  Same output shape as build_foundation."""
    import tempfile
    if date <= "2026-12-21":
        raise SystemExit(
            f"{date} is inside the measurement sample; the "
            "default (measurement) path builds it")
    _sync_arch2(repo, date)
    cards = _load_card(repo, date)
    if not cards:
        raise SystemExit(f"no NAR card for {date} in {repo}")
    nkbest = _load_nkbest(repo, date)
    targets = _live_targets(cards, date)
    synthetic = None
    if not _date_in_archive(date):
        tmpdir = Path(tempfile.mkdtemp(prefix="foundation-card-"))
        synthetic = _synthetic_archive(cards, date, tmpdir)
    ns = _exec_chain_live(targets, synthetic)
    diag = ns["sns"]["ns"]
    mine = {}
    for race in diag["ns37"]["races"]:
        if race["date"] == date:
            mine.setdefault((race["track"], race["raceNumber"]), race)
    races = list(mine.values())
    _apply_live_deltas(ns, races, nkbest)
    _apply_v52_races(ns, races)
    out = {}
    for race in races:
        # The foundation's own chainOrder is computed WITHOUT
        # prodTop3: the generator's first stage does not exist
        # yet at foundation time.  The entry still declares
        # hasProdTop3 (below) so the generator adds its own
        # first-stage prodTop3 as a member when it deals.
        race["hasProd"] = False
        race["hasLink"] = False
        cand, _u = ns["cand37"](race)
        hs = race["horses"]
        if len(cand) < 2 or any(hs[i].get("nkBest") is None
                                for i in cand):
            continue
        order, cand, use4 = _order52(ns, race, with_link=False)
        order_link, _, _ = _order52(ns, race, with_link=True)
        if order is None:
            continue
        rid = (f"nar-{date}-{race['track']}-"
               f"{int(race['raceNumber']):02d}")
        out[rid] = {
            "track": race["track"],
            "raceNumber": int(race["raceNumber"]),
            "useLastGood": bool(use4),
            "hasProdTop3": True,
            "chainUsedLink": False,
            "candidates": [
                {"num": int(hs[i]["num"]),
                 "name": hs[i]["name"],
                 "best52": hs[i].get("best52"),
                 "recent52": hs[i].get("recent52"),
                 "rate34": hs[i].get("rate34"),
                 "lastGood37": hs[i].get("lastGood37"),
                 "nkBest": hs[i].get("nkBest")}
                for i in cand],
            "chainOrder": [int(hs[i]["num"]) for i in order],
            "chainOrderWithLink": (
                [int(hs[i]["num"]) for i in order_link]
                if order_link is not None else None),
        }
    return {"date": date, "form": "adopted-v52",
            "members": ["best52", "recent52", "rate34",
                        "lastGood37 (when useLastGood)", "nkBest",
                        "prodTop3 (when hasProdTop3; supplied by "
                        "the generator's first stage)"],
            "linkProb": "excluded (owner 2026-12-22)",
            "builtFrom": "live (day-pack card + nk_materials pack "
                         "over the chain history)",
            "races": out}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--live", action="store_true",
                    help="build a date outside the measurement "
                         "sample from the day's card + nk pack")
    ap.add_argument("--repo", default="",
                    help="keiba-predictor checkout holding the "
                         "packs (live path; default: this repo)")
    args = ap.parse_args()
    if args.live:
        repo = Path(args.repo) if args.repo else ROOT
        body = build_foundation_live(args.date, repo)
    else:
        body = build_foundation(args.date)
    out = Path(args.out) if args.out else OUT_DIR / f"{args.date}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(body, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print("FOUNDATION", args.date, "races", len(body["races"]),
          "->", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
