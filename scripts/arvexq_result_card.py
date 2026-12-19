"""Render the night results card (one PNG per circuit) for X posts.

Layout follows the account's earlier result images: one green-headed table
per venue with 発走 / R / ◎○▲△☆ (finish badge next to placed horses) /
結果1-2-3着 / 本線 (的中 when any of that race's published recommended bets
paid out).

  python scripts/arvexq_result_card.py --date 2026-12-02
writes arvexq/ui/static/api-static/result-card/<date>-<nar|jra>.png
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = os.path.join(ROOT, "arvexq", "ui", "static", "api-static")
OUT = os.path.join(API, "result-card")
MARKS = ["◎", "○", "▲", "△", "☆"]
S = 2  # supersampling

GREEN = (46, 125, 50)
HEAD_BG = (226, 230, 228)
ROW_ALT = (243, 245, 244)
INK = (40, 40, 40)
MUTED = (150, 150, 150)
MARK_INK = {"◎": (214, 51, 108), "○": (60, 60, 60), "▲": (60, 60, 60), "△": (60, 60, 60), "☆": (60, 60, 60)}
BADGE = {1: (220, 38, 38), 2: (37, 99, 235), 3: (22, 163, 74)}
HIT = (214, 51, 108)

COLS = [("発走", 80), ("R", 60), ("◎", 105), ("○", 105), ("▲", 105), ("△", 105), ("☆", 105), ("結果1-2-3着", 150), ("本線", 85)]
WIDTH = sum(w for _, w in COLS) + 20
ROW_H, HEAD_H, TITLE_H, GAP = 34, 26, 44, 14

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    cands = FONT_CANDIDATES if bold else FONT_CANDIDATES[1:2] + FONT_CANDIDATES
    for path in cands:
        if os.path.exists(path):
            # index 0 of the CJK collection is the JP face
            return ImageFont.truetype(path, size * S, index=0)
    raise SystemExit("Noto Sans CJK not found (apt-get install fonts-noto-cjk)")


def _payout_hit(result: dict, bets: list) -> bool:
    ordered = {"単勝", "馬単", "3連単"}
    for b in bets or []:
        kind = b.get("kind")
        for combo in b.get("combos") or []:
            want = [int(x) for x in combo]
            if kind not in ordered:
                want = sorted(want)
            for p in result.get("payouts") or []:
                if p.get("type") != kind:
                    continue
                got = [int(x) for x in "".join(c if c.isdigit() else " " for c in str(p.get("combination", ""))).split()]
                if kind not in ordered:
                    got = sorted(got)
                if got == want and (p.get("amount") or 0) > 0:
                    return True
    return False


def posted_marks(date: str) -> dict:
    """Marks as posted on X/note that morning, where the app re-issued a
    race later (api-static/posted-marks/<date>.json): results are scored on
    what was said publicly."""
    try:
        return json.load(open(os.path.join(API, "posted-marks", f"{date}.json"), encoding="utf-8")).get("races") or {}
    except (OSError, ValueError):
        return {}


def races_for(date: str, circuit: str) -> dict:
    by_venue: dict = {}
    posted = posted_marks(date)
    for path in sorted(glob.glob(os.path.join(API, "race", f"{circuit}-{date}-*.json"))):
        try:
            d = json.load(open(path, encoding="utf-8"))["detail"]
        except Exception:
            continue
        res = d.get("result") or {}
        if d.get("id") in posted:
            d = {**d, **{k: v for k, v in posted[d["id"]].items() if k in ("predictionMarks", "recommendedBets")}}
        marks = {m["mark"]: int(m["horseNumber"]) for m in d.get("predictionMarks") or [] if m.get("mark") in MARKS}
        if "◎" not in marks or "確定" not in str(res.get("status", "")) or not res.get("finishers"):
            continue
        fin = {int(f["horseNumber"]): f.get("finish") for f in res["finishers"] if f.get("horseNumber") is not None}
        # Horses the result accounts for as non-finishers （取消・
        # 除外・中止）: a marked horse with no placing gets its
        # reason printed next to the mark instead of a finish badge,
        # so the cell never reads as a plain miss.
        nonfin = {}
        for nf in res.get("nonFinishers") or []:
            if isinstance(nf, dict) and nf.get("horseNumber") is not None:
                label = str(nf.get("finishLabel") or nf.get("status") or "")
                if label:
                    nonfin[int(nf["horseNumber"])] = label
        top = [str(f["horseNumber"]) for f in sorted(res["finishers"], key=lambda f: f.get("finish") or 99)[:3]]
        by_venue.setdefault(d.get("track"), []).append({
            "no": int(d.get("raceNumber") or 0), "start": d.get("startTime") or "",
            "marks": marks, "fin": fin, "nonfin": nonfin, "top": "-".join(top),
            "bets": bool(d.get("recommendedBets")), "hit": _payout_hit(res, d.get("recommendedBets")),
        })
    for v in by_venue.values():
        v.sort(key=lambda r: r["no"])
    return by_venue


PICK_COLS = [("発走", 80), ("R", 60), ("◎", 105), ("○", 105), ("▲", 105), ("△", 105), ("☆", 105), ("レース", 235)]


def picks_for(date: str, circuit: str) -> dict:
    """Pre-race marks (no results) for the morning card."""
    by_venue: dict = {}
    posted = posted_marks(date)
    for path in sorted(glob.glob(os.path.join(API, "race", f"{circuit}-{date}-*.json"))):
        try:
            d = json.load(open(path, encoding="utf-8"))["detail"]
        except Exception:
            continue
        if d.get("id") in posted:
            d = {**d, "predictionMarks": posted[d["id"]]["predictionMarks"]}
        marks = {m["mark"]: int(m["horseNumber"]) for m in d.get("predictionMarks") or [] if m.get("mark") in MARKS}
        if "◎" not in marks:
            # Fall back to the original (fourPillar) marks: on days when the
            # market marks were never attached to the race file (e.g.
            # 2026-12-19 NAR, predictionStatus=disabled all day), the
            # researched/original marks are the only marks that were ever
            # published for the race, and the card must still come out.
            grouped: dict = {}
            for h in (d.get("fourPillar") or {}).get("horses") or []:
                m = h.get("mark")
                if m in MARKS and h.get("horseNumber") is not None:
                    grouped.setdefault(m, []).append(int(h["horseNumber"]))
            marks = {m: (nums[0] if len(nums) == 1 else "・".join(str(n) for n in nums))
                     for m, nums in grouped.items()}
        if "◎" not in marks:
            continue
        title = str(d.get("title") or "")
        import re
        base = re.sub(r"第[0-9０-９]+回", "", title)
        base = re.sub(r"[（(].*?[)）]", "", base).strip()
        short = re.split(r"[ＡＢＣA-C][０-９0-9]|[ＡＢＣA-C]級|[0-9０-９]歳|[０-９0-9]上|未勝利|新馬|オープン|重賞|選抜|[ＪJ]－?[ＰP][ＬL]", base)[0].strip(" 　・")
        if "重賞" in title:
            short = (short + "（重賞）") if short else "重賞"
        by_venue.setdefault(d.get("track"), []).append({
            "no": int(d.get("raceNumber") or 0), "start": d.get("startTime") or "",
            "marks": marks, "fin": {}, "name": short[:12],
        })
    for v in by_venue.values():
        v.sort(key=lambda r: r["no"])
    return by_venue


def render(date: str, by_venue: dict, path: str, picks: bool = False) -> None:
    n_rows = sum(len(v) for v in by_venue.values())
    height = len(by_venue) * (TITLE_H + HEAD_H + GAP) + n_rows * ROW_H + 10
    img = Image.new("RGB", (WIDTH * S, height * S), "white")
    dr = ImageDraw.Draw(img)
    f_title, f_head, f_cell, f_badge = font(19, True), font(11), font(15), font(10, True)
    x0, y = 10, 0
    cols = PICK_COLS if picks else COLS
    for venue, rows in by_venue.items():
        dr.rounded_rectangle([x0 * S, y * S, (WIDTH - 10) * S, (y + TITLE_H + 6) * S], radius=12 * S, fill=GREEN)
        dr.text(((x0 + 16) * S, (y + TITLE_H / 2) * S), f"ARVEXQ {date} {venue} {'予想' if picks else '結果'}", font=f_title, fill="white", anchor="lm")
        y += TITLE_H
        dr.rectangle([x0 * S, y * S, (WIDTH - 10) * S, (y + HEAD_H) * S], fill=HEAD_BG)
        x = x0
        for name, w in cols:
            dr.text(((x + 14) * S, (y + HEAD_H / 2) * S), name, font=f_head, fill=MUTED, anchor="lm")
            x += w
        y += HEAD_H
        for i, r in enumerate(rows):
            if i % 2:
                dr.rectangle([x0 * S, y * S, (WIDTH - 10) * S, (y + ROW_H) * S], fill=ROW_ALT)
            cy = (y + ROW_H / 2) * S
            x = x0
            for name, w in cols:
                tx = (x + 14) * S
                if name == "発走":
                    dr.text((tx, cy), r["start"], font=f_cell, fill=INK, anchor="lm")
                elif name == "R":
                    dr.text((tx, cy), f"{r['no']}R", font=f_cell, fill=INK, anchor="lm")
                elif name in MARKS:
                    num = r["marks"].get(name)
                    if num is not None:
                        label = f"{name}{num}"
                        dr.text((tx, cy), label, font=f_cell, fill=MARK_INK[name], anchor="lm")
                        place = r["fin"].get(num)
                        if place in BADGE:
                            bx = tx + dr.textlength(label, font=f_cell) + 4 * S
                            rad = 8 * S
                            dr.ellipse([bx, cy - rad, bx + 2 * rad, cy + rad], fill=BADGE[place])
                            dr.text((bx + rad, cy), str(place), font=f_badge, fill="white", anchor="mm")
                        else:
                            note = (r.get("nonfin") or {}).get(num)
                            if note:
                                bx = tx + dr.textlength(label, font=f_cell) + 4 * S
                                dr.text((bx, cy), note, font=f_badge, fill=MUTED, anchor="lm")
                elif name == "レース":
                    dr.text((tx, cy), r.get("name", ""), font=f_cell, fill=INK, anchor="lm")
                elif name == "結果1-2-3着":
                    dr.text((tx, cy), r["top"], font=f_cell, fill=HIT, anchor="lm")
                elif name == "本線":
                    if not r["bets"]:
                        dr.text((tx, cy), "—", font=f_cell, fill=MUTED, anchor="lm")
                    elif r["hit"]:
                        dr.text((tx, cy), "的中", font=f_cell, fill=HIT, anchor="lm")
                    else:
                        dr.text((tx + 8 * S, cy), "×", font=f_cell, fill=MUTED, anchor="lm")
                x += w
            y += ROW_H
        y += GAP
    img = img.resize((WIDTH * 3 // 2, height * 3 // 2), Image.LANCZOS)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, optimize=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--picks", action="store_true", help="morning card: marks only")
    ap.add_argument("--force", action="store_true", help="render even with races still to settle")
    a = ap.parse_args()
    made = []
    if not a.picks and not a.force:
        # the card goes out once with the night post: wait for the whole day
        import datetime as _dt
        jst = (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=9)).strftime("%H:%M")
        pending = []
        for path in glob.glob(os.path.join(API, "race", f"*-{a.date}-*.json")):
            try:
                d = json.load(open(path, encoding="utf-8"))["detail"]
            except Exception:
                continue
            if d.get("predictionMarks") and "確定" not in str((d.get("result") or {}).get("status", "")):
                pending.append(os.path.basename(path))
        if pending and jst < "21:35":
            print(json.dumps({"waiting": len(pending), "first": sorted(pending)[:3]}, ensure_ascii=False))
            return 0
    for circuit in ("nar", "jra"):
        by_venue = picks_for(a.date, circuit) if a.picks else races_for(a.date, circuit)
        if not by_venue:
            continue
        path = os.path.join(a.out, f"{a.date}-{circuit}{'-picks' if a.picks else ''}.png")
        render(a.date, by_venue, path, picks=a.picks)
        made.append({"circuit": circuit, "venues": list(by_venue), "races": sum(len(v) for v in by_venue.values()), "path": path})
    print(json.dumps(made, ensure_ascii=False))
    # Never skip a circuit silently: if race files for the date exist but
    # no card came out, the night post attaches a dead URL and nobody
    # notices (2026-12-19 NAR). Fail loudly instead.
    made_circuits = {m["circuit"] for m in made}
    missing = [c for c in ("nar", "jra")
               if c not in made_circuits
               and glob.glob(os.path.join(API, "race", f"{c}-{a.date}-*.json"))]
    if missing:
        print(json.dumps({"error": "no card produced for circuits with races", "circuits": missing}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
