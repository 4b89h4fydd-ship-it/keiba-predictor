"""Research capture: horse equipment （馬具）, saved daily from 2026-12-04.

    python scripts/arvexq_research_equipment.py --date D

For every race of the date (race ids come from the already-collected
rewrite/data/nk_forward/<D>/{jra,nar}/race-entries.json), fetch the
netkeiba entry table （出馬表） with the same logged-in session as the
main collector and record, per horse, the equipment markers visible on
the page — blinker （ブリンカー） and menko （メンコ） in the first
instance — into rewrite/data/research/equipment/<D>.jsonl, plus a
diagnostics file <D>.diag.json (table headers seen, which detection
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
false when the entry table was parsed and nothing fired, and the row
is omitted (counted in diagnostics) when the table itself was not
found. First-time-blinker （初ブリンカー） judgement needs the
accumulated history plus past-race equipment, so it is a later
analysis step over this dataset, not something asserted at capture
time. Research-only: never fed to the oddsfree engine.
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


def _detect(row, header_blinker_idx, cells, texts) -> tuple[bool, bool, list[str]]:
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
        text = nk.clean_text(el.get_text(" ", strip=True)) if el.name in ("span", "td", "div") else ""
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


def capture(date: str, delay: float) -> int:
    import netkeiba_direct_collect as nk
    from bs4 import BeautifulSoup

    races = _race_ids(date)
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
            url = f"https://race.netkeiba.com/race/shutuba.html?race_id={race_id}"
            try:
                html = nk.fetch(session, url, referer=url)
            except Exception as exc:
                diag["errors"].append(f"{race_id}: {exc}")
                continue
            soup = BeautifulSoup(html, "html.parser")
            parsed = nk.parse_shutuba(html)
            roster = (parsed or {}).get("horses") or {}
            table = None
            for cand in soup.find_all("table"):
                rows = nk.table_rows(cand)
                if rows and any("馬名" in nk.clean_text(c.get_text(" ", strip=True))
                                for c in rows[0]):
                    table = cand
                    break
            if table is None:
                diag["racesNoTable"] += 1
                continue
            rows = nk.table_rows(table)
            header = [nk.clean_text(c.get_text(" ", strip=True)) for c in rows[0]]
            key = " | ".join(header)
            diag["headersSeen"][key] = diag["headersSeen"].get(key, 0) + 1
            header_blinker_idx = None
            for i, h in enumerate(header):
                if "ブリンカー" in h:
                    header_blinker_idx = i
            diag["racesParsed"] += 1
            for cells in rows[1:]:
                texts = [nk.clean_text(c.get_text(" ", strip=True)) for c in cells]
                number = None
                for c in cells:
                    if "Umaban" in (c.get("class") or []):
                        number = nk.horse_number_cell(
                            nk.clean_text(c.get_text(" ", strip=True)))
                        break
                if number is None:
                    continue
                row_tag = cells[0]
                while row_tag is not None and getattr(row_tag, "name", None) != "tr":
                    row_tag = row_tag.parent
                blinker, menko, markers = _detect(
                    row_tag, header_blinker_idx, cells, texts)
                for m in markers:
                    diag["patternsFired"][m] = diag["patternsFired"].get(m, 0) + 1
                diag["horses"] += 1
                diag["blinkerHorses"] += 1 if blinker else 0
                diag["menkoHorses"] += 1 if menko else 0
                fh.write(json.dumps({
                    "version": "arvexq-research-equipment-v1",
                    "date": date, "circuit": circuit, "race": race_id,
                    "horseNo": int(number),
                    "name": (roster.get(str(number)) or {}).get("name"),
                    "blinker": blinker, "menko": menko, "markers": markers,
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
