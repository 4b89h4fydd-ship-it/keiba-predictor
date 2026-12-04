"""Research capture: horse equipment （馬具）, saved daily from 2026-12-04.

    python scripts/arvexq_research_equipment.py --date D

For every race of the date (race ids come from the already-collected
rewrite/data/nk_forward/<D>/{jra,nar}/race-entries.json), fetch the
netkeiba entry table （出馬表， PC host per circuit, the same page the
main collector reads; the SP page is tried as a second source when the
PC page shows no equipment marker at all) with the logged-in session
and record, per horse, the equipment markers visible on the page —
blinker （ブリンカー） and menko （メンコ） in the first instance —
into rewrite/data/research/equipment/<D>.jsonl, plus a diagnostics
file <D>.diag.json (table headers seen per host, which detection
patterns fired, per-circuit counts) so the capture can be audited
against the real page markup.

Detection is deliberately multi-pattern, because the exact markup is
an observed property of the page, not a documented API:
  * a header cell naming the equipment （ブリンカー column)
  * any element in the horse's row whose class mentions "blink"
  * any element whose title/alt mentions ブリンカー
  * a standalone "B" icon cell in the row
  * the literal words ブリンカー / メンコ in the row
`blinker`/`menko` are true only when a pattern fired for that horse,
false when the entry table was parsed and nothing fired. First-time
blinker （初ブリンカー） judgement needs the accumulated history plus
past-race equipment, so it is a later analysis step over this dataset,
not something asserted at capture time. Research-only: never fed to
the oddsfree engine.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESEARCH = os.path.join(ROOT, "rewrite", "data", "research")
FORWARD = os.path.join(ROOT, "rewrite", "data", "nk_forward")
PC_HOST = {"jra": "race.netkeiba.com", "nar": "nar.netkeiba.com"}
SP_HOST = {"jra": "race.sp.netkeiba.com", "nar": "nar.sp.netkeiba.com"}


def _race_ids(date: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for circuit in ("jra", "nar"):
        path = os.path.join(FORWARD, date, circuit, "race-entries.json")
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        for race_id in (data.get("races") or {}).keys():
            out.append((circuit, race_id))
    return out


def _detect(row, header_blinker_idx, texts) -> tuple[bool, bool, list[str]]:
    import netkeiba_direct_collect as nk

    markers: list[str] = []
    blinker = False
    menko = False
    row_text = " ".join(texts)
    if header_blinker_idx is not None and len(texts) > header_blinker_idx:
        cell = texts[header_blinker_idx]
        if cell and cell not in ("-", "－", "なし"):
            blinker = True
            markers.append("blinker-column")
    if row is not None:
        for el in row.find_all(True):
            cls = " ".join(el.get("class") or [])
            title = (el.get("title") or "") + (el.get("alt") or "")
            if re.search(r"blink", cls, re.I):
                blinker = True
                markers.append("class-blink")
            if "ブリンカー" in title:
                blinker = True
                markers.append("title-blinker")
            if "メンコ" in title:
                menko = True
                markers.append("title-menko")
            if el.name in ("span", "td", "div"):
                text = nk.clean_text(el.get_text(" ", strip=True))
                if text == "B" and re.search(r"icon|mark|blink", cls, re.I):
                    blinker = True
                    markers.append("b-icon")
    if "ブリンカー" in row_text:
        blinker = True
        markers.append("text-blinker")
    if "メンコ" in row_text:
        menko = True
        markers.append("text-menko")
    return blinker, menko, sorted(set(markers))


def _parse_page(html: str, diag: dict, host_kind: str):
    """Parse one shutuba page -> {horseNo: (blinker, menko, markers)} or None."""
    import netkeiba_direct_collect as nk
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    table = None
    for cand in soup.find_all("table"):
        rows = nk.table_rows(cand)
        if rows and any("馬名" in nk.clean_text(c.get_text(" ", strip=True))
                        for c in rows[0]):
            table = cand
            break
    if table is None:
        return None
    rows = nk.table_rows(table)
    header = [nk.clean_text(c.get_text(" ", strip=True)) for c in rows[0]]
    key = " | ".join(header)
    seen = diag.setdefault("headersSeen", {})
    seen[f"{host_kind}:{key}"] = seen.get(f"{host_kind}:{key}", 0) + 1
    squashed = [h.replace(" ", "").replace("　", "") for h in header]
    no_idx = squashed.index("馬番") if "馬番" in squashed else None
    header_blinker_idx = None
    for i, h in enumerate(header):
        if "ブリンカー" in h:
            header_blinker_idx = i
    out: dict[int, tuple[bool, bool, list[str]]] = {}
    for cells in rows[1:]:
        texts = [nk.clean_text(c.get_text(" ", strip=True)) for c in cells]
        number = None
        if no_idx is not None and len(texts) > no_idx:
            number = nk.horse_number_cell(texts[no_idx])
        if number is None:
            for t in texts[:2]:
                number = nk.horse_number_cell(t)
                if number is not None:
                    break
        if number is None:
            continue
        row_tag = cells[0]
        while row_tag is not None and getattr(row_tag, "name", None) != "tr":
            row_tag = row_tag.parent
        out[int(number)] = _detect(row_tag, header_blinker_idx, texts)
        samples = diag.setdefault("sampleRows", [])
        if len(samples) < 3 and row_tag is not None:
            samples.append(str(row_tag)[:1500])
        if row_tag is not None:
            icons = diag.setdefault("iconClasses", {})
            for el in row_tag.find_all(True):
                for cls in el.get("class") or []:
                    if "con_" in cls or cls.startswith("Icon"):
                        icons[cls] = icons.get(cls, 0) + 1
    return out


GEAR_TERMS = ("ブリンカー", "メンコ", "シャドーロール", "チークピーセス", "バンテージ")


def _comment_gear(date: str) -> dict[tuple[str, int], list[str]]:
    """Stable comments mentioning gear, per (race_id, horseNo).

    The entry table does not expose equipment (verified 2026-12-04),
    but the collected stable comments (JRA only; NAR has no comment
    pages) sometimes mention it — e.g. 片ブリンカーの効果. A mention
    is recorded verbatim as a research signal; it is NOT proof of
    today's equipment (the comment may describe the previous race).
    """
    out: dict[tuple[str, int], list[str]] = {}
    for circuit in ("jra", "nar"):
        path = os.path.join(FORWARD, date, circuit, "stable-comments.json")
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        for race_id, race in (data.get("races") or {}).items():
            for no, horse in ((race or {}).get("horses") or {}).items():
                comment = (horse or {}).get("comment") or ""
                terms = sorted({t for t in GEAR_TERMS if t in comment})
                if terms:
                    try:
                        out[(race_id, int(no))] = terms
                    except ValueError:
                        continue
    return out


def capture(date: str, delay: float) -> int:
    import netkeiba_direct_collect as nk

    races = _race_ids(date)
    comment_gear = _comment_gear(date)
    out_dir = os.path.join(RESEARCH, "equipment")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{date}.jsonl")
    diag = {
        "version": "arvexq-research-equipment-diag-v1", "date": date,
        "racesPlanned": len(races), "racesParsed": 0, "racesNoTable": 0,
        "horses": 0, "blinkerHorses": 0, "menkoHorses": 0,
        "headersSeen": {}, "patternsFired": {}, "errors": [],
    }
    if not races:
        print(f"EQUIPMENT_SKIP no race-entries for {date}")
        open(out_path, "w").close()
        with open(os.path.join(out_dir, f"{date}.diag.json"), "w", encoding="utf-8") as fh:
            json.dump(diag, fh, ensure_ascii=False, indent=1)
        return 0
    session = nk.login()
    with open(out_path, "w", encoding="utf-8") as fh:
        for circuit, race_id in races:
            roster = {}
            try:
                entries_path = os.path.join(FORWARD, date, circuit, "race-entries.json")
                with open(entries_path, encoding="utf-8") as ef:
                    roster = ((json.load(ef).get("races") or {}).get(race_id) or {}).get("horses") or {}
            except (OSError, ValueError):
                roster = {}
            found: dict[int, tuple[bool, bool, list[str]]] | None = None
            for host_kind, host in (("pc", PC_HOST[circuit]), ("sp", SP_HOST[circuit])):
                url = f"https://{host}/race/shutuba.html?race_id={race_id}"
                try:
                    html = nk.fetch(session, url, referer=url)
                except Exception as exc:
                    diag["errors"].append(f"{race_id} {host_kind}: {exc}")
                    continue
                parsed = _parse_page(html, diag, host_kind)
                if parsed is None:
                    continue
                if found is None:
                    found = parsed
                else:
                    for no, (b, m, mk) in parsed.items():
                        pb, pm, pmk = found.get(no, (False, False, []))
                        found[no] = (pb or b, pm or m,
                                     sorted(set(pmk) | {f"{host_kind}:{x}" for x in mk}))
                # The SP page is only a fallback: stop once any marker fired.
                if any(b or m for b, m, _ in (found or {}).values()):
                    break
                time.sleep(delay)
            if not found:
                diag["racesNoTable"] += 1
                continue
            diag["racesParsed"] += 1
            for no in sorted(found):
                blinker, menko, markers = found[no]
                for m in markers:
                    base = m.split(":", 1)[-1] if m.startswith(("pc:", "sp:")) else m
                    diag["patternsFired"][base] = diag["patternsFired"].get(base, 0) + 1
                diag["horses"] += 1
                diag["blinkerHorses"] += 1 if blinker else 0
                diag["menkoHorses"] += 1 if menko else 0
                mentions = comment_gear.get((race_id, no), [])
                if mentions:
                    diag["commentGearHorses"] = diag.get("commentGearHorses", 0) + 1
                fh.write(json.dumps({
                    "version": "arvexq-research-equipment-v1",
                    "date": date, "circuit": circuit, "race": race_id,
                    "horseNo": no,
                    "name": (roster.get(str(no)) or {}).get("name"),
                    "blinker": blinker, "menko": menko, "markers": markers,
                    "commentGear": mentions,
                }, ensure_ascii=False, separators=(",", ":")) + "\n")
            time.sleep(delay)
    with open(os.path.join(out_dir, f"{date}.diag.json"), "w", encoding="utf-8") as fh:
        json.dump(diag, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"date": date, "equipment_races": diag["racesParsed"],
                      "horses": diag["horses"],
                      "blinker": diag["blinkerHorses"]}, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--delay-sec", type=float, default=0.3)
    a = ap.parse_args()
    return capture(a.date, a.delay_sec)


if __name__ == "__main__":
    sys.exit(main())
