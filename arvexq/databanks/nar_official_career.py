"""Date-bound career start counts for NAR runners from the NAR official site.

Added 2026-12-11: db.netkeiba.com answers every GitHub runner request with
HTTP 403 (any cookie, any user agent), so the netkeiba career-total source
has emitted nothing since 12/10.  keiba.go.jp publishes the same proof:

* the official race card (DebaTable) links each runner to its registered
  horse id (k_lineageLoginCode), so identity needs no name search;
* RaceHorseInfo prints the lifetime total (生涯成績 生涯 ... 合計, JRA runs
  included);
* HorseMarkInfo lists every run, JRA runs included.

Evidence is emitted only when the total equals the starts the listing
shows (取消・除外・取止 rows are not starts), and every past run already
known for the horse appears in the listing.  The pre-race start dates are
then taken from that complete listing, so the count is bound to the race
date, not the fetch date.  The listing's rows are also returned as past
runs, as the netkeiba source did.
"""
from __future__ import annotations

import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from arvexq.ingest.full_career import date_key, merge_career

SOURCE = "nar_official_career"
BASE = "https://www.keiba.go.jp/KeibaWeb/"
BABA_CODES = {"帯広": "03", "盛岡": "10", "水沢": "11", "浦和": "18", "船橋": "19",
              "大井": "20", "川崎": "21", "金沢": "22", "笠松": "23", "名古屋": "24",
              "園田": "27", "姫路": "28", "高知": "31", "佐賀": "32", "門別": "36"}
_NOT_STARTED = ("取", "除", "不")   # 取消・除外・取止・不成立: not a start
_NON_FINISH = ("中", "失")          # 競走中止・失格: a start without a placing
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

_cache: "OrderedDict[str, tuple[float, str]]" = OrderedDict()
_cache_lock = threading.Lock()
_CACHE_MAX = 2000


_net_lock = threading.Lock()
_last_request = [0.0]
_MIN_INTERVAL_SEC = 0.35
_RETRY_WAITS_SEC = (3.0, 10.0, 30.0)
_fail_streak = [0]
_pause_until = [0.0]


def _polite_get(url: str, timeout: float) -> str:
    """One request at a time, spaced out, retried with growing waits.

    2026-12-11: the first heavy run (485 runners, parallel workers) got
    HTTP 404 for every page after the first ~250 runners; the same pages
    answer 200 when requested one by one, so keiba.go.jp throttles bursts
    this way.  The last error still propagates, so a failure stays
    visible in the provider audit."""
    last: Exception | None = None
    # After several pages in a row failed even with retries, stop waiting
    # for a while so one bad stretch cannot run the job out of time.
    waits = (0.0,) if time.time() < _pause_until[0] else (0.0, *_RETRY_WAITS_SEC)
    for wait in waits:
        if wait:
            time.sleep(wait)
        with _net_lock:
            gap = _MIN_INTERVAL_SEC - (time.time() - _last_request[0])
            if gap > 0:
                time.sleep(gap)
            try:
                req = urllib.request.Request(url, headers={
                    "User-Agent": _UA, "Accept-Language": "ja-JP,ja;q=0.9",
                    "Referer": BASE + "TodayRaceInfo/TodayRaceInfoTop"})
                with urllib.request.urlopen(req, timeout=timeout) as res:
                    text = res.read().decode("utf-8", "replace")
                _fail_streak[0] = 0
                return text
            except urllib.error.HTTPError as exc:
                last = exc
                if exc.code not in (404, 429, 500, 502, 503, 504):
                    raise
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last = exc
            finally:
                _last_request[0] = time.time()
    _fail_streak[0] += 1
    if _fail_streak[0] >= 5:
        _pause_until[0] = time.time() + 600
    raise last  # type: ignore[misc]


def http_get(url: str, timeout: float = 15.0, cache_sec: int = 6 * 3600) -> str:
    now = time.time()
    with _cache_lock:
        hit = _cache.get(url)
        if hit and now - hit[0] < cache_sec:
            _cache.move_to_end(url)
            return hit[1]
    text = _polite_get(url, timeout)
    with _cache_lock:
        _cache[url] = (now, text)
        while len(_cache) > _CACHE_MAX:
            _cache.popitem(last=False)
    return text


def _txt(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment or "")
    text = text.replace("&nbsp;", " ").replace("&nbsp", " ")
    return re.sub(r"\s+", " ", text).strip()


def card_url(date: str, track: str, race_no: int) -> str | None:
    code = BABA_CODES.get(track)
    end = date_key(date)
    if not code or not end or not race_no:
        return None
    q = urllib.parse.urlencode({"k_raceDate": end.replace("-", "/"),
                                "k_raceNo": int(race_no), "k_babaCode": code})
    return BASE + "TodayRaceInfo/DebaTable?" + q


def parse_card_ids(html: str) -> dict[str, str | None]:
    """Horse name -> registered id; a name linked to two ids maps to None."""
    out: dict[str, str | None] = {}
    for m in re.finditer(r'<a[^>]*HorseMarkInfo\?k_lineageLoginCode=(\d+)[^>]*>(.*?)</a>',
                         html or "", re.S):
        name = _txt(m.group(2))
        if not name:
            continue
        if name in out and out[name] != m.group(1):
            out[name] = None
        else:
            out[name] = m.group(1)
    return out


def parse_total(html: str) -> int | None:
    """生涯成績 生涯 1着 2着 3着 4着 5着 着外 合計 → 合計."""
    text = _txt(html)
    m = re.search(r"生涯成績\s*生涯\s+((?:\d+\s+){6})(\d+)\b", text)
    if not m:
        return None
    parts = [int(x) for x in m.group(1).split()]
    total = int(m.group(2))
    # The six placing columns must add up to the printed total.
    return total if sum(parts) == total else None


def _row(cells: list[str]) -> dict[str, Any]:
    """One run-table row. The row ends 着順 タイム 差 上3F 体重 騎手 重量
    調教師 収得賞金 1着馬 and 頭数 枠 馬番 人気 come right before it; the
    cells between 距離 and 頭数 vary (a ナイター cell), so count from the end."""
    fin = cells[-10].strip()
    if re.fullmatch(r"\d+", fin) and int(fin) > 0:
        kind = "finished"
    elif fin.startswith(_NOT_STARTED):
        kind = "not-started"
    elif fin.startswith(_NON_FINISH):
        kind = "non-finish"
    else:
        kind = "unknown"
    row: dict[str, Any] = {"date": date_key(cells[0]), "kind": kind, "finishText": fin}
    track = re.sub(r"^[ＪJ]", "", cells[1]).strip()
    dist = re.fullmatch(r"(芝|障|ダ)?\s*(\d{3,4})", cells[5].strip())
    if track:
        row["track"] = track
    if dist:
        row["distance"] = int(dist.group(2))
        row["surface"] = {"芝": "芝", "障": "障害"}.get(dist.group(1) or "", "ダート")
    if cells[2].isdigit():
        row["raceNumber"] = int(cells[2])
    row["title"] = cells[3]
    if cells[6] in ("晴", "曇", "雨", "小雨", "雪", "小雪"):
        row["weather"] = cells[6]
    if cells[7] in ("良", "稍重", "重", "不良"):
        row["condition"] = cells[7]
    def num(i: int) -> int | None:
        v = cells[i].strip()
        return int(v) if v.isdigit() else None
    field, frame, post, pop = num(-14), num(-13), num(-12), num(-11)
    if field: row["fieldSize"] = field
    if frame and 1 <= frame <= 8: row["frameNumber"] = frame
    if post: row["horseNumber"] = post
    if pop: row["popularity"] = pop
    tm = re.fullmatch(r"(?:(\d+):)?(\d{1,2})\.(\d)", cells[-9].strip())
    if tm:
        row["timeSeconds"] = int(tm.group(1) or 0) * 60 + int(tm.group(2)) + int(tm.group(3)) / 10
    if cells[-8].strip() not in ("", "-"):
        row["marginText"] = cells[-8].strip()
    l3 = cells[-7].strip()
    if re.fullmatch(r"\d{2}\.\d", l3) and 15.0 <= float(l3) <= 90.0:
        row["last3f"] = row["last3fSeconds"] = float(l3)
    if re.fullmatch(r"\d{3}", cells[-6].strip()):
        row["bodyWeight"] = int(cells[-6])
    jockey = re.sub(r"\s*\(.*?\)\s*$", "", cells[-5]).strip()
    if jockey: row["jockey"] = jockey
    if re.fullmatch(r"\d+(?:\.\d+)?", cells[-4].strip()):
        row["carriedWeight"] = float(cells[-4])
    return row


def parse_listing(html: str) -> list[dict[str, Any]] | None:
    """Every row of the run table. None when the table cannot be read."""
    rows: list[dict[str, Any]] = []
    header_seen = False
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html or "", re.S):
        cells = [_txt(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)]
        if not cells:
            continue
        if cells[0] == "年月日" and "着順" in cells:
            if len(cells) - cells.index("着順") != 10:
                return None
            header_seen = True
            continue
        if not header_seen or not re.fullmatch(r"\d{4}/\d{2}/\d{2}", cells[0]):
            continue
        if len(cells) < 18:
            return None
        rows.append(_row(cells))
    return rows if header_seen else None


def runs_from_listing(listing: list[dict[str, Any]], start_dates: list[str]) -> list[dict[str, Any]]:
    """Past runs from the verified listing, newest first. Not-started rows
    are kept, marked scratched, so a matching saved entry is not counted
    as a start."""
    allowed = set(start_dates)
    out = []
    for r in listing:
        if r["kind"] == "not-started":
            run = {"date": r["date"], "scratched": True, "resultStatus": r["finishText"]}
        elif r["date"] in allowed and r.get("track") and r.get("distance"):
            run = {k: v for k, v in r.items() if k not in ("kind", "finishText")}
            if r["kind"] == "finished":
                run["finish"] = int(r["finishText"])
            else:
                run["finish"] = 0
                run["resultStatus"] = r["finishText"]
        else:
            continue
        run["source"] = "NAR official career listing"
        out.append(run)
    return sorted(out, key=lambda x: x["date"], reverse=True)


def build_stats(listing: list[dict[str, Any]] | None, total: int | None,
                cutoff: str, horse_id: str) -> dict[str, Any] | None:
    end = date_key(cutoff)
    if listing is None or total is None or not end:
        return None
    if any(r["kind"] == "unknown" or not r["date"] for r in listing):
        return None
    starts = [r for r in listing if r["kind"] != "not-started"]
    if len(starts) != total or len({r["date"] for r in starts}) != len(starts):
        return None
    pre = sorted(r["date"] for r in starts if r["date"] < end)
    return {
        "starts": len(pre),
        "asOfRaceDate": end,
        "startDates": pre,
        "nonFinishStarts": sum(r["kind"] == "non-finish" and r["date"] < end for r in starts),
        "source": SOURCE,
        "sourceHorseId": horse_id,
        "basis": "source-total-equals-listed-starts",
        "sourceTotalStarts": total,
        "listedStarts": len(starts),
    }


def fetch_official_career(get: Callable[[str], str], horse: dict[str, Any],
                          race: dict[str, Any], limit: int = 1000) -> dict[str, Any]:
    name = str(horse.get("name") or horse.get("horseName") or "").strip()
    cutoff = date_key(race.get("date") or race.get("raceDate"))
    track = str(race.get("track") or "").strip()
    try:
        race_no = int(race.get("raceNumber") or 0)
    except (TypeError, ValueError):
        race_no = 0
    url = card_url(cutoff, track, race_no)
    if not name or not url:
        return {}
    horse_id = parse_card_ids(get(url)).get(name)
    if not horse_id:
        return {}
    q = urllib.parse.urlencode({"k_lineageLoginCode": horse_id})
    listing = parse_listing(get(BASE + "DataRoom/HorseMarkInfo?" + q))
    total = parse_total(get(BASE + "DataRoom/RaceHorseInfo?" + q + "&k_activeCode=1"))
    if listing is None and total == 0:
        # A horse yet to start has no run table at all; the profile's
        # own zero total (its placing columns add up) is the proof.
        listing = []
    stats = build_stats(listing, total, cutoff, horse_id)
    if stats is None:
        return {}
    # Every run already known for this horse must be in the official
    # listing (a known entry may be a non-start the listing marks 取消).
    listed = {r["date"] for r in listing or [] if r["date"] < cutoff}
    known = {r["date"] for r in merge_career(
        horse.get("allPastRuns"), horse.get("recentRaces"), cutoff)}
    if not known <= listed:
        return {}
    out: dict[str, Any] = {"careerStartEvidence": stats}
    runs = runs_from_listing([r for r in listing if r["date"] < cutoff],
                             stats["startDates"])[:max(1, int(limit or 1000))]
    if runs:
        out["allPastRuns"] = runs
        out["recentRaces"] = [r for r in runs if not r.get("scratched")][:5]
    return out
