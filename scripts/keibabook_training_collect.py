"""Collect keibabook (p.keibabook.co.jp) training tables (調教) per race.

Owner order 2026-12-10: add keibabook's training data (中央 and 地方) to
the materials. Needs the member cookie (secret KEIBABOOK_COOKIES,
Cookie-Editor "Header String"). Keibabook's terms forbid bulk program
capture, so this goes slowly (one page every few seconds) and only
fetches the day list and one training page per race.

Output (private repo only; .gitignored here):
  rewrite/data/kb_forward/<YYYY-MM-DD>/training.json
  {"date", "races": {rid: {"kbId", "horses": {num: {...}}}}}
rid follows the app's ids: nar-YYYY-MM-DD-<場>-RR / jra-YYYY-MM-DD-<場>-RR.
"""
from __future__ import annotations

import argparse
import html as htmlmod
import json
import os
import re
import sys
import time

import requests

BASE = "https://p.keibabook.co.jp"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "rewrite", "data", "kb_forward")
JRA_TRACKS = ("札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都", "阪神", "小倉")
TIME_COLS = ("mile", "f7", "f6", "f5", "f4", "f3", "f1")
DELAY = float(os.environ.get("KB_DELAY", "3.0"))


def session() -> requests.Session:
    raw = os.environ.get("KEIBABOOK_COOKIES", "").strip()
    if raw.lower().startswith("cookie:"):
        raw = raw[7:].strip()
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ja"})
    kept = dropped = 0
    for part in raw.split(";"):
        if "=" not in part:
            continue
        k, v = part.strip().split("=", 1)
        try:
            (k + v).encode("latin-1")
        except UnicodeEncodeError:
            dropped += 1
            continue
        s.cookies.set(k.strip(), v.strip(), domain=".keibabook.co.jp")
        kept += 1
    print(f"KB_COOKIES kept={kept} dropped={dropped} "
          f"names={sorted(c.name for c in s.cookies)}")
    return s


_LAST_HEADERS = {}


def get(s, path: str) -> str:
    for attempt in range(3):
        try:
            r = s.get(BASE + path, timeout=30)
            _LAST_HEADERS.clear()
            _LAST_HEADERS.update(r.headers)
            r.encoding = "utf-8"
            time.sleep(DELAY)
            if r.status_code == 200:
                return r.text
            print("KB_HTTP", r.status_code, path)
        except requests.RequestException as exc:
            print("KB_ERR", path, exc)
        time.sleep(10 * (attempt + 1))
    return ""


def _txt(fragment: str) -> str:
    return htmlmod.unescape(re.sub(r"<[^>]+>", "", fragment or "")).strip()


def _cell(row: str, cls: str) -> str:
    m = re.search(r'<td class="%s"[^>]*>(.*?)</td>' % cls, row, re.S)
    return _txt(m.group(1)) if m else ""


def _num(x: str):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def parse_training(page: str) -> tuple[str | None, dict]:
    """(rid, {horse number: entry}) from one training page."""
    title = re.search(r"<title>(.*?)</title>", page, re.S)
    rid = None
    if title:
        m = re.search(r"(\d{4})年(\d+)月(\d+)日\s*(\D+?)(\d+)R", title.group(1))
        if m:
            y, mo, d, trk, rn = m.groups()
            trk = trk.strip()
            circ = "jra" if trk in JRA_TRACKS else "nar"
            rid = f"{circ}-{y}-{int(mo):02d}-{int(d):02d}-{trk}-{int(rn):02d}"
    horses = {}
    blocks = re.split(r'<table class="default cyokyo"', page)[1:]
    for b in blocks:
        num = re.search(r'<td class="umaban">\s*(\d+)\s*</td>', b)
        if not num:
            continue
        uma = re.search(r'umacd="(\d+)"[^>]*>([^<]*)<', b)
        top = b.split('<table class="cyokyodata"')[0]
        tanpyo = re.search(r'<td class="tanpyo">(.*?)</td>', top, re.S)
        arrow = re.search(r'<td class="yajirusi">(.*?)</td>', top, re.S)
        rows = []
        for kind, row in re.findall(r'<tr class="(time|oikiri|awase)">(.*?)</tr>', b, re.S):
            if kind == "awase":
                rows.append({"kind": "awase", "text": _txt(row)})
                continue
            tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            vals = [_txt(x) for x in tds]
            # mark, norite, tukihi, corse, baba, 1哩, 7F, 6F, 5F, 半哩, 3F, 1F, 回り位置, 脚色, 短評
            if len(vals) < 15:
                continue
            rows.append({"kind": kind, "mark": vals[0], "rider": vals[1],
                         "date": vals[2], "course": vals[3], "baba": vals[4],
                         **{c: _num(v) for c, v in zip(TIME_COLS, vals[5:12])},
                         "position": vals[12], "effort": vals[13], "note": vals[14]})
        seme = re.search(r"攻め解説.*?<td[^>]*>(.*?)</td>", b, re.S)
        horses[int(num.group(1))] = {
            "kbUma": uma.group(1) if uma else None,
            "name": _txt(uma.group(2)) if uma else None,
            "summary": _txt(tanpyo.group(1)) if tanpyo else "",
            "arrow": _txt(arrow.group(1)) if arrow else "",
            "semeKaisetsu": _txt(seme.group(1)) if seme else "",
            "rows": rows,
        }
    return rid, horses


_MARK = {"◎": 5, "○": 4, "▲": 3, "△": 2, "☆": 1, "注": 1, "×": 1}


def _cells(row: str) -> list[tuple[str, str]]:
    out = []
    for attrs, inner in re.findall(r"<t[dh]([^>]*)>(.*?)</t[dh]>", row, re.S):
        cls = re.search(r'class="([^"]*)"', attrs)
        out.append((cls.group(1) if cls else "", re.sub(r"\s+", "", _txt(inner))))
    return out


def parse_card(page: str) -> dict:
    """出馬表: the reporters' marks (and CPU on 中央), 短評, レイティング."""
    tb = re.search(r'<table class="default syutuba width100".*?</table>', page, re.S)
    if not tb:
        return {}
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tb.group(0), re.S)
    if not rows:
        return {}
    head = _cells(rows[0])
    mark_names = [t for c, t in head if c == "tmyoso" and t not in ("My印",)]
    out = {}
    for r in rows[1:]:
        c = _cells(r)
        nums = [t for cls, t in c if cls == "umaban"]
        if not nums or not nums[0].isdigit():
            continue
        i = [k for k, (cls, _) in enumerate(c) if cls == "umaban"][0]
        marks = [t for _, t in c[i + 2:i + 2 + len(mark_names)]]
        h = {"marks": dict(zip(mark_names, marks))}
        tanpyo = [t for cls, t in c if cls == "left" and t and not re.search(r"\d", t)]
        if "短評" in [t for _, t in head] and len(tanpyo) >= 3:
            h["tanpyo"] = tanpyo[-1]
        out[int(nums[0])] = h
    return out


def parse_danwa(page: str) -> dict:
    tb = re.search(r'<table class="default danwa".*?</table>', page, re.S)
    out = {}
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", tb.group(0) if tb else "", re.S):
        c = _cells(r)
        nums = [t for cls, t in c if cls == "umaban"]
        if not nums or not nums[0].isdigit():
            continue
        text = c[-1][1] if c else ""
        m = re.match(r"^([◎○▲△☆×注])", text)
        out[int(nums[0])] = {"danwaMark": m.group(1) if m else "", "danwa": text}
    return out


def parse_cpu(page: str) -> dict:
    """中央 CPU page: CPU mark, rating, factor marks, speed figures."""
    tb = re.search(r'<table class="default cpu width100".*?</table>', page, re.S)
    out = {}
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", tb.group(0) if tb else "", re.S):
        c = _cells(r)
        nums = [t for cls, t in c if cls == "umaban"]
        if not nums or not nums[0].isdigit():
            continue
        i = [k for k, (cls, _) in enumerate(c) if cls == "umaban"][0]
        v = [t for _, t in c[i + 1:]]
        # CPU, 馬名, 騎手, レイティング, ダ|ト, 血統, 距離, 前走, 調教, 実績, 速度 最高, 3前, 2前, 前走 ...
        if len(v) < 14:
            continue
        out[int(nums[0])] = {"cpu": v[0], "rating": _num(v[3]),
                             "factors": dict(zip(("surface", "blood", "distance", "last", "training", "record"), v[4:10])),
                             "speedMax": _num(v[10]), "speed3": _num(v[11]), "speed2": _num(v[12]), "speed1": _num(v[13])}
    return out


def collect_card(s, circ: str, kid: str) -> dict:
    key = "chihou" if circ == "nar" else "cyuou"
    page = get(s, f"/{key}/syutuba/{kid}")
    card = parse_card(page)
    if any(v == "※" for h in card.values()
           for k, v in (h.get("marks") or {}).items() if k != "本紙"):
        # Every marks cell came back as the placeholder: save the raw
        # page once per run so the masking can be inspected later
        # (2026-12-13: collect runs received masked pages while
        # single-page probe fetches of the same URLs were complete).
        try:
            dbg = os.path.join(OUT, "probe")
            os.makedirs(dbg, exist_ok=True)
            dst = os.path.join(dbg, "collect_masked_syutuba.html")
            if not globals().get("_MASKED_SAVED"):
                globals()["_MASKED_SAVED"] = True
                with open(dst, "w", encoding="utf-8") as f:
                    f.write(page)
                with open(os.path.join(
                        dbg, "collect_masked_headers.json"),
                        "w", encoding="utf-8") as f:
                    json.dump(dict(_LAST_HEADERS), f, ensure_ascii=False)
                print("KB_MASKED_PAGE_SAVED", kid, "bytes", len(page),
                      "hoshi", page.count("※"))
        except OSError as exc:
            print("KB_MASKED_SAVE_ERR", exc)
    dan = parse_danwa(get(s, f"/{key}/danwa/{1 if circ == 'nar' else 0}/{kid}"))
    cpu = parse_cpu(get(s, f"/cyuou/cpu/{kid}")) if circ == "jra" else {}
    out = {}
    for n in set(card) | set(dan) | set(cpu):
        h = {}
        h.update(card.get(n) or {})
        h.update(dan.get(n) or {})
        if n in cpu:
            h["cpuPage"] = cpu[n]
        out[n] = h
    return out


def collect_day(s, date: str, circuits: list[str], extra: bool = False) -> dict:
    ymd = date.replace("-", "")
    out = {"date": date, "races": {}}
    for circ in circuits:
        key = "chihou" if circ == "nar" else "cyuou"
        day = get(s, f"/{key}/nittei/{ymd}")
        ids = sorted(set(re.findall(rf'href="/{key}/syutuba/(\d+)"', day)))
        print("KB_DAY", date, circ, "races", len(ids))
        for kid in ids:
            path = f"/chihou/cyokyo/1/0/{kid}" if circ == "nar" else f"/cyuou/cyokyo/0/0/{kid}"
            page = get(s, path)
            rid, horses = parse_training(page)
            if not rid or not rid.startswith(circ) or not rid[4:14] == date:
                continue
            if "帯広" in rid or "ばんえい" in rid:
                continue
            out["races"][rid] = {"kbId": kid, "horses": horses}
            if extra:
                out["races"][rid]["card"] = collect_card(s, circ, kid)
            rows = sum(len(h["rows"]) for h in horses.values())
            print("KB_RACE", rid, "horses", len(horses), "rows", rows)
    return out


def _filled(v) -> bool:
    return v not in (None, "", {}, [])


def _marks_filled(marks) -> bool:
    """True when a marks dict holds at least one real reporter's mark.
    Before the tables are published keibabook serves "※" in every
    marks cell; that placeholder is not a mark (the original engine
    also drops ※), so a card whose marks are all ※ must not replace
    real marks saved earlier - on 2026-12-12 the race-day morning run
    did exactly that and every reporter's mark was lost."""
    if not isinstance(marks, dict):
        return False
    return any(str(m).strip() not in ("", "※") for m in marks.values())


def _merge_card(old: dict, new: dict) -> dict:
    """Per horse and per field: a value only replaces an earlier one
    when it is not empty (a later fetch that comes back blank keeps
    what was already saved).  Marks are stricter: an all-※ marks dict
    (tables not published yet) never replaces real marks.

    Keys are normalised to int first: the saved JSON round-trip turns
    horse numbers into strings while a fresh parse produces ints, and
    merging "1" with 1 as if they were different horses wrote
    duplicate keys into training.json - whichever copy a JSON reader
    kept was arbitrary, so stale all-※ marks survived four
    re-collects on 2026-12-13 that had actually fetched the real
    marks (single-page probe fetches of the same URLs were complete
    all along)."""
    def norm(d):
        out = {}
        for k, v in (d or {}).items():
            try:
                out[int(k)] = v
            except (TypeError, ValueError):
                out[k] = v
        return out
    old, new = norm(old), norm(new)
    out = {}
    for n in set(old) | set(new):
        h = dict(old.get(n) or {})
        for k, v in (new.get(n) or {}).items():
            if k == "marks" and not _marks_filled(v) \
                    and _marks_filled(h.get("marks")):
                continue
            if _filled(v) or k not in h:
                h[k] = v
        out[n] = h
    return out


def merge_day(old: dict, new: dict) -> dict:
    """2026-12-12: the race-day morning run re-fetched the day and the
    training pages came back empty, overwriting the full tables saved
    the evening before (all 36 中央 races lost their 調教 and marks).
    A race keeps its earlier training table unless the new fetch has at
    least as many horses with rows, and races missing from the new
    fetch are kept."""
    races = dict((old or {}).get("races") or {})
    for rid, nr in (new.get("races") or {}).items():
        orace = races.get(rid)
        if not orace:
            races[rid] = nr
            continue
        def score(r):
            hs = r.get("horses") or {}
            return (sum(1 for h in hs.values() if h.get("rows")), len(hs))
        merged = dict(orace)
        if score(nr) >= score(orace):
            merged["horses"] = nr.get("horses") or {}
        else:
            print("KB_KEPT", rid, "old", score(orace), "new", score(nr))
        if "kbId" in nr:
            merged["kbId"] = nr["kbId"]
        if "card" in nr or "card" in orace:
            merged["card"] = _merge_card(orace.get("card") or {}, nr.get("card") or {})
        races[rid] = merged
    return {**new, "races": races}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", required=True, help="comma-separated YYYY-MM-DD")
    ap.add_argument("--circuits", default="nar,jra")
    ap.add_argument("--skip-existing", action="store_true")
    ap.add_argument("--extra", action="store_true",
                    help="also the 出馬表 marks, 厩舎の話 and (中央) CPU page")
    a = ap.parse_args()
    s = session()
    circuits = [c for c in a.circuits.split(",") if c]
    partial_dates = []
    for date in [d.strip() for d in a.dates.split(",") if d.strip()]:
        path = os.path.join(OUT, date, "training.json")
        if a.skip_existing and os.path.exists(path):
            print("KB_SKIP", date)
            continue
        body = collect_day(s, date, circuits, a.extra)
        if not body["races"]:
            print("KB_EMPTY", date)
            continue
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    old = json.load(f)
                body = merge_day(old, body)
            except (OSError, ValueError) as exc:
                print("KB_MERGE_SKIP", date, exc)
        with_rows = sum(1 for r in body["races"].values()
                        for h in r["horses"].values() if h["rows"])
        total = sum(len(r["horses"]) for r in body["races"].values())
        print("KB_SAVED", date, "races", len(body["races"]), "horses", total, "with_training", with_rows)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(body, f, ensure_ascii=False)
        # Alarm (2026-12-13): a JRA date whose saved tables still have
        # no training rows and no real marks is the partial pre-publication
        # shape that withheld every 中央 original on 2026-12-13.  The file
        # is saved (and pushed by the workflow's always() step); the run
        # itself is marked failed so the breakage is visible instead of
        # silently becoming the morning's missing marks.  NAR-only dates
        # never alarm: keibabook publishes no 地方 training tables.
        jra_races = [r for rid, r in body["races"].items()
                     if rid.startswith("jra-")]
        if jra_races:
            real_marks = any(
                _marks_filled(h.get("marks"))
                for r in jra_races for h in (r.get("card") or {}).values())
            if not with_rows and not real_marks:
                partial_dates.append(date)
                print("KB_PARTIAL", date,
                      "JRA tables look unpublished (no training rows, "
                      "no real marks); saved as-is, will re-collect")
    if partial_dates:
        print("::error::競馬ブック材料が部分版のまま保存されました:",
              ",".join(partial_dates))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
