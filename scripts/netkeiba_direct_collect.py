#!/usr/bin/env python3
"""netkeiba 材料の直接収集（GitHub Actions から netkeiba に直接
ログインして取得する方式）。

従来のブラウザ経由収集（画面を目視で読み、会場ごとの手書きスクリ
プトで JSON に転記する方式）で頻発した「転記段での欠け」を無くす
ため、収集を固定パーサによるページ単位の直接取得に置き換える。

設計の要点：
  * ログインは実証済みの方式（regist.netkeiba.com へ pid=login /
    action=auth / login_id / pswd を POST）をそのまま使う。認証
    情報・Cookie は一切出力しない。
  * 取得はレース単位で完結させ、1レース分が終わるたびに会場別
    part ファイルへ書き出す（チェックポイント）。途中で落ちても
    済んだレースは残る。
  * 取得失敗・パース不足はその場で1回だけ再取得し、それでも
    駄目なら名前つきで失敗リスト（collection-failures.json と
    ログ）に残す。空の値を「取れた」ことにしない。
  * 出力形式は現行の保存形式と同一（netkeiba-forward の
    {jra,nar} 箱：speed-index / newspaper / pace-forecast /
    pro-index / course-analysis / nk-judgements /
    stable-comments / odds / race-entries の各 JSON と、会場別
    part ファイル群）。ビルダー
    （scripts/arvexq_nk_materials_build.py）がそのまま読める。
  * 最後に充足率ゲート（arvexq_material_coverage_check.py の
    判定定義と等価な内蔵実装）を回し、材料ごと・レース単位の
    カバー率が閾値（既定 0.90）未満なら exit 1 で終わる。

環境変数：
  NETKEIBA_ID / NETKEIBA_PASSWORD   ログイン情報（Secrets）
  NK_DEBUG=1                         パース対象ページの構造診断
                                     （表のタグ・クラス・行数・
                                     先頭セル）をログに出す
  NK_PACE_URL_TEMPLATE               展開ページ URL の上書き
                                     （{host} {rid} が使える）

使い方：
  python3 scripts/netkeiba_direct_collect.py \
      --date 2026-12-01 --out-root rewrite/data/nk_forward
  python3 scripts/netkeiba_direct_collect.py \
      --date 2026-12-01 --race-ids 202605050901,202646120101 \
      --out-root rewrite/data/nk_forward
  python3 scripts/netkeiba_direct_collect.py \
      --targets-file <course-analysis-targets.json> \
      --out-root rewrite/data/nk_forward
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests
from bs4 import BeautifulSoup

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
DEBUG = os.environ.get("NK_DEBUG") == "1"

PC_HOST = {"jra": "race.netkeiba.com", "nar": "nar.netkeiba.com"}
SP_HOST = {"jra": "race.sp.netkeiba.com", "nar": "nar.sp.netkeiba.com"}

JRA_VENUES = {
    "01": "札幌", "02": "函館", "03": "福島", "04": "新潟",
    "05": "東京", "06": "中山", "07": "中京", "08": "京都",
    "09": "阪神", "10": "小倉",
}
# 実データで確認できた地方の会場コード（他はページ見出しから解決
# し、解決できない場合だけコード表記になる）。
NAR_VENUES_KNOWN = {"36": "水沢", "46": "金沢"}
ALL_VENUE_NAMES = [
    "札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都",
    "阪神", "小倉", "門別", "盛岡", "水沢", "浦和", "船橋", "大井",
    "川崎", "金沢", "笠松", "名古屋", "園田", "姫路", "高知", "佐賀",
    "帯広",
]
VENUE_SLUGS = {
    "札幌": "sapporo", "函館": "hakodate", "福島": "fukushima",
    "新潟": "niigata", "東京": "tokyo", "中山": "nakayama",
    "中京": "chukyo", "京都": "kyoto", "阪神": "hanshin",
    "小倉": "kokura", "門別": "monbetsu", "盛岡": "morioka",
    "水沢": "mizusawa", "浦和": "urawa", "船橋": "funabashi",
    "大井": "ooi", "川崎": "kawasaki", "金沢": "kanazawa",
    "笠松": "kasamatsu", "名古屋": "nagoya", "園田": "sonoda",
    "姫路": "himeji", "高知": "kochi", "佐賀": "saga",
}

MARK_GLYPHS = "◎○▲△☆×・-"
STYLE_LABELS = ("逃げ", "先行", "差し", "追込")


class CollectError(Exception):
    """収集の失敗（握りつぶさず、呼び出し側で名前つき記録する）。"""


def log(msg: str) -> None:
    print(msg, flush=True)


def debug(msg: str) -> None:
    if DEBUG:
        print(f"[debug] {msg}", flush=True)


def describe_tables(html: str, label: str, limit: int = 12) -> None:
    """NK_DEBUG=1 のとき、ページ内の表の構造診断を出す。

    認証情報・個人情報は含まない（表のタグ・クラス・行数と
    先頭行のセルテキストだけ）。
    """
    if not DEBUG:
        return
    soup = BeautifulSoup(html, "html.parser")
    tables = soup.find_all("table")
    debug(f"{label}: {len(tables)} table(s), {len(html)} bytes")
    for i, table in enumerate(tables[:limit]):
        rows = table.find_all("tr")
        first = []
        if rows:
            first = [c.get_text(" ", strip=True)[:24]
                     for c in rows[0].find_all(["td", "th"])]
        debug(f"  table[{i}] class={table.get('class')} "
              f"rows={len(rows)} first_row={first}")


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize(
        "NFKC", text or "")).strip()


def to_int(value):
    """ページ表示の整数セル → int。読めなければ None（作らない）。"""
    if value is None:
        return None
    text = clean_text(str(value)).replace(",", "")
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return None


def to_float(value):
    if value is None:
        return None
    text = clean_text(str(value)).replace(",", "")
    if re.fullmatch(r"-?\d+(?:\.\d+)?", text):
        return float(text)
    return None


# ------------------------------------------------------------------
# セッション / ログイン（実証済みの方式をそのまま使う）
# ------------------------------------------------------------------

def login() -> requests.Session:
    login_id = os.environ.get("NETKEIBA_ID", "")
    password = os.environ.get("NETKEIBA_PASSWORD", "")
    if not login_id or not password:
        raise CollectError(
            "NETKEIBA_ID / NETKEIBA_PASSWORD が未設定")
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    try:
        s.get("https://regist.netkeiba.com/?pid=login", timeout=30)
        resp = s.post(
            "https://regist.netkeiba.com/",
            data={"pid": "login", "action": "auth", "rtn_url": "",
                  "login_id": login_id, "pswd": password},
            timeout=30, allow_redirects=True)
        top = s.get("https://www.netkeiba.com/", timeout=30)
    except requests.RequestException as exc:
        raise CollectError(
            f"ログインで通信エラー ({type(exc).__name__})") from exc
    if resp.status_code != 200:
        raise CollectError(f"ログインPOSTの応答 {resp.status_code}")
    html = top.text
    if 'name="login_id"' in html and "ログアウト" not in html:
        raise CollectError("ログインできていない（トップにフォーム）")
    if "logout" not in html and "ログアウト" not in html \
            and "mypage" not in html and "マイページ" not in html:
        raise CollectError("ログイン状態の目印が見つからない")
    log("login: OK (session established)")
    return s


def fetch(session: requests.Session, url: str, *,
          min_bytes: int = 200, referer: str | None = None) -> str:
    """GET（通信エラーのみ自動で最大3回）。短すぎる本文は失敗扱い
    （途中で切れた本文をパースして「空の材料」にしないため）。"""
    headers = {"Referer": referer} if referer else None
    last: Exception | None = None
    for attempt in range(3):
        try:
            resp = session.get(url, timeout=30, headers=headers)
            if resp.status_code == 404:
                raise CollectError(f"404: {url}")
            if resp.status_code != 200:
                raise CollectError(
                    f"HTTP {resp.status_code}: {url}")
            text = resp.text
            if len(text) < min_bytes:
                raise CollectError(
                    f"short body ({len(text)} bytes): {url}")
            return text
        except requests.RequestException as exc:
            last = exc
            time.sleep(2 + attempt * 2)
    raise CollectError(f"fetch failed: {url} ({last})")


def fetch_and_parse(session, url, parser, label, **kw):
    """取得→パース。パース結果が空なら1回だけ再取得して再パース
    し、それでも空なら CollectError（呼び出し側が名前つきで記録）。"""
    last_error: Exception | None = None
    for attempt in range(2):
        html = fetch(session, url, **kw)
        describe_tables(html, label)
        try:
            result = parser(html)
        except Exception as exc:  # noqa: BLE001 - パース例外も失敗として記録
            last_error = exc
            result = None
        if result:
            return result
    raise CollectError(
        f"parse empty: {label}" + (f" ({last_error})" if last_error
                                   else ""))


# ------------------------------------------------------------------
# 表ユーティリティ（見出し駆動：列位置は見出しから決める）
# ------------------------------------------------------------------

def table_rows(table) -> list[list]:
    """表の全行をセル要素のリストで返す。"""
    return [tr.find_all(["td", "th"], recursive=False)
            for tr in table.find_all("tr")]


def header_index(cells_text: list[str], *keywords: str):
    """見出しテキストにキーワードを含む列の位置（無ければ None）。"""
    for i, text in enumerate(cells_text):
        if any(k in text for k in keywords):
            return i
    return None


def find_table(soup, required: tuple[str, ...], *,
               min_rows: int = 3):
    """見出し行に required の全キーワードを含む最初の表を返す。"""
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < min_rows:
            continue
        for tr in rows[:3]:
            texts = [clean_text(c.get_text(" ", strip=True))
                     for c in tr.find_all(["td", "th"])]
            if all(any(k in t for t in texts) for k in required):
                return table
    return None


def horse_number_cell(text: str):
    n = to_int(text)
    return n if n is not None and 1 <= n <= 18 else None


# ------------------------------------------------------------------
# 出馬表（race-entries の元データ＋全材料の名簿）
# ------------------------------------------------------------------

def parse_shutuba(html: str) -> dict | None:
    """出馬表ページ → {"horses": {馬番: {name, jockey, trainer}},
    "meta": {track, surface, distance, race_name}}。

    列位置は見出し（馬番/馬名/騎手/調教師）から決める。馬名は
    セル内の馬リンクのテキストを優先する（余分な表記を避ける）。
    """
    soup = BeautifulSoup(html, "html.parser")
    table = find_table(soup, ("馬名",), min_rows=3)
    if table is None:
        return None
    rows = table_rows(table)
    header_at = None
    header: list[str] = []
    for i, cells in enumerate(rows[:3]):
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if any("馬名" in t for t in texts):
            header_at, header = i, texts
            break
    if header_at is None:
        return None
    no_idx = header_index(header, "馬番", "馬 番")
    name_idx = header_index(header, "馬名")
    jockey_idx = header_index(header, "騎手")
    trainer_idx = header_index(header, "調教師")
    if name_idx is None:
        return None
    horses: dict = {}
    for cells in rows[header_at + 1:]:
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if len(texts) <= name_idx:
            continue
        number = None
        if no_idx is not None and len(texts) > no_idx:
            number = horse_number_cell(texts[no_idx])
        if number is None:
            # 馬番列が見出しで特定できない場合は行頭の数字セルを使う
            for t in texts[:2]:
                number = horse_number_cell(t)
                if number is not None:
                    break
        if number is None:
            continue
        name = texts[name_idx]
        link = cells[name_idx].find("a")
        if link is not None:
            link_text = clean_text(link.get_text(" ", strip=True))
            if link_text:
                name = link_text
        name = re.sub(r"\s*(競走馬データ|のプロフィール)\s*$", "",
                      name).strip()
        if not name:
            continue
        entry = {"name": name, "jockey": None, "trainer": None}
        if jockey_idx is not None and len(texts) > jockey_idx:
            jlink = cells[jockey_idx].find("a")
            entry["jockey"] = clean_text(
                jlink.get_text(" ", strip=True)) if jlink is not None \
                else texts[jockey_idx] or None
        if trainer_idx is not None and len(texts) > trainer_idx:
            tlink = cells[trainer_idx].find("a")
            entry["trainer"] = clean_text(
                tlink.get_text(" ", strip=True)) if tlink is not None \
                else texts[trainer_idx] or None
        horses[str(number)] = entry
    if not horses:
        return None
    return {"horses": horses, "meta": _shutuba_meta(soup)}


def _shutuba_meta(soup) -> dict:
    """ページ見出しから会場名・馬場・距離・レース名を拾う。

    取れない項目は None（推定で埋めない）。会場名は既知の会場名
    のうち見出し領域に現れる最初のもの。
    """
    meta = {"track": None, "surface": None, "distance": None,
            "race_name": None}
    head_zone = []
    for selector in ("h1", "h2", "title"):
        for el in soup.find_all(selector):
            head_zone.append(clean_text(el.get_text(" ", strip=True)))
    race_title = soup.find(class_=re.compile("Race_Title|RaceTitle"))
    if race_title is not None:
        head_zone.append(clean_text(
            race_title.get_text(" ", strip=True)))
    joined = " ".join(head_zone)
    for venue in ALL_VENUE_NAMES:
        if venue in joined:
            meta["track"] = venue
            break
    m = re.search(r"(芝|ダート|ダ|障害|障)\s*(\d{3,4})\s*m", joined)
    if m:
        meta["surface"] = {"芝": "芝", "ダート": "ダート", "ダ": "ダート",
                           "障害": "障害", "障": "障害"}[m.group(1)]
        meta["distance"] = int(m.group(2))
    title_el = soup.find("title")
    if title_el is not None:
        meta["race_name"] = clean_text(
            title_el.get_text(" ", strip=True))[:80] or None
    return meta


# ------------------------------------------------------------------
# タイム指数（speed-index）
# ------------------------------------------------------------------

_SPEED_COLUMNS = (
    ("nk_best", ("最高", "ベスト")),
    ("nk_avg5", ("5走平均", "平均")),
    ("nk_dist", ("距離",)),
    ("nk_course", ("コース",)),
)
_SPEED_RECENT = (("3走前", 0), ("2走前", 1), ("前走", 2))
_SPEED_RECENT5 = (("5走前", 0), ("4走前", 1), ("3走前", 2),
                  ("2走前", 3), ("前走", 4))


def _speed_table_parse(html: str, want_recent5: bool):
    """タイム指数ページの主表を、見出し駆動で読む。

    want_recent5=False: {馬番: {name, nk_best, nk_avg5, nk_dist,
    nk_course, nk_recent[3]}}、True: {馬番: [5走分]}。
    値が無いセルは None（"-" や空欄は「値なし」として扱う）。
    """
    soup = BeautifulSoup(html, "html.parser")
    table = find_table(soup, ("馬名",), min_rows=3)
    if table is None:
        return None
    rows = table_rows(table)
    header_at, header = None, []
    for i, cells in enumerate(rows[:3]):
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if any("馬名" in t for t in texts):
            header_at, header = i, texts
            break
    if header_at is None:
        return None
    no_idx = header_index(header, "馬番")
    name_idx = header_index(header, "馬名")
    if name_idx is None:
        return None
    out: dict = {}
    if want_recent5:
        col_at = {}
        for label, pos in _SPEED_RECENT5:
            idx = header_index(header, label)
            if idx is not None:
                col_at[pos] = idx
        if len(col_at) < 3:
            return None
        for cells in rows[header_at + 1:]:
            texts = [clean_text(c.get_text(" ", strip=True))
                     for c in cells]
            number = _row_number(texts, no_idx)
            if number is None:
                continue
            values = [None] * 5
            for pos, idx in col_at.items():
                if len(texts) > idx:
                    values[pos] = to_int(texts[idx])
            out[str(number)] = values
        return out or None
    col_at = {}
    for field, keys in _SPEED_COLUMNS:
        idx = header_index(header, *keys)
        if idx is not None:
            col_at[field] = idx
    recent_at = {}
    for label, pos in _SPEED_RECENT:
        idx = header_index(header, label)
        if idx is not None:
            recent_at[pos] = idx
    if "nk_avg5" not in col_at and not recent_at:
        return None
    for cells in rows[header_at + 1:]:
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if len(texts) <= name_idx:
            continue
        number = _row_number(texts, no_idx)
        if number is None:
            continue
        name = texts[name_idx]
        link = cells[name_idx].find("a")
        if link is not None and clean_text(
                link.get_text(" ", strip=True)):
            name = clean_text(link.get_text(" ", strip=True))
        entry = {"name": name, "nk_best": None, "nk_avg5": None,
                 "nk_dist": None, "nk_course": None,
                 "nk_recent": [None, None, None]}
        for field, idx in col_at.items():
            if len(texts) > idx:
                entry[field] = to_int(texts[idx])
        for pos, idx in recent_at.items():
            if len(texts) > idx:
                entry["nk_recent"][pos] = to_int(texts[idx])
        out[str(number)] = entry
    return out or None


def _row_number(texts: list[str], no_idx):
    if no_idx is not None and len(texts) > no_idx:
        n = horse_number_cell(texts[no_idx])
        if n is not None:
            return n
    for t in texts[:2]:
        n = horse_number_cell(t)
        if n is not None:
            return n
    return None


def discover_link(html: str, *keywords: str):
    """ページ内のリンクから、テキストにキーワードを含むものの
    href を返す（ビューの切り替えリンク等の発見用）。"""
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        text = clean_text(a.get_text(" ", strip=True))
        if any(k in text for k in keywords):
            return a["href"]
    return None


# ------------------------------------------------------------------
# 新聞（newspaper：予想家の印・調教短評・レーティング）
# ------------------------------------------------------------------

_NEWSPAPER_FIXED_COLUMNS = (
    "馬番", "馬名", "枠", "性齢", "斤量", "騎手", "調教師", "厩舎",
    "人気", "オッズ", "馬体重",
)


def parse_newspaper(html: str) -> dict | None:
    """新聞ビューの印表 → {"columns": [...], "horses": {馬番:
    {name, marks: {予想家: 印}, chokyo, rating}}}。

    全列保存が原則：見出しにある予想家の列は落とさない。固定列
    （馬番・馬名など）と調教・レーティング列以外は全て予想家列
    として marks に入れる。印はセル内の最初の印字形を取る。
    """
    soup = BeautifulSoup(html, "html.parser")
    best = None
    for table in soup.find_all("table"):
        rows = table_rows(table)
        if len(rows) < 3:
            continue
        for hi, cells in enumerate(rows[:3]):
            texts = [clean_text(c.get_text(" ", strip=True))
                     for c in cells]
            if not any("馬名" in t for t in texts):
                continue
            body_text = table.get_text()
            glyph_hits = sum(body_text.count(g) for g in "◎○▲△☆")
            if glyph_hits == 0:
                continue
            score = glyph_hits
            if best is None or score > best[0]:
                best = (score, rows, hi, texts)
            break
    if best is None:
        return None
    _, rows, header_at, header = best
    no_idx = header_index(header, "馬番")
    name_idx = header_index(header, "馬名")
    chokyo_idx = header_index(header, "調教")
    rating_idx = header_index(header, "レーティング", "レイティング")
    tipster_cols = {}
    for i, h in enumerate(header):
        if i in (no_idx, name_idx, chokyo_idx, rating_idx):
            continue
        if not h or any(h.startswith(f) or f in h
                        for f in _NEWSPAPER_FIXED_COLUMNS):
            continue
        tipster_cols[i] = h
    horses: dict = {}
    for cells in rows[header_at + 1:]:
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if name_idx is None or len(texts) <= name_idx:
            continue
        number = _row_number(texts, no_idx)
        if number is None:
            continue
        name = texts[name_idx]
        link = cells[name_idx].find("a")
        if link is not None and clean_text(
                link.get_text(" ", strip=True)):
            name = clean_text(link.get_text(" ", strip=True))
        marks: dict = {}
        for idx, tipster in tipster_cols.items():
            if len(texts) > idx:
                m = re.search(r"[◎○▲△☆×]", texts[idx])
                if m:
                    marks[tipster] = m.group(0)
        entry = {"name": name, "marks": marks, "chokyo": None,
                 "rating": None}
        if chokyo_idx is not None and len(texts) > chokyo_idx:
            entry["chokyo"] = texts[chokyo_idx] or None
        if rating_idx is not None and len(texts) > rating_idx:
            entry["rating"] = to_float(texts[rating_idx])
            if entry["rating"] is None and texts[rating_idx]:
                entry["rating"] = texts[rating_idx]
        horses[str(number)] = entry
    if not horses:
        return None
    return {"columns": sorted({t for t in tipster_cols.values()}),
            "horses": horses}


# ------------------------------------------------------------------
# プロ予想詳細（pro-index：マリア指数 / 馬場適正指数）
# ------------------------------------------------------------------

def parse_pro_opinion(html: str, roster: dict) -> dict | None:
    """プロ予想詳細ページ → {馬番: 指数値}。

    読み取りの正は見解欄の「馬番・馬名：値」の一覧（収集cronの
    定義）。名簿（出馬表）の馬名と照合して値を引く。表形式で
    出ている場合は行単位でも拾う。どちらでも取れない馬は
    欠けたままにする（作らない）。
    """
    soup = BeautifulSoup(html, "html.parser")
    text = clean_text(soup.get_text(" ", strip=True))
    out: dict = {}
    for number, entry in roster.items():
        name = (entry or {}).get("name") or ""
        if not name:
            continue
        patterns = (
            rf"{number}\s*番\s*{re.escape(name)}\s*[：:]\s*"
            rf"(\d+(?:\.\d+)?)",
            rf"{re.escape(name)}\s*[：:]\s*(\d+(?:\.\d+)?)",
            rf"\[{number}\]\s*{re.escape(name)}\s*[：:]?\s*"
            rf"(\d+(?:\.\d+)?)",
        )
        for pattern in patterns:
            m = re.search(pattern, text)
            if m:
                value = to_float(m.group(1))
                if value is not None:
                    out[number] = value
                break
    if out:
        return out
    # 表形式のフォールバック：馬名を含む行の数値セル
    for table in soup.find_all("table"):
        for cells in table_rows(table):
            texts = [clean_text(c.get_text(" ", strip=True))
                     for c in cells]
            for number, entry in roster.items():
                name = (entry or {}).get("name") or ""
                if not name or number in out:
                    continue
                if any(name == t for t in texts):
                    for t in texts:
                        value = to_float(t)
                        if value is not None and value > 0:
                            out[number] = value
                            break
    return out or None


# ------------------------------------------------------------------
# 展開予想（pace-forecast）— 構造が最も不確かな材料。
# 候補 URL を順に試し、位置取りが取れたページを採用する。
# 取れない部分（stretch 等）は None のまま残す。
# ------------------------------------------------------------------

PACE_URL_CANDIDATES = (
    "https://{host}/race/pace.html?race_id={rid}",
    "https://{host}/race/tenkai.html?race_id={rid}",
    "https://{host}/race/pace_forecast.html?race_id={rid}",
)
_PHASE_LABELS = (
    ("start", ("スタート", "発走", "start")),
    ("c3", ("3コーナー", "3角", "corner3")),
    ("c4", ("4コーナー", "4角", "corner4")),
)


def parse_pace_label(html: str):
    """ペース予測の区分 → "H" / "M" / "S"（読めなければ None）。"""
    soup = BeautifulSoup(html, "html.parser")
    text = clean_text(soup.get_text(" ", strip=True))
    m = re.search(
        r"ペース(?:予測|予想)?[^ハイスロミ]{0,12}?"
        r"(ハイ|スロー|スロ|ミドル|平均)", text)
    if m:
        return {"ハイ": "H", "スロー": "S", "スロ": "S",
                "ミドル": "M", "平均": "M"}[m.group(1)]
    m = re.search(r"\b([HMS])\s*ペース", text)
    if m:
        return m.group(1)
    return None


def _phase_chip_sequences(soup, roster_numbers: set):
    """位置取り図の馬番チップ列を時点ごとに拾う（発見的）。

    時点ラベルを含む要素を起点に、文書順で後続の「馬番だけが
    書かれた要素」を次の時点ラベルまで集める。グループ分けの
    容器が判別できない場合は1グループにまとめる（ビルダーは
    グループを順序どおりに平坦化するので、順序の意味は保た
    れる）。
    """
    body = soup.body or soup
    elements = body.find_all(True)
    label_at: dict[str, int] = {}
    for i, el in enumerate(elements):
        text = clean_text(el.get_text(" ", strip=True))
        if len(text) > 12:
            continue
        for phase, labels in _PHASE_LABELS:
            if phase in label_at:
                continue
            if any(text == lab or text.startswith(lab)
                   for lab in labels):
                label_at[phase] = i
    if not label_at:
        return {}
    order = sorted(label_at.items(), key=lambda kv: kv[1])
    sequences: dict[str, list[int]] = {}
    for pos, (phase, start) in enumerate(order):
        end = order[pos + 1][1] if pos + 1 < len(order) \
            else len(elements)
        chips: list[int] = []
        for el in elements[start + 1:end]:
            text = clean_text(el.get_text(" ", strip=True))
            n = horse_number_cell(text)
            if n is not None and str(n) in roster_numbers \
                    and len(el.find_all(True)) == 0:
                if n not in chips:
                    chips.append(n)
        if chips:
            sequences[phase] = chips
    return sequences


def parse_pace(html: str, roster: dict) -> dict | None:
    soup = BeautifulSoup(html, "html.parser")
    roster_numbers = set(roster.keys())
    sequences = _phase_chip_sequences(soup, roster_numbers)
    # 脚質分類：脚質の見出しを持つ表から馬ごとに拾う
    style: dict = {}
    table = find_table(soup, ("脚質",), min_rows=3)
    if table is not None:
        rows = table_rows(table)
        for hi, cells in enumerate(rows[:3]):
            texts = [clean_text(c.get_text(" ", strip=True))
                     for c in cells]
            style_idx = header_index(texts, "脚質")
            name_idx = header_index(texts, "馬名")
            no_idx = header_index(texts, "馬番")
            if style_idx is None:
                continue
            name_to_no = {e.get("name"): n
                          for n, e in roster.items() if e}
            for row in rows[hi + 1:]:
                rt = [clean_text(c.get_text(" ", strip=True))
                      for c in row]
                if len(rt) <= style_idx:
                    continue
                label = next((s for s in STYLE_LABELS
                              if s in rt[style_idx]), None)
                if label is None:
                    continue
                number = _row_number(rt, no_idx)
                if number is None and name_idx is not None \
                        and len(rt) > name_idx:
                    number = name_to_no.get(rt[name_idx])
                    number = int(number) if number else None
                if number is not None:
                    style[str(number)] = label
            break
    if not sequences and not style:
        return None
    groups = {phase: [seq] for phase, seq in sequences.items()}
    extra = {}
    for number, entry in roster.items():
        extra[number] = {
            "name": (entry or {}).get("name"),
            "stretch": None,
            "style_class": style.get(number),
        }
    return {"pace_ai": parse_pace_label(html),
            "positions_groups": groups,
            "horses_extra": extra}


# ------------------------------------------------------------------
# コース分析（course-analysis：データ分析ページの集計表）
# ------------------------------------------------------------------

_COURSE_SECTIONS = (
    ("有利な枠順", ("枠順", "枠")),
    ("有利な脚質", ("脚質",)),
    ("得意な種牡馬", ("種牡馬",)),
    ("得意な騎手", ("騎手",)),
    ("得意な調教師", ("調教師",)),
)


def _course_cell(text: str):
    """集計表のセル：整数は int、小数は float、それ以外（%表記
    等）は文字列のまま。ページの値をそのまま構造化する。"""
    text = clean_text(text)
    value = to_int(text)
    if value is not None:
        return value
    value = to_float(text)
    if value is not None:
        return value
    return text


def parse_course_table(html: str):
    """コース分析の集計表1つ → 行のリスト [[ラベル, 値, ...]]。

    見出し行（勝率・出走等の列名の行）と空行は除く。ラベル列
    以外の列構成はページのまま保持する。
    """
    soup = BeautifulSoup(html, "html.parser")
    best = None
    for table in soup.find_all("table"):
        rows = table_rows(table)
        if len(rows) < 3:
            continue
        parsed = []
        for cells in rows:
            texts = [clean_text(c.get_text(" ", strip=True))
                     for c in cells]
            if len(texts) < 6 or not texts[0]:
                continue
            # 見出し行（列名の行）は、列名ラベルが3つ以上並ぶことで
            # 判定して除く（ラベル列の文言には依存しない）
            header_words = {"1着", "2着", "3着", "着外", "出走",
                            "勝率", "連対率", "複勝率", "単勝回収率",
                            "複勝回収率", "回収率"}
            if len(header_words & set(texts)) >= 3:
                continue
            parsed.append([texts[0]] + [_course_cell(t)
                                         for t in texts[1:]])
        if parsed and (best is None or len(parsed) > len(best)):
            best = parsed
    return best


def discover_course_tabs(html: str) -> dict:
    """コース分析ページのタブリンクから {セクション名: URL} を
    発見する（cid の番号順を仮定しない）。"""
    soup = BeautifulSoup(html, "html.parser")
    found: dict = {}
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "courseanalysis" not in href and "cid=" not in href:
            continue
        text = clean_text(a.get_text(" ", strip=True))
        for section, keys in _COURSE_SECTIONS:
            if section in found:
                continue
            if any(k in text for k in keys):
                found[section] = href
    return found


def parse_aggregation_period(html: str):
    soup = BeautifulSoup(html, "html.parser")
    text = clean_text(soup.get_text(" ", strip=True))
    m = re.search(r"過去\s*\d+\s*年間", text)
    return m.group(0).replace(" ", "") if m else None


# ------------------------------------------------------------------
# 調子偏差値（nk-judgements）/ 厩舎コメント（stable-comments）
# 既存の公開ページ収集スクリプト（arvexq_nk_page_collect.py）の
# パーサと同一ロジック。違いは取得にサインイン済みセッションを
# 使うこと（コメントの全頭分がセッション表示で返るため）。
# ------------------------------------------------------------------

_DEVIATION_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)")


def parse_barometer(html: str) -> dict | None:
    soup = BeautifulSoup(html, "html.parser")
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 3:
            continue
        header = [clean_text(c.get_text(" ", strip=True))
                  for c in rows[0].find_all(["td", "th"])]
        try:
            no_idx = next(i for i, h in enumerate(header)
                          if "馬番" in h)
            dev_idx = next(i for i, h in enumerate(header)
                           if "偏差値" in h)
        except StopIteration:
            continue
        out: dict = {}
        for tr in rows[1:]:
            cells = tr.find_all(["td", "th"])
            if len(cells) <= max(no_idx, dev_idx):
                continue
            no_text = clean_text(cells[no_idx].get_text(
                " ", strip=True))
            if not re.fullmatch(r"\d{1,2}", no_text):
                continue
            m = _DEVIATION_RE.match(clean_text(
                cells[dev_idx].get_text(" ", strip=True)))
            if not m:
                continue
            out[no_text] = float(m.group(1))
        if out:
            return out
    return None


def parse_stable_comments(html: str) -> dict | None:
    """コメント表が無いページは None（掲載なし＝正しい状態）。"""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", class_="Stable_Comment")
    if table is None:
        return None
    out: dict = {}
    current: str | None = None
    for tr in table.find_all("tr"):
        cells = tr.find_all(["td", "th"])
        if len(cells) >= 2:
            no_text = clean_text(cells[0].get_text(" ", strip=True))
            current = no_text if re.fullmatch(r"\d{1,2}", no_text) \
                else None
        elif len(cells) == 1 and current is not None:
            text = clean_text(cells[0].get_text(" ", strip=True))
            if text:
                out[current] = text
            current = None
    return out


# ------------------------------------------------------------------
# オッズ（odds）：出馬表のオッズ列（予想/実の別は見出しで判定）
# ＋ JRA は公式オッズ API（実オッズ）も併せて取る
# ------------------------------------------------------------------

def parse_shutuba_odds(html: str) -> dict | None:
    """出馬表のオッズ列 → {馬番: セル}。

    見出しに「予想」を含む列なら forecastWin、実オッズ列なら
    finalWin（複勝レンジが読めれば placeLow/placeHigh も）。
    出所を取り違えないための判定で、推測では昇格させない。
    """
    soup = BeautifulSoup(html, "html.parser")
    table = find_table(soup, ("馬名",), min_rows=3)
    if table is None:
        return None
    rows = table_rows(table)
    header_at, header = None, []
    for i, cells in enumerate(rows[:3]):
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if any("馬名" in t for t in texts):
            header_at, header = i, texts
            break
    if header_at is None:
        return None
    odds_idx = header_index(header, "オッズ")
    if odds_idx is None:
        return None
    is_forecast = "予想" in header[odds_idx]
    no_idx = header_index(header, "馬番")
    out: dict = {}
    for cells in rows[header_at + 1:]:
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if len(texts) <= odds_idx:
            continue
        number = _row_number(texts, no_idx)
        if number is None:
            continue
        cell_text = texts[odds_idx]
        win = to_float(cell_text)
        if win is None:
            m = re.search(r"(\d+(?:\.\d+)?)", cell_text)
            win = to_float(m.group(1)) if m else None
        if win is None or win <= 0:
            continue
        if is_forecast:
            out[str(number)] = {"forecastWin": win}
        else:
            entry = {"finalWin": win}
            rng = re.search(
                r"(\d+(?:\.\d+)?)\s*[-〜~]\s*(\d+(?:\.\d+)?)",
                cell_text)
            if rng:
                low, high = to_float(rng.group(1)), to_float(
                    rng.group(2))
                if low and high and high >= low:
                    entry["placeLow"] = low
                    entry["placeHigh"] = high
            out[str(number)] = entry
    return out or None


def _parse_jra_odds_payload(raw: str) -> dict:
    """JRA オッズ API の JSONP → {馬番: {"winOdds", "placeLow",
    "placeHigh"}}。mig-integration の netkeiba_odds_parser と
    同一の読み方（依存なしの純パーサ）。"""
    if not raw:
        return {}
    s = str(raw).strip()
    if not s.startswith("{"):
        m = re.search(r"\((\{.*\})\)\s*;?\s*$", s, re.S)
        if m:
            s = m.group(1)
    try:
        body = json.loads(s)
    except ValueError:
        return {}
    data = body.get("data") if isinstance(body, dict) else None
    odds = (data.get("odds") if isinstance(data, dict) else None) \
        or {}
    out: dict = {}
    win = odds.get("1") if isinstance(odds, dict) else None
    if isinstance(win, dict):
        for k, v in win.items():
            try:
                no = int(str(k))
            except ValueError:
                continue
            odd = None
            if isinstance(v, (list, tuple)) and v:
                odd = to_float(str(v[0]).replace(",", ""))
            elif isinstance(v, dict):
                for kk in ("odds", "win", "tan"):
                    if v.get(kk) not in (None, ""):
                        odd = to_float(v.get(kk))
                        break
            if odd is not None and odd > 0:
                out[no] = {"winOdds": odd}
    place = odds.get("2") if isinstance(odds, dict) else None
    if isinstance(place, dict):
        for k, v in place.items():
            try:
                no = int(str(k))
            except ValueError:
                continue
            low = high = None
            if isinstance(v, (list, tuple)):
                if len(v) > 0:
                    low = to_float(v[0])
                if len(v) > 1:
                    high = to_float(v[1])
                if high is None:
                    high = low
            elif isinstance(v, dict):
                for kk in ("low", "min", "placeOddsLow", "from"):
                    if v.get(kk) not in (None, ""):
                        low = to_float(v.get(kk))
                        break
                for kk in ("high", "max", "placeOddsHigh", "to"):
                    if v.get(kk) not in (None, ""):
                        high = to_float(v.get(kk))
                        break
                if high is None:
                    high = low
                if low is None:
                    low = high
            if low is not None and high is not None \
                    and high >= low and no in out:
                out[no]["placeLow"] = low
                out[no]["placeHigh"] = high
    return out


# ------------------------------------------------------------------
# 地方オッズページ（実オッズ）
# ------------------------------------------------------------------

def parse_nar_odds(html: str) -> dict | None:
    """nar.netkeiba.com/odds/index.html?type=b1 の単勝表 →
    {馬番: {"finalWin": ...}}（複勝レンジが同じ行にあれば併記）。
    発売前で表が無い・全て 0 の場合は None（値なしが正）。"""
    soup = BeautifulSoup(html, "html.parser")
    table = find_table(soup, ("単勝",), min_rows=3)
    if table is None:
        return None
    rows = table_rows(table)
    header_at, header = None, []
    for i, cells in enumerate(rows[:3]):
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if any("単勝" in t for t in texts):
            header_at, header = i, texts
            break
    if header_at is None:
        return None
    win_idx = header_index(header, "単勝")
    no_idx = header_index(header, "馬番")
    place_idx = header_index(header, "複勝")
    out: dict = {}
    for cells in rows[header_at + 1:]:
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if win_idx is None or len(texts) <= win_idx:
            continue
        number = _row_number(texts, no_idx)
        if number is None:
            continue
        win = to_float(texts[win_idx])
        if win is None or win <= 0:
            continue
        entry = {"finalWin": win}
        if place_idx is not None and len(texts) > place_idx:
            rng = re.search(r"(\d+(?:\.\d+)?)\s*[-〜~]\s*"
                            r"(\d+(?:\.\d+)?)", texts[place_idx])
            if rng:
                low, high = to_float(rng.group(1)), to_float(
                    rng.group(2))
                if low and high and high >= low:
                    entry["placeLow"] = low
                    entry["placeHigh"] = high
        out[str(number)] = entry
    return out or None


# ------------------------------------------------------------------
# 収集オーケストレーション
# ------------------------------------------------------------------

ALL_MATERIALS = ("speed", "newspaper", "pace", "pro", "course",
                 "odds", "judgements", "comments")


def venue_slug(track: str | None, race_id: str) -> str:
    if track and track in VENUE_SLUGS:
        return VENUE_SLUGS[track]
    return f"venue{race_id[4:6]}"


def track_from_code(race_id: str, circuit: str):
    code = race_id[4:6]
    if circuit == "jra":
        return JRA_VENUES.get(code)
    return NAR_VENUES_KNOWN.get(code)


class DayCollector:
    def __init__(self, session, date: str, out_root: Path,
                 delay: float, materials: tuple[str, ...]):
        self.session = session
        self.date = date
        self.out_root = out_root
        self.delay = delay
        self.materials = materials
        self.day_dir = out_root / date
        # circuit -> material -> {race_id: entry}
        self.store: dict[str, dict[str, dict]] = {
            c: {m: {} for m in
                ("entries", "speed", "newspaper", "pace", "pro",
                 "course", "odds", "judgements", "comments")}
            for c in ("jra", "nar")}
        self.course_cache: dict[tuple, dict] = {}
        self.failures: list[dict] = []
        self.targets: list[dict] = []
        self.venue_of_race: dict[str, tuple[str, str]] = {}

    # -- 失敗の名前つき記録 --------------------------------------
    def fail(self, circuit: str, race_id: str, aq_id: str,
             material: str, reason: str) -> None:
        item = {"date": self.date, "circuit": circuit,
                "raceId": race_id, "arvexqRaceId": aq_id,
                "material": material, "reason": reason,
                "source": "netkeiba_direct_collect"}
        self.failures.append(item)
        log(f"FAIL {aq_id} {material}: {reason}")

    def get(self, url: str, **kw) -> str:
        if self.delay:
            time.sleep(self.delay)
        return fetch(self.session, url, **kw)

    # -- 1レース分 ----------------------------------------------
    def collect_race(self, race_id: str, circuit: str) -> None:
        pc = PC_HOST[circuit]
        race_no = int(race_id[10:12])
        shutuba_url = f"https://{pc}/race/shutuba.html?race_id={race_id}"
        try:
            html = self.get(shutuba_url)
            describe_tables(html, f"shutuba {race_id}")
            entries = parse_shutuba(html)
            if entries is None:
                html = self.get(shutuba_url)
                entries = parse_shutuba(html)
            if entries is None:
                raise CollectError("shutuba parse empty")
        except CollectError as exc:
            self.fail(circuit, race_id, f"{circuit}-{self.date}-R{race_no}",
                      "race-entries", str(exc))
            return
        roster = entries["horses"]
        meta = entries["meta"]
        track = meta.get("track") or track_from_code(race_id, circuit) \
            or f"会場{race_id[4:6]}"
        aq_id = f"{circuit}-{self.date}-{track}-{race_no:02d}"
        self.venue_of_race[race_id] = (circuit, track)
        self.store[circuit]["entries"][race_id] = {"horses": roster}
        self.targets.append({
            "netkeiba_race_id": race_id, "arvexq_race_id": aq_id,
            "track": track, "race_no": race_no,
            "surface": meta.get("surface"),
            "distance": meta.get("distance"),
            "note": "netkeiba_direct_collect"})
        log(f"{aq_id} ({race_id}): entries {len(roster)} horses")

        if "speed" in self.materials:
            self._collect_speed(race_id, circuit, aq_id)
        if "newspaper" in self.materials:
            self._collect_newspaper(race_id, circuit, aq_id, html)
        if "pace" in self.materials:
            self._collect_pace(race_id, circuit, aq_id, roster, html)
        if "pro" in self.materials:
            self._collect_pro(race_id, circuit, aq_id, roster)
        if "course" in self.materials:
            self._collect_course(race_id, circuit, aq_id, track, meta)
        if "odds" in self.materials:
            self._collect_odds(race_id, circuit, aq_id, html)
        if circuit == "jra" and "judgements" in self.materials:
            self._collect_judgements(race_id, aq_id)
        if circuit == "jra" and "comments" in self.materials:
            self._collect_comments(race_id, aq_id, roster)
        self.write_parts(circuit, track)
        self.write_finals(circuit)

    def _collect_speed(self, race_id, circuit, aq_id):
        sp = SP_HOST[circuit]
        if circuit == "jra":
            url = f"https://{sp}/?pid=speed&race_id={race_id}"
        else:
            url = f"https://{sp}/race/speed.html?race_id={race_id}"
        try:
            html = self.get(url)
            describe_tables(html, f"speed {race_id}")
            main = _speed_table_parse(html, want_recent5=False)
            if main is None:
                html = self.get(url)
                main = _speed_table_parse(html, want_recent5=False)
            if main is None:
                raise CollectError("speed parse empty")
            recent5 = None
            link = discover_link(html, "近5走", "5走")
            if link:
                from urllib.parse import urljoin
                r5_url = urljoin(url, link)
                try:
                    r5_html = self.get(r5_url)
                    recent5 = _speed_table_parse(
                        r5_html, want_recent5=True)
                except CollectError:
                    recent5 = None
            for number, entry in main.items():
                entry["nk_recent5"] = (recent5 or {}).get(number)
            if recent5 is None:
                self.fail(circuit, race_id, aq_id, "speed-recent5",
                          "近5走ビューが取得できなかった")
            self.store[circuit]["speed"][race_id] = {"horses": main}
        except CollectError as exc:
            self.fail(circuit, race_id, aq_id, "speed", str(exc))

    def _collect_newspaper(self, race_id, circuit, aq_id, shutuba_html):
        pc = PC_HOST[circuit]
        url = f"https://{pc}/race/newspaper.html?race_id={race_id}"
        if self.delay:
            time.sleep(self.delay)
        try:
            result = fetch_and_parse(
                self.session, url,
                lambda h: parse_newspaper(h),
                f"newspaper {race_id}")
            self.store[circuit]["newspaper"][race_id] = result
            return
        except CollectError:
            pass
        link = discover_link(shutuba_html, "新聞")
        if link:
            from urllib.parse import urljoin
            try:
                result = fetch_and_parse(
                    self.session, urljoin(url, link),
                    lambda h: parse_newspaper(h),
                    f"newspaper {race_id}")
                self.store[circuit]["newspaper"][race_id] = result
                return
            except CollectError as exc:
                self.fail(circuit, race_id, aq_id, "newspaper",
                          str(exc))
                return
        self.fail(circuit, race_id, aq_id, "newspaper",
                  "newspaper page parse empty (template and "
                  "discovered link)")

    def _collect_pace(self, race_id, circuit, aq_id, roster,
                      shutuba_html):
        template = os.environ.get("NK_PACE_URL_TEMPLATE")
        pc = PC_HOST[circuit]
        candidates = []
        if template:
            candidates.append(template.format(host=pc, rid=race_id))
        candidates += [t.format(host=pc, rid=race_id)
                       for t in PACE_URL_CANDIDATES]
        link = discover_link(shutuba_html, "展開")
        if link:
            from urllib.parse import urljoin
            candidates.append(urljoin(
                f"https://{pc}/race/shutuba.html?race_id={race_id}",
                link))
        last_error = "no candidate produced positions"
        for url in candidates:
            try:
                html = self.get(url)
                describe_tables(html, f"pace {race_id}")
                result = parse_pace(html, roster)
            except CollectError as exc:
                last_error = str(exc)
                continue
            if result and result.get("positions_groups"):
                self.store[circuit]["pace"][race_id] = result
                return
            if result:
                last_error = "pace page parsed but no positions"
        self.fail(circuit, race_id, aq_id, "pace", last_error)

    def _collect_pro(self, race_id, circuit, aq_id, roster):
        pc = PC_HOST[circuit]
        collected: dict[str, dict] = {}
        for yosoka_id, key in ((19, "maria"), (20, "baba")):
            url = (f"https://{pc}/yoso/yoso_pro_opinion_detail.html"
                   f"?race_id={race_id}&yosoka_id={yosoka_id}")
            if self.delay:
                time.sleep(self.delay)
            try:
                values = fetch_and_parse(
                    self.session, url,
                    lambda h: parse_pro_opinion(h, roster),
                    f"pro {key} {race_id}")
                collected[key] = values
            except CollectError as exc:
                self.fail(circuit, race_id, aq_id, f"pro-{key}",
                          str(exc))
        if collected:
            self.store[circuit]["pro"][race_id] = {
                "maria": collected.get("maria", {}),
                "baba": collected.get("baba", {})}

    def _collect_course(self, race_id, circuit, aq_id, track, meta):
        surface = meta.get("surface")
        distance = meta.get("distance")
        cache_key = (circuit, track, surface, distance)
        if cache_key in self.course_cache:
            sections, period = self.course_cache[cache_key]
        else:
            pc = PC_HOST[circuit]
            base = (f"https://{pc}/race/data_list.html"
                    f"?race_id={race_id}&mode=courseanalysis")
            try:
                html = self.get(base)
                describe_tables(html, f"course {race_id}")
                period = parse_aggregation_period(html)
                tabs = discover_course_tabs(html)
                sections = {}
                for section, _keys in _COURSE_SECTIONS:
                    tab_url = tabs.get(section)
                    if tab_url is None:
                        continue
                    from urllib.parse import urljoin
                    tab_html = self.get(urljoin(base, tab_url))
                    rows = parse_course_table(tab_html)
                    if rows:
                        sections[section] = {"行": rows}
                if not sections:
                    # タブ発見ができない場合はこのページ自体の表を
                    # 見出しで分類して拾う（cid=0 の表が同居する形）
                    rows = parse_course_table(html)
                    if rows:
                        sections["有利な枠順"] = {"行": rows}
                if not sections:
                    raise CollectError("course tables parse empty")
            except CollectError as exc:
                self.fail(circuit, race_id, aq_id, "course",
                          str(exc))
                return
            self.course_cache[cache_key] = (sections, period)
        entry = {"arvexq_race_id": aq_id,
                 "コース": (f"{track}{surface or ''}"
                            f"{distance or ''}m"
                            if distance else track)}
        if period:
            entry["集計期間"] = period
        entry.update(sections)
        entry["_note"] = "netkeiba_direct_collect"
        self.store[circuit]["course"][race_id] = entry

    def _collect_odds(self, race_id, circuit, aq_id, shutuba_html):
        cells: dict = {}
        try:
            parsed = parse_shutuba_odds(shutuba_html)
            if parsed:
                cells.update(parsed)
        except Exception:  # noqa: BLE001 - 列が無いのは状態として扱う
            parsed = None
        if circuit == "jra":
            api = (f"https://race.netkeiba.com/api/"
                   f"api_get_jra_odds.html?race_id={race_id}&type=1")
            try:
                raw = self.get(api, min_bytes=10)
                actual = _parse_jra_odds_payload(raw)
                for no, values in actual.items():
                    entry = cells.setdefault(str(no), {})
                    entry["finalWin"] = values["winOdds"]
                    if "placeLow" in values:
                        entry["placeLow"] = values["placeLow"]
                        entry["placeHigh"] = values["placeHigh"]
            except CollectError:
                pass  # 発売前は API が返らないのが通常
        else:
            url = (f"https://nar.netkeiba.com/odds/index.html"
                   f"?race_id={race_id}&type=b1")
            try:
                html = self.get(url)
                actual = parse_nar_odds(html)
                if actual:
                    for no, values in actual.items():
                        entry = cells.setdefault(no, {})
                        entry.update(values)
            except CollectError:
                pass
        if cells:
            self.store[circuit]["odds"][race_id] = {"horses": cells}
        else:
            self.fail(circuit, race_id, aq_id, "odds",
                      "no odds cells (forecast column and odds "
                      "page both empty)")

    def _collect_judgements(self, race_id, aq_id):
        url = ("https://race.sp.netkeiba.com/barometer/"
               f"score.html?race_id={race_id}")
        if self.delay:
            time.sleep(self.delay)
        try:
            values = fetch_and_parse(
                self.session, url, parse_barometer,
                f"barometer {race_id}")
            self.store["jra"]["judgements"][race_id] = {
                "horses": {no: {"nkFormDev": v}
                           for no, v in values.items()}}
        except CollectError as exc:
            self.fail("jra", race_id, aq_id, "judgements", str(exc))

    def _collect_comments(self, race_id, aq_id, roster):
        url = ("https://race.sp.netkeiba.com/?pid=comment"
               f"&race_id={race_id}")
        try:
            html = self.get(url)
            describe_tables(html, f"comments {race_id}")
            comments = parse_stable_comments(html)
        except CollectError as exc:
            self.fail("jra", race_id, aq_id, "comments", str(exc))
            return
        if comments:
            horses = {}
            for no, text in comments.items():
                cell = {"comment": text}
                name = (roster.get(no) or {}).get("name")
                if name:
                    cell["name"] = name
                horses[no] = cell
            self.store["jra"]["comments"][race_id] = {
                "horses": horses, "published": True}
        else:
            # 掲載なしは正しい状態（失敗と区別する）
            self.store["jra"]["comments"][race_id] = {
                "horses": {}, "published": False}


# ------------------------------------------------------------------
# 出力（part ファイル＝チェックポイント / 箱の確定ファイル）
# ------------------------------------------------------------------

def _atomic_write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1)
                   + "\n", encoding="utf-8")
    tmp.replace(path)


_PART_SPECS = (
    # (store key, file stem, material label)
    ("speed", "speed-part-", "speed index"),
    ("newspaper", "newspaper-part-", "newspaper_marks_per_horse"),
    ("pace", "pace-part-", "pace forecast"),
    ("odds", "odds-part-", "odds forecast"),
    ("pro", "pro-part-", "pro index"),
    ("course", "course-part-", "course analysis"),
)


def _write_parts(self: DayCollector, circuit: str, track: str) -> None:
    box = self.day_dir / circuit
    slug = venue_slug(track, next(
        (rid for rid, (c, t) in self.venue_of_race.items()
         if c == circuit and t == track), "000000000000"))
    venue_rids = [rid for rid, (c, t) in self.venue_of_race.items()
                  if c == circuit and t == track]
    for store_key, stem, label in _PART_SPECS:
        if store_key not in self.materials:
            continue  # 対象外の材料の part は作らない
        races = {rid: self.store[circuit][store_key][rid]
                 for rid in venue_rids
                 if rid in self.store[circuit][store_key]}
        if not races:
            continue
        _atomic_write(box / f"{stem}{slug}.json", {
            "date": self.date, "material": label, "venue": track,
            "races": races})


DayCollector.write_parts = _write_parts


def _write_finals(self: DayCollector, circuit: str) -> None:
    box = self.day_dir / circuit
    store = self.store[circuit]
    date = self.date
    if store["entries"]:
        _atomic_write(box / "race-entries.json", {
            "date": date,
            "material": "race entries (horse name / jockey / "
                        "trainer per entered horse, from the "
                        "shutuba pages)",
            "source": "netkeiba_direct_collect",
            "races": store["entries"]})
    if "speed" in self.materials:
        races = store["speed"]
        _atomic_write(box / "speed-index.json", {
            "date": date, "material": "speed index",
            "coverage": {
                "races": sum(1 for r in races.values()
                             if r.get("horses")),
                "horses": sum(len(r.get("horses") or {})
                              for r in races.values()),
                "races_total_entries": len(races)},
            "races": races})
    if "newspaper" in self.materials:
        races = store["newspaper"]
        _atomic_write(box / "newspaper.json", {
            "coverage": {
                "horses": sum(len(r.get("horses") or {})
                              for r in races.values()),
                "horses_with_chokyo": sum(
                    1 for r in races.values()
                    for h in (r.get("horses") or {}).values()
                    if h.get("chokyo")),
                "horses_with_marks": sum(
                    1 for r in races.values()
                    for h in (r.get("horses") or {}).values()
                    if h.get("marks")),
                "races": len(races)},
            "date": date, "material": "newspaper_marks_per_horse",
            "races": races})
    if "pace" in self.materials:
        races = store["pace"]
        _atomic_write(box / "pace-forecast.json", {
            "date": date, "material": "pace forecast",
            "coverage": {
                "races": len(races),
                "horses_extra": sum(
                    len(r.get("horses_extra") or {})
                    for r in races.values()),
                "stretch_nonnull": sum(
                    1 for r in races.values()
                    for h in (r.get("horses_extra") or {}).values()
                    if h.get("stretch") is not None),
                "style_class_nonnull": sum(
                    1 for r in races.values()
                    for h in (r.get("horses_extra") or {}).values()
                    if h.get("style_class") is not None)},
            "races": races})
    if "pro" in self.materials:
        _atomic_write(box / "pro-index.json", store["pro"])
    if "odds" in self.materials:
        races = store["odds"]
        has_actual = any(
            "finalWin" in cell
            for r in races.values()
            for cell in (r.get("horses") or {}).values())
        _atomic_write(box / "odds.json", {
            "date": date, "material": "odds forecast",
            "note": "予想オッズ（発売前）" if not has_actual
                    else "予想オッズ＋実オッズ（取得時点）",
            "races": races})
    if "course" in self.materials:
        _atomic_write(box / "course-analysis.json", store["course"])
    if circuit == "jra" and "judgements" in self.materials:
        races = store["judgements"]
        _atomic_write(box / "nk-judgements.json", {
            "date": date, "material": "nk_judgements",
            "source": "race.sp.netkeiba.com/barometer/score.html "
                      "(signed-in direct fetch)",
            "races": races,
            "coverage": {
                "races": len(races),
                "horses": sum(len(r.get("horses") or {})
                              for r in races.values())}})
    if circuit == "jra" and "comments" in self.materials:
        races = store["comments"]
        _atomic_write(box / "stable-comments.json", {
            "date": date, "material": "stable_comments",
            "source": "race.sp.netkeiba.com/?pid=comment "
                      "(signed-in direct fetch)",
            "races": races,
            "coverage": {
                "racesChecked": len(races),
                "racesPublished": sum(
                    1 for r in races.values() if r.get("published")),
                "horses": sum(len(r.get("horses") or {})
                              for r in races.values()),
                "failedRaces": sum(
                    1 for f in self.failures
                    if f["material"] == "comments"
                    and f["circuit"] == "jra")}})
    status = {
        "date": date, "circuit": circuit,
        "collector": "netkeiba_direct_collect",
        "materials": {},
        "failures": [f for f in self.failures
                     if f["circuit"] == circuit],
    }
    for key, fname in (("entries", "race-entries"),
                       ("speed", "speed"), ("newspaper", "newspaper"),
                       ("pace", "pace"), ("pro", "pro"),
                       ("course", "course"), ("odds", "odds"),
                       ("judgements", "judgements"),
                       ("comments", "comments")):
        races = store[key]
        horses = 0
        for r in races.values():
            if not isinstance(r, dict):
                continue
            if key == "pro":
                horses += len(set((r.get("maria") or {}).keys())
                              | set((r.get("baba") or {}).keys()))
            elif key == "course":
                horses += 0  # コース分析はレース単位の材料
            else:
                horses += len(r.get("horses")
                              or r.get("horses_extra") or {})
        status["materials"][fname] = {
            "races": len(races), "horses": horses}
    _atomic_write(box / "collection-status.json", status)


DayCollector.write_finals = _write_finals


# ------------------------------------------------------------------
# 充足率ゲート（arvexq_material_coverage_check.py の判定定義と
# 等価な内蔵実装：書き出された確定ファイルを読み直して数える）
# ------------------------------------------------------------------

def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _races_of(payload) -> dict:
    if not isinstance(payload, dict):
        return {}
    races = payload.get("races")
    if isinstance(races, dict):
        return races
    return {k: v for k, v in payload.items()
            if isinstance(v, dict) and str(k).isdigit()}


def _is_num(value) -> bool:
    return isinstance(value, (int, float)) \
        and not isinstance(value, bool)


_GATE_MATERIALS = (
    # (材料名, ファイル名, 値の数え方) — checker と同じ定義
    ("speed", "speed-index.json", "present"),
    ("newspaper", "newspaper.json", "marks-dict"),
    ("pace", "pace-forecast.json", "pace-c3"),
    ("baba", "pro-index.json", "pro-baba"),
    ("judgements", "nk-judgements.json", "formdev"),
    ("comments", "stable-comments.json", "comments"),
    ("odds", "odds.json", "odds-cell"),
    ("course", "course-analysis.json", "course-entry"),
)
NOT_APPLICABLE_GATE = {"nar": ("judgements", "comments")}


def _gate_values(material: str, entry) -> set | None:
    """1レース分の「値のある馬番」の集合。対象外は None。"""
    if not isinstance(entry, dict):
        return set()
    if material == "speed":
        return set((entry.get("horses") or {}).keys())
    if material == "newspaper":
        return {n for n, h in (entry.get("horses") or {}).items()
                if isinstance(h, dict)
                and isinstance(h.get("marks"), dict)}
    if material == "pace":
        groups = (entry.get("positions_groups") or {}).get("c3") \
            or []
        out = set()
        for group in groups:
            if isinstance(group, list):
                out.update(str(n) for n in group)
        return out
    if material == "baba":
        return {str(n) for n, v in (entry.get("baba") or {}).items()
                if _is_num(v)}
    if material == "judgements":
        return {n for n, h in (entry.get("horses") or {}).items()
                if isinstance(h, dict)
                and _is_num(h.get("nkFormDev"))}
    if material == "comments":
        if entry.get("published") is False:
            return None
        return {n for n, h in (entry.get("horses") or {}).items()
                if isinstance(h, dict)
                and isinstance(h.get("comment"), str)
                and h["comment"].strip()}
    if material == "odds":
        # 素マップ形 {馬番: 単勝オッズ}（旧収集の JRA 形式）も
        # checker と同じく値として数える
        if "horses" not in entry:
            return {str(n) for n, v in entry.items()
                    if _is_num(v)}
        return {n for n, h in (entry.get("horses") or {}).items()
                if isinstance(h, dict)
                and any(_is_num(v) for v in h.values())}
    if material == "course":
        return {"*"} if entry else set()
    return set()


def run_gate(date: str, day_dir: Path, targets: list[dict],
             threshold: float, gated_materials: set) -> list[dict]:
    """書き出された箱を読み直して材料ごと・レース単位で数える。
    戻り値は閾値未満の失敗リスト（名前つき）。"""
    failures: list[dict] = []
    for circuit in ("jra", "nar"):
        box = day_dir / circuit
        circuit_targets = [
            t for t in targets
            if t["arvexq_race_id"].startswith(circuit + "-")]
        if not circuit_targets:
            continue
        entries = _races_of(_load_json(box / "race-entries.json"))
        payloads = {name: _load_json(box / fname)
                    for name, fname, _ in _GATE_MATERIALS}
        for target in circuit_targets:
            rid = target["netkeiba_race_id"]
            aq = target["arvexq_race_id"]
            roster = set((entries.get(rid) or {})
                         .get("horses", {}).keys())
            if not roster:
                failures.append({
                    "race": aq, "netkeibaRaceId": rid,
                    "material": "race-entries", "values": 0,
                    "roster": 0, "rate": 0.0})
                continue
            for name, _fname, _kind in _GATE_MATERIALS:
                if name not in gated_materials:
                    continue
                if name in NOT_APPLICABLE_GATE.get(circuit, ()):
                    continue
                payload = payloads[name]
                entry = None
                if name == "course":
                    raw = payload if isinstance(payload, dict) \
                        else {}
                    entry = raw.get(rid) or raw.get(aq)
                elif name == "baba":
                    entry = _races_of(payload).get(rid)
                else:
                    entry = _races_of(payload).get(rid)
                values = _gate_values(name, entry)
                if values is None:
                    continue  # 掲載なしが正しい状態（コメント）
                if name == "course":
                    rate = 1.0 if entry else 0.0
                    count = len(roster) if entry else 0
                else:
                    count = len(values & roster)
                    rate = count / len(roster)
                if rate < threshold:
                    failures.append({
                        "race": aq, "netkeibaRaceId": rid,
                        "material": name, "values": count,
                        "roster": len(roster),
                        "rate": round(rate, 4),
                        "filePresent": payload is not None})
            # 新聞の全列チェック（中央の CP 列まるごと欠けの検知）
            if circuit == "jra" and "newspaper" in gated_materials:
                news = _races_of(payloads["newspaper"]).get(rid) \
                    or {}
                tipsters = set()
                for h in (news.get("horses") or {}).values():
                    if isinstance(h, dict):
                        tipsters |= set((h.get("marks") or {}).keys())
                if tipsters and "CP予想" not in tipsters:
                    failures.append({
                        "race": aq, "netkeibaRaceId": rid,
                        "material": "newspaper-cp-column",
                        "values": 0, "roster": len(roster),
                        "rate": 0.0, "filePresent": True})
    return failures


# ------------------------------------------------------------------
# 対象レースの解決と main
# ------------------------------------------------------------------

def race_list_for_date(session, date: str, circuit: str) -> list:
    ymd = date.replace("-", "")
    pc = PC_HOST[circuit]
    for path in ("race_list.html", "race_list_sub.html"):
        url = f"https://{pc}/top/{path}?kaisai_date={ymd}"
        try:
            html = fetch(session, url, min_bytes=500)
        except CollectError:
            continue
        ids = sorted(set(re.findall(r"race_id=(\d{12})", html)))
        if ids:
            return ids
    return []


def resolve_targets(session, args) -> list[tuple[str, str]]:
    """[(netkeiba race_id, circuit)] を決める。"""
    out: list[tuple[str, str]] = []
    if args.targets_file:
        payload = _load_json(Path(args.targets_file))
        for target in (payload or {}).get("targets") or []:
            rid = str(target.get("netkeiba_race_id") or "")
            aq = str(target.get("arvexq_race_id") or "")
            if rid and aq.startswith(("jra-", "nar-")):
                out.append((rid, aq.split("-", 1)[0]))
        return out
    if args.race_ids:
        for rid in args.race_ids.split(","):
            rid = rid.strip()
            if not rid or not re.fullmatch(r"\d{12}", rid):
                continue
            # 会場コード 01-10 は中央、それ以外は地方（netkeiba の
            # 会場コード体系。帯広は別サイトで本収集の対象外）
            circuit = "jra" if 1 <= int(rid[4:6]) <= 10 else "nar"
            out.append((rid, circuit))
        return out
    circuits = [c.strip() for c in args.circuits.split(",")
                if c.strip() in ("jra", "nar")]
    for circuit in circuits:
        for rid in race_list_for_date(session, args.date, circuit):
            out.append((rid, circuit))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True,
                        help="対象日 YYYY-MM-DD")
    parser.add_argument("--out-root", required=True,
                        help="出力ルート（<out-root>/<date>/{jra,nar}）")
    parser.add_argument("--race-ids",
                        help="カンマ区切りの netkeiba race_id")
    parser.add_argument("--targets-file",
                        help="course-analysis-targets.json")
    parser.add_argument("--circuits", default="jra,nar")
    parser.add_argument("--materials", default=",".join(ALL_MATERIALS),
                        help="対象材料（カンマ区切り）")
    parser.add_argument("--delay-sec", type=float, default=0.7)
    parser.add_argument("--threshold", type=float, default=0.90)
    parser.add_argument("--no-gate", action="store_true",
                        help="充足率ゲートで exit 1 にしない")
    args = parser.parse_args()
    materials = tuple(m.strip() for m in args.materials.split(",")
                      if m.strip() in ALL_MATERIALS)

    try:
        session = login()
    except CollectError as exc:
        log(f"FAIL: {exc}")
        return 2
    targets = resolve_targets(session, args)
    if not targets:
        log("FAIL: 対象レースが決まらない（開催なし、または"
            "レース一覧が取得できなかった）")
        return 2
    log(f"targets: {len(targets)} races "
        f"(jra={sum(1 for _, c in targets if c == 'jra')}, "
        f"nar={sum(1 for _, c in targets if c == 'nar')})")

    collector = DayCollector(session, args.date,
                             Path(args.out_root), args.delay_sec,
                             materials)
    for race_id, circuit in targets:
        try:
            collector.collect_race(race_id, circuit)
        except Exception as exc:  # noqa: BLE001 - 1レースの異常で全体を止めない
            collector.fail(circuit, race_id, race_id, "race",
                           f"unexpected: {type(exc).__name__}: {exc}")
    for circuit in ("jra", "nar"):
        collector.write_finals(circuit)
    day_dir = Path(args.out_root) / args.date
    _atomic_write(day_dir / "course-analysis-targets.json", {
        "date": args.date,
        "targets": sorted(
            collector.targets,
            key=lambda t: (t["arvexq_race_id"],))})
    _atomic_write(day_dir / "collection-failures.json", {
        "date": args.date,
        "collector": "netkeiba_direct_collect",
        "failures": collector.failures})

    gate_materials = {{"pro": "baba"}.get(m, m) for m in materials}
    failures = run_gate(args.date, day_dir, collector.targets,
                        args.threshold, gate_materials)
    for failure in failures:
        log(f"GATE FAIL {failure['race']} {failure['material']}: "
            f"{failure['values']}/{failure['roster']} "
            f"(rate {failure['rate']})")
    log(f"summary: races={len(collector.targets)} "
        f"collection_failures={len(collector.failures)} "
        f"gate_failures={len(failures)}")
    if failures and not args.no_gate:
        log("RESULT: FAIL (coverage gate)")
        return 1
    if failures:
        log("RESULT: gate failures present (--no-gate)")
    else:
        log("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
