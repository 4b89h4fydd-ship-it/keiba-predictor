#!/usr/bin/env python3
"""horse_news capture (research only — never feeds prediction).

User order (2026-12-04, item 5): for JRA races, save each horse's
latest-information text from netkeiba at T-30 and T-10 minutes before
the off, so it can be tested weeks later with the same "add it to the
odds" method. The text source is netkeiba's per-horse comment page
(race.sp.netkeiba.com/?pid=comment, the Stable_Comment table), fetched
with the same signed-in session the production collector
(netkeiba_direct_collect.py) uses — the page does not answer an
anonymous fetch. The snapshot is taken at the two pre-race windows
instead of once at day-ahead time (the text can change on race day).

Output: rewrite/data/research/horse_news/<date>.jsonl
  one row per horse per band, plus {"kind": "no-comments"} coverage
  rows when the page carries no comment table for that race/band.

Why the lane saved nothing until 2026-12-06 (all fixed together):
  1. BANDS held 3-tuples but capture_once unpacked 4 values, so every
     pass crashed with ValueError before capturing anything; the
     workflow swallowed it as a warning and still reported success.
  2. The comment page was fetched anonymously (no netkeiba login),
     unlike the production collector, so fetches were rejected.
  3. The GitHub schedule started hours late (2026-12-05: the 09:25
     slot actually started 17:05 JST, the 12:30 slot 21:21 JST;
     2026-12-06 never fired), and the strict windows then lost every
     band. The lane is now also dispatched from the Muse side on the
     same pattern as the main chain, with the schedule kept as backup.

Late-start recovery: when a pass runs after a band's window has
closed but the race has not yet gone off, the band is captured anyway
and its rows are marked "lateCapture": true (minsToOff always records
the true value, so analysis can filter). A band is never captured
after the off.

Zero-save guard: `--check` exits 1 when the day pack carried JRA
races but no band was saved (or race mapping failed), so a race day
with zero captures fails loudly instead of passing as a silent
success. The workflow runs it as its final step.

Race discovery: static-API day pack (post times) joined with the
day-ahead race-entries box (netkeiba race ids; track and race number
are recoverable from the id itself).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

import requests
from bs4 import BeautifulSoup

API_BASE = "https://4b89h4fydd-ship-it.github.io/keiba-predictor/api-static"
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(REPO_ROOT, "rewrite", "data", "research", "horse_news")
NK_FORWARD = os.path.join(REPO_ROOT, "rewrite", "data", "nk_forward")
SESSION_PATH = os.path.join(REPO_ROOT, ".nk-horse-news-session.json")
LOGIN_URL = "https://regist.netkeiba.com/?pid=login"

JRA_TRACK_BY_CODE = {
    "01": "札幌", "02": "函館", "03": "福島", "04": "新潟", "05": "東京",
    "06": "中山", "07": "中京", "08": "京都", "09": "阪神", "10": "小倉",
}
# band -> (window low, window high) in minutes to the off
BANDS = ((30, 24.0, 36.0), (10, 4.0, 16.0))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36")


class CaptureError(Exception):
    """Fatal capture setup failure (auth, discovery) — fail loudly."""


def jst_now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    last_exc = None
    for _attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # transient truncation happens; retry
            last_exc = exc
            time.sleep(2)
    raise last_exc


# ------------------------------------------------------------------
# netkeiba session (the production collector's verified login flow)
# ------------------------------------------------------------------

_SESSION = None


def login() -> requests.Session:
    """Authenticate using the live login form's action and hidden fields."""
    login_id = os.environ.get("NETKEIBA_ID", "").strip()
    password = os.environ.get("NETKEIBA_PASSWORD", "")
    if not login_id or not password:
        raise CaptureError("NETKEIBA_ID / NETKEIBA_PASSWORD が未設定")
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Referer": LOGIN_URL})
    try:
        page = session.get(LOGIN_URL, timeout=45)
        page.raise_for_status()
    except requests.RequestException as exc:
        raise CaptureError(
            f"netkeibaログイン画面取得失敗 ({type(exc).__name__})") from exc
    soup = BeautifulSoup(page.text, "html.parser")
    form = next((f for f in soup.find_all("form")
                 if f.select_one('input[name="login_id"]')
                 and f.select_one('input[name="pswd"]')), None)
    if form is None:
        raise CaptureError("netkeibaログイン画面にID/パスワード入力フォームが見つからない")
    from urllib.parse import urljoin
    action = urljoin(page.url, form.get("action") or page.url)
    method = (form.get("method") or "get").lower()
    payload = {x.get("name"): x.get("value", "")
               for x in form.select('input[type="hidden"][name]')}
    payload["login_id"], payload["pswd"] = login_id, password
    try:
        if method == "get":
            response = session.get(action, params=payload, timeout=45,
                                   allow_redirects=True)
        else:
            response = session.post(action, data=payload, timeout=45,
                                    allow_redirects=True)
    except requests.RequestException as exc:
        raise CaptureError(
            f"netkeiba認証送信で通信エラー ({type(exc).__name__})") from exc
    finally:
        payload.clear()
    body_text = BeautifulSoup(response.text, "html.parser").get_text(" ", strip=True)
    explicit_error = any(term in body_text for term in (
        "ログインIDまたはパスワードが正しくありません", "ログインできませんでした",
        "認証に失敗しました", "パスワードが正しくありません"))
    if (response.status_code >= 400
            or not any(c.name == "nkauth" for c in session.cookies)
            or explicit_error):
        raise CaptureError("netkeiba認証失敗: nkauth Cookie未発行または認証エラー")
    print("horse_news: netkeiba login ok (nkauth cookie issued)")
    return session


def _persist_cookies(session: requests.Session):
    try:
        data = requests.utils.dict_from_cookiejar(session.cookies)
        with open(SESSION_PATH, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    except Exception:
        pass  # persistence is an optimisation; login-per-pass still works


def _drop_cookie_file():
    try:
        os.unlink(SESSION_PATH)
    except OSError:
        pass


def get_session() -> requests.Session:
    """Reuse the persisted session when possible; log in otherwise.

    The workflow runs this script once per pass, so logging in on every
    pass would mean 100+ logins a day. The cookie file lives in the
    workspace (never committed: the publish step only adds the data
    directory) and is dropped whenever the session is rejected, so a
    stale file heals itself on the next pass.
    """
    global _SESSION
    if _SESSION is not None:
        return _SESSION
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Referer": LOGIN_URL})
    restored = False
    if os.path.exists(SESSION_PATH):
        try:
            with open(SESSION_PATH, encoding="utf-8") as fh:
                data = json.load(fh)
            for name, value in data.items():
                session.cookies.set(name, value, domain=".netkeiba.com", path="/")
            restored = any(c.name == "nkauth" for c in session.cookies)
        except Exception:
            restored = False
    if restored:
        _SESSION = session
        return _SESSION
    _SESSION = login()
    _persist_cookies(_SESSION)
    return _SESSION


def fetch_comment_html(session: requests.Session, url: str) -> str:
    """GET the comment page on the signed-in session (collector pattern)."""
    if not any(c.name == "nkauth" for c in session.cookies):
        _drop_cookie_file()
        raise CaptureError("SESSION_EXPIRED: nkauth cookie is not present")
    last: Exception | None = None
    for attempt in range(3):
        try:
            resp = session.get(url, timeout=30)
        except requests.RequestException as exc:
            last = exc
            time.sleep(2 + attempt * 2)
            continue
        if "regist.netkeiba.com" in resp.url and re.search(
                r"[?&]pid=login(?:&|$)", resp.url):
            _drop_cookie_file()
            raise CaptureError(
                f"SESSION_EXPIRED: redirected to the login page: {url}")
        if resp.status_code in (401, 403):
            _drop_cookie_file()
            raise CaptureError(f"ACCESS_DENIED: HTTP {resp.status_code}: {url}")
        if resp.status_code != 200:
            raise CaptureError(f"HTTP {resp.status_code}: {url}")
        return resp.text
    raise CaptureError(f"fetch failed: {url} ({last})")


def parse_stable_comments(html: str):
    """Port of the production parser (netkeiba_direct_collect.py)."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", class_="Stable_Comment")
    if table is None:
        return None
    out: dict = {}
    current = None
    for tr in table.find_all("tr"):
        cells = tr.find_all(["td", "th"])
        if len(cells) >= 2:
            no_text = clean(cells[0].get_text(" ", strip=True))
            current = no_text if re.fullmatch(r"\d{1,2}", no_text) else None
        elif len(cells) == 1 and current is not None:
            text = clean(cells[0].get_text(" ", strip=True))
            if text:
                out[current] = text
            current = None
    return out


def discover_races(date: str):
    """Return (races, pack_jra_count).

    races: [{arvexqId, netkeibaRaceId, track, raceNumber, postTime, horses}]
    pack_jra_count: JRA races present in the day pack. When it is > 0
    but races is empty, discovery itself failed (missing race-entries)
    — that is a failure, not a non-race day.
    """
    day = fetch_json(f"{API_BASE}/day/{date}.json")
    pack = {}
    for race in day.get("races") or []:
        if race.get("circuit") == "中央" or str(race.get("id", "")).startswith("jra-"):
            pack[(race.get("track"), race.get("raceNumber"))] = race
    entries_path = os.path.join(NK_FORWARD, date, "jra", "race-entries.json")
    if not os.path.exists(entries_path):
        print(f"::warning::race-entries not found for {date}; cannot map netkeiba ids")
        return [], len(pack)
    with open(entries_path, encoding="utf-8") as fh:
        entries = (json.load(fh).get("races") or {})
    out = []
    for nk_id, box in entries.items():
        if len(nk_id) != 12 or not nk_id.isdigit():
            continue
        track = JRA_TRACK_BY_CODE.get(nk_id[4:6])
        race_number = int(nk_id[10:12])
        race = pack.get((track, race_number))
        if not race:
            continue
        out.append({
            "arvexqId": race.get("id"), "netkeibaRaceId": nk_id,
            "track": track, "raceNumber": race_number,
            "postTime": race.get("startTime"),
            "horses": (box or {}).get("horses") or {},
        })
    return sorted(out, key=lambda r: (r["postTime"] or "99:99", r["raceNumber"])), len(pack)


def load_saved(path: str):
    saved = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("race") and row.get("band"):
                    saved.add((row["race"], row["band"]))
    return saved


def capture_once(date: str, races, saved, out_path) -> int:
    now = jst_now()
    written = 0
    session = None
    for race in races:
        if not race["postTime"]:
            continue
        hh, mm = map(int, race["postTime"].split(":"))
        off = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        mins = (off - now).total_seconds() / 60.0
        for band, low, high in BANDS:
            key = (race["arvexqId"], band)
            if key in saved or mins > high or mins <= 0:
                continue
            # Inside the strict window this is a normal capture. Past
            # the window but still before the off it is a late capture:
            # take what can still be taken instead of losing the band.
            late = mins < low
            url = ("https://race.sp.netkeiba.com/?pid=comment"
                   f"&race_id={race['netkeibaRaceId']}")
            try:
                if session is None:
                    session = get_session()
                comments = parse_stable_comments(fetch_comment_html(session, url))
            except Exception as exc:  # keep the loop alive; window may retry
                print(f"::warning::comment fetch failed {race['arvexqId']} "
                      f"band{band}: {exc}")
                continue
            rows = []
            if comments:
                for no, text in comments.items():
                    name = (race["horses"].get(no) or {}).get("name")
                    rows.append({
                        "kind": "horse_news", "date": date,
                        "race": race["arvexqId"],
                        "netkeibaRaceId": race["netkeibaRaceId"],
                        "track": race["track"], "raceNumber": race["raceNumber"],
                        "band": band, "targetMins": band,
                        "minsToOff": round(mins, 1),
                        "lateCapture": late,
                        "capturedAt": now.isoformat(),
                        "horseNo": int(no), "name": name, "text": text,
                    })
            else:
                rows.append({
                    "kind": "no-comments", "date": date,
                    "race": race["arvexqId"],
                    "netkeibaRaceId": race["netkeibaRaceId"],
                    "track": race["track"], "raceNumber": race["raceNumber"],
                    "band": band, "targetMins": band,
                    "minsToOff": round(mins, 1), "lateCapture": late,
                    "capturedAt": now.isoformat(),
                })
            with open(out_path, "a", encoding="utf-8") as fh:
                for row in rows:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            saved.add(key)
            written += len(rows)
            time.sleep(1.0)
    return written


def check_saved(date: str, races, pack_jra_count: int, out_path) -> int:
    """Zero-save guard: a race day with mapped races but no saved band
    is a failure, never a silent success."""
    if pack_jra_count == 0:
        print(f"horse_news check {date}: no JRA races in the day pack "
              f"(non-race day); ok")
        return 0
    if not races:
        print(f"::error::horse_news check {date}: day pack has "
              f"{pack_jra_count} JRA races but race mapping failed — "
              f"treating as failure")
        return 1
    saved = load_saved(out_path)
    if saved:
        print(f"horse_news check {date}: ok ({len(saved)} bands saved)")
        return 0
    print(f"::error::horse_news check {date}: {len(races)} races mapped "
          f"but ZERO bands saved — treating as failure")
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--until", default="17:40", help="HH:MM JST stop time")
    ap.add_argument("--poll", type=int, default=240)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--check", action="store_true",
                    help="exit 1 when races were mapped but nothing was saved")
    args = ap.parse_args()
    date = args.date or jst_now().date().isoformat()
    os.makedirs(OUT_DIR, exist_ok=True)
    out_path = os.path.join(OUT_DIR, f"{date}.jsonl")
    races, pack_jra_count = discover_races(date)
    print(f"horse_news {date}: {len(races)} JRA races mapped "
          f"(day pack JRA races: {pack_jra_count})")
    if args.check:
        return check_saved(date, races, pack_jra_count, out_path)
    if races:
        # Fail fast and loud when the lane cannot authenticate at all,
        # instead of looping for hours and reporting success.
        try:
            get_session()
        except CaptureError as exc:
            print(f"::error::horse_news {date}: {exc}")
            return 1
    saved = load_saved(out_path)
    uh, um = map(int, args.until.split(":"))
    while True:
        written = capture_once(date, races, saved, out_path)
        if written:
            print(f"wrote {written} rows; saved bands: {len(saved)}")
        if args.once:
            return 0
        if jst_now().time() >= dt.time(uh, um):
            break
        time.sleep(args.poll)
    return check_saved(date, races, pack_jra_count, out_path)


if __name__ == "__main__":
    sys.exit(main())
