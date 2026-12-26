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
    course-analysis / nk-judgements /
    stable-comments / odds / race-entries / horse-analysis
    の各 JSON と、会場別 part ファイル群、および日付直下の
    race-details/（持ちタイム・対戦表の元データ）と
    horse-profiles.json（血統、arvexq-horse-profiles-v1））。
    ビルダー（scripts/arvexq_nk_materials_build.py）がそのまま
    読める。
  * 各馬評価（horse-analysis）は、SP 版画面が使う race_api
    AplFreqSum JSON API からレース単位で取得する。各馬の評価と
    API が返す血統・調教師情報を保存し、API状態・未取得馬を
    名前つきで失敗記録に残す。
  * 血統と過去走は db.netkeiba.com の公開ページ（ログイン
    不要）から取る。過去走は馬ごとの全履歴（result ページ）
    をパースし、race-details の allPastRuns / recentRaces に
    する（対戦表の結合に要るレース番号・レースID も結果表の
    R 列とレースリンクから取る）。
  * 新聞の印は、PC 新聞ビューの印表が JS 描画で素の HTML に
    含まれないため、ページが裏で呼ぶ JSONP API（予想家一覧
    api_get_pro_yoso_list_v2 と本紙 api_get_yoso_data）から
    取る。調教（短評＋評価）は新聞ページ内の調教表が正。
  * タイム指数の近5走は mode=past ビュー（2段見出しの
    Past 表）を専用パーサで読む。
  * 馬ページは <out-root>/_horse_cache に永続キャッシュし
    （日を跨いで再利用、結果由来は対象日以降の取得分のみ）、
    取得は控えめな並列（既定3・間隔制限つき）で行う。
  * 書き出しは既存ボックスとマージする（今回取れた値で
    更新し、今回取れなかったレース・欠けた値は既存を
    保持する）。再実行でデータが減ることはない。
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
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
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


def page_facts(html: str) -> dict:
    """ページの素性を短く要約する（失敗理由と NK_DEBUG 診断の
    共通部品）。認証情報は含まない：タイトル・バイト数・表の数・
    印字形の数・プレミアム見本箱／案内ページらしさだけ。

    実走（2026-11-30）で newspaper が 104 bytes の短い本文を返し、
    ログだけでは正体が分からなかったための追加。短い本文や
    案内ページは「材料が空」と区別して記録する。
    """
    soup = BeautifulSoup(html, "html.parser")
    title = ""
    if soup.title is not None:
        title = clean_text(soup.title.get_text(" ", strip=True))[:80]
    text = soup.get_text(" ", strip=True)
    return {
        "title": title,
        "bytes": len(html),
        "tables": len(soup.find_all("table")),
        "markGlyphs": sum(text.count(g) for g in "◎○▲△☆"),
        "premiumSample": soup.find(
            class_="Newspaper_PremiumSampleBox") is not None,
        "guideLike": ("ログイン" in text or "会員登録" in text)
        and "出馬表" not in text and "馬名" not in text,
    }


def facts_str(facts: dict) -> str:
    return (f"title={facts['title']!r} bytes={facts['bytes']} "
            f"tables={facts['tables']} "
            f"markGlyphs={facts['markGlyphs']} "
            f"premiumSample={facts['premiumSample']} "
            f"guideLike={facts['guideLike']}")


def context_snippets(html: str, needles: list[str],
                     width: int = 56, limit: int = 3) -> list[str]:
    """ページ本文から needle の出現箇所の前後を切り出す
    （NK_DEBUG と失敗理由用。馬名など公開情報だけを対象にし、
    認証情報はページに含まれない）。"""
    soup = BeautifulSoup(html, "html.parser")
    text = clean_text(soup.get_text(" ", strip=True))
    out: list[str] = []
    for needle in needles:
        if not needle:
            continue
        at = text.find(needle)
        if at < 0:
            continue
        out.append(text[max(0, at - 8):at + width])
        if len(out) >= limit:
            break
    return out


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


def describe_page(html: str, label: str) -> None:
    """NK_DEBUG=1 のとき、ページ全体の構造診断を出す
    （タイトル・表の一覧・リンクの一覧）。次回実走で読み取り
    対象の所在を特定するためのもので、認証情報は含まない。"""
    if not DEBUG:
        return
    debug(f"{label}: {facts_str(page_facts(html))}")
    describe_tables(html, label)
    soup = BeautifulSoup(html, "html.parser")
    anchors = soup.find_all("a", href=True)
    debug(f"{label}: {len(anchors)} link(s)")
    for a in anchors[:40]:
        text = clean_text(a.get_text(" ", strip=True))[:24]
        debug(f"  link text={text!r} href={a['href'][:110]!r}")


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

COOKIE_FILE_ENV = "NETKEIBA_COOKIE_FILE"


def _saved_session() -> requests.Session | None:
    """A session from the cookies a previous run saved (2026-12-08:
    netkeiba began refusing logins from the runners after several in
    one day; one login per night, reused, keeps that from recurring).
    None when there is no usable saved nkauth cookie."""
    saved = None
    path = os.environ.get(COOKIE_FILE_ENV, "").strip()
    # The owner's registered cookie wins over the runner cache, so a
    # re-exported cookie takes effect on the very next run.
    if path and os.path.exists(path) \
            and not os.environ.get("NETKEIBA_COOKIES", "").strip():
        try:
            saved = json.load(open(path, encoding="utf-8"))
        except Exception:
            saved = None
    if saved is None:
        # The owner's own browser session (secret NETKEIBA_COOKIES,
        # 2026-12-08): netkeiba refuses logins from the runners, so
        # the owner logs in on a computer and registers the cookie
        # header ("nkauth=...; other=...") or Cookie-Editor's JSON.
        raw = os.environ.get("NETKEIBA_COOKIES", "").strip()
        if raw.lower().startswith("cookie:"):
            raw = raw[7:].strip()
        if raw:
            try:
                parsed = json.loads(raw)
                saved = [{"name": c["name"], "value": c["value"],
                          "domain": c.get("domain") or ".netkeiba.com", "path": c.get("path") or "/"}
                         for c in parsed if isinstance(c, dict) and c.get("name")]
            except (ValueError, TypeError):
                saved = []
                for part in raw.split(";"):
                    if "=" in part:
                        k, v = part.strip().split("=", 1)
                        saved.append({"name": k.strip(), "value": v.strip(),
                                      "domain": ".netkeiba.com", "path": "/"})
    if not saved:
        return None
    if not isinstance(saved, list):
        return None
    # 2026-12-10: a header string exported on the owner's iPhone
    # carried cookies requests cannot send (non-latin-1 text), and
    # every request failed, the race list too.  Keep the ones that can
    # be sent and say how many were dropped.
    def _sendable(c):
        try:
            name, value = str(c.get("name") or ""), str(c.get("value") or "")
            (name + "=" + value).encode("latin-1")
        except UnicodeEncodeError:
            return False
        return bool(name) and not any(ch in name for ch in " \t\r\n;=,")
    kept = [c for c in saved if _sendable(c)]
    if len(kept) < len(saved):
        log(f"login: dropped {len(saved) - len(kept)} unsendable cookie(s) "
            f"of {len(saved)}")
    saved = kept
    if not any(c.get("name") == "nkauth" for c in saved):
        return None
    session = requests.Session()
    session.headers.update({"User-Agent": UA})
    for c in saved:
        session.cookies.set(c["name"], c["value"], domain=c.get("domain") or ".netkeiba.com",
                            path=c.get("path") or "/")
    log("login: reusing the saved session cookies (no login request)")
    return session


def save_session(session: requests.Session) -> None:
    path = os.environ.get(COOKIE_FILE_ENV, "").strip()
    if not path or not session.cookies.get("nkauth"):
        return
    cookies = [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path}
               for c in session.cookies]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cookies, fh)
    os.chmod(path, 0o600)


def login() -> requests.Session:
    reused = _saved_session()
    if reused is not None:
        return reused
    session = _login_fresh()
    save_session(session)
    return session


def _login_fresh() -> requests.Session:
    """Authenticate using the live login form's action and hidden fields."""
    login_id = os.environ.get("NETKEIBA_ID", "").strip()
    password = os.environ.get("NETKEIBA_PASSWORD", "")
    if not login_id or not password:
        raise CollectError("NETKEIBA_ID / NETKEIBA_PASSWORD が未設定")
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Referer": "https://regist.netkeiba.com/?pid=login"})
    try:
        page = session.get("https://regist.netkeiba.com/?pid=login", timeout=45)
        page.raise_for_status()
    except requests.RequestException as exc:
        raise CollectError(f"netkeibaログイン画面取得失敗 ({type(exc).__name__})") from exc
    soup = BeautifulSoup(page.text, "html.parser")
    form = next((f for f in soup.find_all("form")
                 if f.select_one('input[name="login_id"]')
                 and f.select_one('input[name="pswd"]')), None)
    if form is None:
        forms = [{"action": f.get("action", ""), "method": f.get("method", "get"),
                  "inputs": [x.get("name") for x in f.select("input[name]")]}
                 for f in soup.find_all("form")]
        log(f"netkeiba login form diagnostic: forms={forms[:8]}")
        raise CollectError("netkeibaログイン画面にID/パスワード入力フォームが見つからない")
    from urllib.parse import urljoin
    action = urljoin(page.url, form.get("action") or page.url)
    method = (form.get("method") or "get").lower()
    payload = {x.get("name"): x.get("value", "") for x in form.select('input[type="hidden"][name]')}
    payload["login_id"], payload["pswd"] = login_id, password
    try:
        if method == "get":
            response = session.get(action, params=payload, timeout=45, allow_redirects=True)
        else:
            response = session.post(action, data=payload, timeout=45, allow_redirects=True)
    except requests.RequestException as exc:
        raise CollectError(f"netkeiba認証送信で通信エラー ({type(exc).__name__})") from exc
    finally:
        payload.clear()
        password = ""
    result_soup = BeautifulSoup(response.text, "html.parser")
    body_text = result_soup.get_text(" ", strip=True)
    explicit_error = any(term in body_text for term in (
        "ログインIDまたはパスワードが正しくありません", "ログインできませんでした",
        "認証に失敗しました", "パスワードが正しくありません"))
    if response.status_code >= 400 or not session.cookies.get("nkauth") or explicit_error:
        title = clean_text(result_soup.title.get_text(" ", strip=True))[:100] if result_soup.title else ""
        log("login diagnostic: " + f"HTTP={response.status_code}; final_host={response.url.split('/', 3)[2]}; "
            f"title={title!r}; cookie_names={sorted({c.name for c in session.cookies})}; "
            f"form_action_host={action.split('/', 3)[2]}; form_method={method}; "
            f"explicit_error={explicit_error}; body_bytes={len(response.content)}")
        raise CollectError("netkeiba認証失敗: nkauth Cookie未発行または認証エラー")
    log("login: live account form submitted; nkauth cookie issued")
    return session

def fetch(session: requests.Session, url: str, **kw) -> str:
    """GET して本文だけを返す（fetch_full の薄いラッパ）。"""
    text, _final = fetch_full(session, url, **kw)
    return text


def _access_failure(session: requests.Session, final_url: str,
                    status: int, text: str) -> str | None:
    """Distinguish an expired login from an authenticated Premium denial."""
    cookies = getattr(session, "cookies", None)
    if cookies is not None and not cookies.get("nkauth"):
        return "SESSION_EXPIRED: nkauth cookie is no longer present"
    if ("regist.netkeiba.com" in final_url
            and re.search(r"[?&]pid=login(?:&|$)", final_url)):
        return "SESSION_EXPIRED: redirected to the login page"
    if status in (401, 403):
        return f"PREMIUM_ACCESS_DENIED: HTTP {status}"
    premium_gates = (
        "プレミアム会員限定コンテンツ",
        "プレミアム会員限定",
        "有料会員限定コンテンツ",
        "有料会員限定",
        "会員限定コンテンツ",
    )
    if any(marker in text for marker in premium_gates):
        return "PREMIUM_ACCESS_DENIED: membership gate in response"
    return None


def fetch_full(session: requests.Session, url: str, *,
               min_bytes: int = 200, referer: str | None = None,
               headers: dict | None = None) -> tuple[str, str]:
    """GET（通信エラーのみ自動で最大3回）。戻り値は
    (本文, リダイレクト後の最終URL)。

    短すぎる本文は失敗扱い（途中で切れた本文をパースして
    「空の材料」にしないため）。失敗時は最終 URL と本文の
    断片を理由に残す（2026-11-30 の実走で newspaper が
    104 bytes を返し、正体不明だったため。断片はリダイレクト
    先の案内文などで、認証情報は含まない）。
    最終URLは、詳細ページが案内・一覧へ転送された場合の
    切り分けに使う（プロ予想詳細の実走#2診断）。"""
    req_headers = dict(headers) if headers else {}
    if referer:
        req_headers.setdefault("Referer", referer)
    last: Exception | None = None
    for attempt in range(3):
        try:
            resp = session.get(url, timeout=30,
                               headers=req_headers or None)
            final_url = resp.url
            access_failure = _access_failure(
                session, final_url, resp.status_code, resp.text)
            if access_failure:
                raise CollectError(
                    f"{access_failure}: {url} (final: {final_url})")
            if resp.status_code == 404:
                raise CollectError(f"404: {url} (final: {final_url})")
            if resp.status_code != 200:
                raise CollectError(
                    f"HTTP {resp.status_code}: {url} "
                    f"(final: {final_url})")
            text = resp.text
            if len(text) < min_bytes:
                snippet = clean_text(text)[:160]
                raise CollectError(
                    f"short body ({len(text)} bytes): {url} "
                    f"(final: {final_url}) body={snippet!r}")
            if final_url != url:
                debug(f"redirect: {url} -> {final_url}")
            return text, final_url
        except requests.RequestException as exc:
            last = exc
            time.sleep(2 + attempt * 2)
    raise CollectError(f"fetch failed: {url} ({last})")


def post_json(session: requests.Session, url: str, data: dict, *,
              referer: str | None = None,
              headers: dict | None = None) -> tuple[dict, str]:
    """POST an XHR JSON request, retrying transport failures only."""
    req_headers = {
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)
    if referer:
        req_headers.setdefault("Referer", referer)
    last: Exception | None = None
    for attempt in range(3):
        try:
            response = session.post(
                url, data=data, timeout=30, headers=req_headers)
            final_url = response.url
            text = response.text or ""
            access_failure = _access_failure(
                session, final_url, response.status_code, text)
            if access_failure:
                raise CollectError(
                    f"{access_failure}: {url} (final: {final_url})")
            if response.status_code != 200:
                raise CollectError(
                    f"HTTP {response.status_code}: {url} "
                    f"(final: {final_url})")
            try:
                payload = json.loads(text)
            except (TypeError, ValueError) as exc:
                raise CollectError(
                    f"JSON response parse failed: {url} "
                    f"(final: {final_url}, bytes={len(text)})") from exc
            if not isinstance(payload, dict):
                raise CollectError(
                    f"JSON response is not an object: {url}")
            return payload, final_url
        except requests.RequestException as exc:
            last = exc
            if attempt < 2:
                time.sleep(2 + attempt * 2)
    raise CollectError(
        f"POST failed after 3 attempts: {url} "
        f"({type(last).__name__ if last else 'unknown error'})")


def fetch_and_parse(session, url, parser, label, **kw):
    """取得→パース。パース結果が空なら1回だけ再取得して再パース
    し、それでも空なら CollectError（呼び出し側が名前つきで記録）。
    失敗理由にはページの素性（タイトル等）を添える。"""
    last_error: Exception | None = None
    facts = ""
    for attempt in range(2):
        html = fetch(session, url, **kw)
        describe_page(html, label)
        facts = facts_str(page_facts(html))
        try:
            result = parser(html)
        except Exception as exc:  # noqa: BLE001 - パース例外も失敗として記録
            last_error = exc
            result = None
        if result:
            return result
    raise CollectError(
        f"parse empty: {label} [{facts}]"
        + (f" ({last_error})" if last_error else ""))


# ------------------------------------------------------------------
# 表ユーティリティ（見出し駆動：列位置は見出しから決める）
# ------------------------------------------------------------------

def table_rows(table) -> list[list]:
    """表の全行をセル要素のリストで返す。"""
    return [tr.find_all(["td", "th"], recursive=False)
            for tr in table.find_all("tr")]


def header_index(cells_text: list[str], *keywords: str):
    """見出しテキストにキーワードを含む列の位置（無ければ None）。

    照合は空白を除いて行う（実ページの見出しは「馬 番」のように
    字間に空白が入るため、そのままだと「馬番」で引けない）。
    区切り文字（｜）も除く（タイム指数表の「コ｜ス」見出しが
    「コース」で引けない実例があるため）。"""
    def flat(s: str) -> str:
        return (s.replace(" ", "").replace("　", "")
                 .replace("｜", "").replace("|", ""))
    for i, text in enumerate(cells_text):
        if any(flat(k) in flat(text) for k in keywords):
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

_SCRATCH_CELL_TEXTS = {"取消", "除外", "出走取消", "競走除外", "取 消", "除 外"}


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
    trs = table.find_all("tr")
    for row_i, cells in enumerate(rows[header_at + 1:], start=header_at + 1):
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if len(texts) <= name_idx:
            continue
        tr_classes = " ".join(trs[row_i].get("class") or []) \
            if row_i < len(trs) else ""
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
        # 取消・除外: netkeiba marks the row (class "Cancel") and
        # writes 取消/除外 in a cell. Keep the horse but flag it, so
        # the gate and the original model leave it out.
        if "Cancel" in tr_classes or any(
                t in _SCRATCH_CELL_TEXTS for t in texts):
            entry["scratched"] = True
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
    race_data = soup.find("div", class_="RaceData01")
    if race_data is not None:
        head_zone.append(clean_text(
            race_data.get_text(" ", strip=True)))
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
    ("nk_course", ("コース", "コス")),
)
_SPEED_RECENT = (("3走前", 0), ("2走前", 1), ("前走", 2))
_SPEED_RECENT5 = (("5走前", 0), ("4走前", 1), ("3走前", 2),
                  ("2走前", 3), ("前走", 4))


def _visible_cell_text(cell) -> str:
    """セルの可視テキスト（並べ替え用の隠し要素を除く）。

    タイム指数表の各セルには Sort_Function_Data_Hidden の
    span（値＋1000 の並べ替えキー）が埋め込まれており、
    get_text で連結すると「1086 86」のように化けて数値に
    読めなくなる（実走#4 で要約列が全て None になった原因）。
    隠し span を落としてから読む。
    """
    parts: list[str] = []

    def walk(node):
        for child in node.children:
            if isinstance(child, str):
                parts.append(child)
            elif hasattr(child, "children"):
                classes = child.get("class") or []
                if "Sort_Function_Data_Hidden" in classes:
                    continue
                walk(child)

    walk(cell)
    return clean_text(" ".join(parts))


def _speed_main_table(soup):
    """タイム指数ページの主表を選ぶ。

    馬名を含む表のうち、指数の見出し（最高／平均）も含む
    表を優先し、その中で最も行数の多いものを返す。
    最初に一致した表を返すと、先頭にある小さい表を掴んで
    先頭3頭しか読めなかった（2026-12-19 の収集で中央・
    地方とも全レース3頭だけになった実測を受けて、
    2026-12-20 に変更）。
    """
    best = None  # (距離/コース見出しあり, 指数見出しあり, 行数, table)
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 3:
            continue
        head_text = ""
        for tr in rows[:3]:
            head_text += " ".join(
                clean_text(c.get_text(" ", strip=True))
                for c in tr.find_all(["td", "th"]))
        if "馬名" not in head_text:
            continue
        has_speed = "最高" in head_text or "平均" in head_text
        # 同じページに近5走の Past 表（2段見出し・過去1年最高／
        # 5走平均）が同居すると、見出し行の分だけ行数が多く
        # なり主表より優先されてしまう。Past 表には距離／
        # コース列が無く、掴むと同距離・同コースが欠け近走も
        # ずれるため、距離／コース見出しのある表を最優先する。
        has_summary = "距離" in head_text or "コース" in head_text
        score = (has_summary, has_speed, len(rows))
        if best is None or score > best[0]:
            best = (score, table)
    return best[1] if best else None


def _speed_page_is_teaser(html: str) -> bool:
    """プレミアム未認証時に返る、先頭3頭だけの無料プレビューか。

    セッションのプレミアムが失効しても nkauth Cookie 自体は
    残るため、通常の認証チェック（Cookie の有無・ログイン画面
    への転送・HTTP ステータス）では検出できない。プレビュー
    ページの表は先頭3頭だけで、続きに「続きはプレミアム
    サービス…ご覧になれます」の案内が入る（2026-12-21 に
    実ページで確認）。これを成功と誤認すると、3頭だけの材料を
    「取得済み」として書き出し、プレミアム判定まで confirmed に
    なってしまう（2026-12-19〜21 に中央・地方とも全レース
    3頭だけになった障害の実体）。
    """
    flat = re.sub(r"\s+", "", html or "")
    return "続きはプレミアムサービス" in flat \
        or "プレミアムサービスでご覧になれます" in flat


def _speed_table_parse(html: str, want_recent5: bool):
    """タイム指数ページの主表を、見出し駆動で読む。

    want_recent5=False: {馬番: {name, nk_best, nk_avg5, nk_dist,
    nk_course, nk_recent[3]}}、True: {馬番: [5走分]}。
    値が無いセルは None（"-" や空欄は「値なし」として扱う）。

    近5走モードは parse_speed_recent5（2段見出しの Past 表
    専用）に委譲する。
    """
    if want_recent5:
        return parse_speed_recent5(html)
    soup = BeautifulSoup(html, "html.parser")
    table = _speed_main_table(soup)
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
    if not recent_at and header_at + 1 < len(rows):
        # 2段見出しの形：1段目の「近走成績」(colspan=3) の下に
        # 2段目の 3走/2走/前走 が並ぶ。論理列は1段目の
        # colspan 展開で決める（データ行は物理＝論理）。
        sub = [clean_text(c.get_text(" ", strip=True))
               for c in rows[header_at + 1]]
        if any("3走" in t for t in sub) \
                and any("前走" in t for t in sub):
            logical = 0
            run_start = None
            for cell in rows[header_at]:
                label = clean_text(
                    cell.get_text(" ", strip=True))
                if "近走成績" in label:
                    run_start = logical
                    break
                try:
                    logical += int(cell.get("colspan") or 1)
                except (TypeError, ValueError):
                    logical += 1
            if run_start is not None:
                recent_at = {0: run_start, 1: run_start + 1,
                             2: run_start + 2}
    if "nk_avg5" not in col_at and not recent_at:
        return None
    for cells in rows[header_at + 1:]:
        texts = [_visible_cell_text(c) for c in cells]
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
                value = to_int(texts[idx])
                if value is None:
                    # 近走セルが「場名・ペース・指数（馬場指数）」
                    # の文章形式の場合は指数だけを抜く。
                    value = _speed_run_value(texts[idx])
                entry["nk_recent"][pos] = value
        out[str(number)] = entry
    return out or None


_SPEED_RUN_VALUE_RE = re.compile(r"[HMS]\s*(\d{1,3})\s*\(")
_SPEED_RUN_VALUE_FALLBACK_RE = re.compile(r"(\d{1,3})\s*\(-?\d+\)")


def _speed_run_value(text: str):
    """近走成績セル → タイム指数（int）。

    セルは「東京芝1600 S 88 (-20)」の形（場名・芝ダ・距離、
    ペース H/M/S、タイム指数、括弧内は馬場指数）。指数は
    ペース記号の直後にある数値。素の整数セルにも対応する。
    読めなければ None（作らない）。
    """
    if text is None:
        return None
    plain = to_int(text)
    if plain is not None:
        return plain
    m = _SPEED_RUN_VALUE_RE.search(text)
    if m:
        return int(m.group(1))
    m = _SPEED_RUN_VALUE_FALLBACK_RE.search(text)
    if m:
        return int(m.group(1))
    return None


def _speed_run_source(text: str):
    """Past 表の文章形式セル（「東京芝1400 S 86 (-20)」）→
    その指数を出したレースの出所 {track, surface, distance,
    value}。指数の値そのものは _speed_run_value と同じ読み。
    競馬場名で始まらないセル・指数が読めないセルは None
    （作らない）。"""
    if not text:
        return None
    text = str(text).strip()
    track = None
    rest = ""
    for venue in sorted(ALL_VENUE_NAMES, key=len, reverse=True):
        if text.startswith(venue):
            track, rest = venue, text[len(venue):]
            break
    if track is None:
        return None
    surface = distance = None
    m = re.match(r"(芝|ダート|ダ|障害|障)\s*(\d{3,4})", rest)
    if m:
        surface = {"芝": "芝", "ダート": "ダート", "ダ": "ダート",
                   "障害": "障害", "障": "障害"}[m.group(1)]
        distance = int(m.group(2))
    value = _speed_run_value(text)
    if value is None:
        return None
    return {"track": track, "surface": surface,
            "distance": distance, "value": value}


def _past_table_rows(html: str):
    """Past 表（2段見出し）を探し (データ行リスト, 1段目見出しの
    論理列マップ) を返す。見つからなければ (None, None)。

    論理列マップは {見出しラベル: 論理列位置} で、1段目の
    colspan を展開して数える（データ行は colspan を持たず
    物理セル位置＝論理位置になる）。
    """
    soup = BeautifulSoup(html, "html.parser")
    for table in soup.find_all("table"):
        rows = table_rows(table)
        if len(rows) < 4:
            continue
        header_at = None
        for i in range(min(3, len(rows) - 1)):
            texts1 = [clean_text(c.get_text(" ", strip=True))
                      for c in rows[i]]
            texts2 = [clean_text(c.get_text(" ", strip=True))
                      for c in rows[i + 1]]
            if any("馬名" in t for t in texts1) \
                    and any("5走前" in t for t in texts2) \
                    and any("4走前" in t for t in texts2):
                header_at = i
                break
        if header_at is None:
            continue
        columns: dict[str, int] = {}
        logical = 0
        for cell in rows[header_at]:
            label = clean_text(cell.get_text(" ", strip=True))
            if label and label not in columns:
                columns[label] = logical
            try:
                logical += int(cell.get("colspan") or 1)
            except (TypeError, ValueError):
                logical += 1
        return rows[header_at + 2:], columns
    return None, None


def _past_column(columns: dict, *keywords: str):
    """論理列マップから、キーワードを含む見出しの列位置。"""
    for label, idx in (columns or {}).items():
        flat = label.replace(" ", "").replace("　", "")
        if any(k in flat for k in keywords):
            return idx
    return None


def parse_speed_past_summary(html: str):
    """Past 表の要約列 → {馬番: {"nk_best": int|None,
    "nk_avg5": int|None, "nk_best_src": {...}|None}}。

    過去1年最高のセルは「東京芝1400 S 86 (-20)」の文章形式
    （_speed_run_value で指数だけ抜く）、5走平均は素の整数。
    本番ブラウザ収集の nk_best / nk_avg5 はこの2列が正
    （2026-11-30 東京12R で実値照合済み）。標準ビューの主表が
    読めない経路（SP等）でも要約を落とさないための受け皿。
    """
    rows, columns = _past_table_rows(html)
    if rows is None:
        return None
    no_idx = _past_column(columns, "馬番")
    best_idx = _past_column(columns, "過去1年最高", "最高")
    avg_idx = _past_column(columns, "5走平均", "平均")
    if best_idx is None and avg_idx is None:
        return None
    out: dict = {}
    for cells in rows:
        texts = [_visible_cell_text(c) for c in cells]
        number = _row_number(texts, no_idx)
        if number is None:
            continue
        entry = {"nk_best": None, "nk_avg5": None,
                 "nk_best_src": None}
        if best_idx is not None and len(texts) > best_idx:
            entry["nk_best"] = _speed_run_value(texts[best_idx])
            entry["nk_best_src"] = _speed_run_source(
                texts[best_idx])
        if avg_idx is not None and len(texts) > avg_idx:
            entry["nk_avg5"] = to_int(texts[avg_idx])
        out[str(number)] = entry
    return out or None


def parse_speed_recent5(html: str):
    """タイム指数ページ「近5走」ビュー（mode=past）の表
    → {馬番: [5走前, 4走前, 3走前, 2走前, 前走]}。

    実ページ（2026-11-30 公開HTMLで確認）の構造：
      * 表は class に Past を含む（SpeedIndex_Table Past）。
      * 見出しは2段：1段目に 馬番/チェック/馬名/過去1年最高/
        近走成績(colspan=5)/5走平均/…、2段目に
        5走前/4走前/3走前/2走前/前走。
      * データ行の近走セルは文章形式（_speed_run_value で抜く）。
    旧パーサは「馬名と5走前が同じ見出し行にある」前提で、
    この2段見出しでは永遠に一致せず実走#1・#2とも失敗した。
    列位置は1段目の colspan を展開して決める（データ行は
    colspan を持たず、論理列＝物理セル位置になる）。
    """
    soup = BeautifulSoup(html, "html.parser")
    for table in soup.find_all("table"):
        rows = table_rows(table)
        if len(rows) < 4:
            continue
        header1 = header2 = None
        header_at = None
        for i in range(min(3, len(rows) - 1)):
            texts1 = [clean_text(c.get_text(" ", strip=True))
                      for c in rows[i]]
            texts2 = [clean_text(c.get_text(" ", strip=True))
                      for c in rows[i + 1]]
            if any("馬名" in t for t in texts1) \
                    and any("5走前" in t for t in texts2) \
                    and any("4走前" in t for t in texts2):
                header_at, header1, header2 = i, rows[i], rows[i + 1]
                break
        if header1 is None:
            continue
        texts1 = [clean_text(c.get_text(" ", strip=True))
                  for c in header1]
        no_idx = header_index(texts1, "馬番")
        # 近走成績グループの開始列（colspan 展開後の論理位置）
        run_start = None
        logical = 0
        for cell in header1:
            label = clean_text(cell.get_text(" ", strip=True))
            if "近走成績" in label:
                run_start = logical
                break
            try:
                logical += int(cell.get("colspan") or 1)
            except (TypeError, ValueError):
                logical += 1
        if run_start is None:
            continue
        out: dict = {}
        for cells in rows[header_at + 2:]:
            texts = [clean_text(c.get_text(" ", strip=True))
                     for c in cells]
            number = _row_number(texts, no_idx)
            if number is None:
                continue
            values = [None] * 5
            for k in range(5):
                idx = run_start + k
                if len(texts) > idx:
                    values[k] = _speed_run_value(texts[idx])
            out[str(number)] = values
        if out:
            return out
    # フォールバック：1段見出しの平坦な表（馬名・5走前・
    # 4走前が同じ見出し行にある形）。標準ビュー（3走前〜
    # 前走のみ）を取り違えないよう、5走前と4走前の両方を
    # 必須にする。
    for table in soup.find_all("table"):
        rows = table_rows(table)
        if len(rows) < 3:
            continue
        for i, cells in enumerate(rows[:3]):
            texts = [clean_text(c.get_text(" ", strip=True))
                     for c in cells]
            if not any("馬名" in t for t in texts) \
                    or header_index(texts, "5走前") is None \
                    or header_index(texts, "4走前") is None:
                continue
            no_idx = header_index(texts, "馬番")
            col_at = {}
            for label, pos in _SPEED_RECENT5:
                idx = header_index(texts, label)
                if idx is not None:
                    col_at[pos] = idx
            if len(col_at) < 3:
                continue
            out = {}
            for row in rows[i + 1:]:
                row_texts = [clean_text(c.get_text(" ", strip=True))
                             for c in row]
                number = _row_number(row_texts, no_idx)
                if number is None:
                    continue
                values = [None] * 5
                for pos, idx in col_at.items():
                    if len(row_texts) > idx:
                        values[pos] = _speed_run_value(
                            row_texts[idx])
                out[str(number)] = values
            if out:
                return out
    return None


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


def discover_view_url(html: str, *keywords: str):
    """ビュー切替の URL を広く探す：a[href] のテキスト一致に
    加え、data-href / data-url 属性と onclick 内の URL も見る
    （SP ページは切替が JS 駆動で href が void のことがある）。
    見つからなければ None。"""
    soup = BeautifulSoup(html, "html.parser")
    for el in soup.find_all(True):
        text = clean_text(el.get_text(" ", strip=True)) \
            if el.name in ("a", "button", "li", "span") else ""
        if not text or not any(k in text for k in keywords):
            continue
        for attr in ("href", "data-href", "data-url"):
            value = el.get(attr)
            if value and "javascript:" not in value \
                    and value != "#":
                return value
        onclick = el.get("onclick") or ""
        m = re.search(r"(https?://[^\s'\"]+|/[^\s'\"]+\.html[^\s'\"]*)",
                      onclick)
        if m:
            return m.group(1)
        a = el.find("a", href=True)
        if a is not None and "javascript:" not in a["href"]:
            return a["href"]
    return None


# ------------------------------------------------------------------
# 新聞（newspaper：予想家の印・調教短評・レーティング）
# ------------------------------------------------------------------

_NEWSPAPER_FIXED_COLUMNS = (
    "馬番", "馬名", "枠", "性齢", "斤量", "騎手", "調教師", "厩舎",
    "人気", "オッズ", "馬体重",
    # 2026-12-12: 特別戦の新聞表は追い切りの欄を同じ表に持つ。これらを
    # 予想家の列と誤って印を数えていた（「日付: ○」など）。
    "コース", "乗り役", "位置", "日付", "脚色", "評価", "馬場",
)


#: 調教評価のセル：短評（かな・漢字）＋評価A〜E（例「伸び上々B」）
_CHOKYO_RE = re.compile(r"^[^\sA-Za-z0-9]{1,10}\s?[A-E]$")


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
        # 2026-12-12: 同じ見出し（例「本紙」が2列）を1人として扱い、
        # 2人分の印が1列に重なって ◎ が2頭に付いていた。2列目以降は
        # 番号を付けて別の予想家として残す。
        name = h
        k = 2
        while name in tipster_cols.values():
            name = f"{h}{k}"
            k += 1
        tipster_cols[i] = name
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
                    continue
                # 印が画像で出る形（alt / title に印字形を持つ）
                cell = cells[idx]
                for el in cell.find_all(True):
                    label = (el.get("alt") or el.get("title")
                             or "")
                    m = re.search(r"[◎○▲△☆×]", label)
                    if m:
                        marks[tipster] = m.group(0)
                        break
        entry = {"name": name, "marks": marks, "chokyo": None,
                 "rating": None}
        if chokyo_idx is not None and len(texts) > chokyo_idx:
            entry["chokyo"] = texts[chokyo_idx] or None
        # 2026-12-12: 新馬・特別戦の表は見出しと本文の列がずれ（結合
        # セル）、調教の位置に馬名が入っていた（中央の約3割の馬：
        # 毎週5・6Rと9〜11Rで調教評価が全滅）。評価の形（短評＋A〜E）
        # でなければ、行の中から評価の形のセルを探す。
        if not _CHOKYO_RE.match(entry["chokyo"] or ""):
            found = next((t for i, t in enumerate(texts)
                          if i != name_idx and _CHOKYO_RE.match(t)),
                         None)
            entry["chokyo"] = found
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
# 新聞（API 経路）：PC 新聞ビューの印表は Riot.js が描画し、
# 素の HTML には印が一切含まれない（実走#2：148KB・表7つ・
# 印字形0）。実データはページの JS が呼ぶ2つの JSONP API：
#   * api_get_pro_yoso_list_v2 … 予想家一覧＋各予想家の印
#     （中央: {pc}/api/…、地方: {pc}/yoso/… と置き場が違う。
#     どちらも公開ページの JS バンドルで実測して確定）
#   * api_get_yoso_data … 本紙の印（yoso_shirushi、馬番つき）
#     と本紙コメント。解釈の照合にも使う。
# どちらの API も、クエリに input=UTF-8&output=jsonp を
# 付けたときだけ JSONP で返る（新聞ページの JS バンドル
# newspaper.min.js の実呼び出しがこの形）。付けないと
# PHP の var_export ダンプが返り、実走#3 ではログインの
# 有無と無関係に全レース「empty payload」になった。
# 印コードは 1=◎ 2=○ 3=▲ 4=△ 5=☆（ページ JS の
# Icon_Honmei/Taikou/Kurosan/Osae/Hoshi 対応で確定）。
# それ以外は無印として扱う（作らない）。
# ------------------------------------------------------------------

MARK_CODE_GLYPHS = {"1": "◎", "2": "○", "3": "▲", "4": "△",
                    "5": "☆"}
_NEWSPAPER_GOODS = ("no1_free", "no1_premium")


def parse_jsonp(text: str):
    """JSONP（cb({...})）または素の JSON → dict。
    status が OK でなければ None。

    注意：新聞 API は input=UTF-8&output=jsonp を付けないと
    JSONP ではなく PHP の var_export ダンプ
    （array ( 'status' => 'OK', ...）を返す。その形式は
    ここでは読めない（呼び出し側がパラメータを付ける）。"""
    if not text:
        return None
    body = text.strip()
    m = re.match(r"^[A-Za-z_$][\w$]*\((.*)\)\s*;?$", body, re.S)
    if m:
        body = m.group(1)
    elif body.startswith("(") and body.endswith(")"):
        # callback 名なしの JSONP（({...}) 形）
        body = body[1:-1]
    try:
        payload = json.loads(body)
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("status") not in (None, "OK"):
        return None
    return payload


def _mark_code_glyph(code):
    if code is None:
        return None
    return MARK_CODE_GLYPHS.get(str(code).strip())


def _normalize_mark_map(mark) -> dict:
    """予想家1人分の mark を {キー(int): 印コード(str)} に
    正規化する。実データの形は dict / list / JSON文字列 /
    数字だけの文字列のいずれかがあり得るため全部受ける。"""
    if mark is None:
        return {}
    if isinstance(mark, str):
        body = mark.strip()
        if not body:
            return {}
        try:
            parsed = json.loads(body)
        except (ValueError, TypeError):
            parsed = None
        if isinstance(parsed, (dict, list)):
            return _normalize_mark_map(parsed)
        if re.fullmatch(r"[0-9]+", body):
            return {i: ch for i, ch in enumerate(body)}
        return {}
    if isinstance(mark, list):
        return {i: v for i, v in enumerate(mark)
                if v not in (None, "")}
    if isinstance(mark, dict):
        out: dict = {}
        for key, value in mark.items():
            try:
                idx = int(str(key).strip())
            except (TypeError, ValueError):
                continue
            if value not in (None, ""):
                out[idx] = value
        return out
    return {}


def _interpret_mark_map(norm: dict, roster: dict) -> dict:
    """正規化した mark を {馬番: 印} に解釈する。

    キーの意味は (a) 馬番そのもの、(b) 馬番順の0始まり位置、
    (c) 馬番順の1始まり位置 の3通りがあり得る。キーが馬番と
    して全て名簿に収まる場合は (a) を優先し、それ以外は
    位置解釈で、キー範囲が収まる方を採る。どれにも収まら
    なければ空（推測で埋めない）。
    """
    if not norm:
        return {}
    numbers = sorted(int(n) for n in roster)
    if all(k in numbers for k in norm):
        return {str(k): _mark_code_glyph(v)
                for k, v in norm.items()
                if _mark_code_glyph(v)}
    for base in (0, 1):
        if all(base <= k < base + len(numbers) for k in norm):
            out: dict = {}
            for k, v in norm.items():
                glyph = _mark_code_glyph(v)
                if glyph:
                    out[str(numbers[k - base])] = glyph
            return out
    return {}


def parse_pro_yoso_list(payload, roster: dict):
    """プロ予想一覧 API → (予想家名の並び, {予想家: {馬番: 印}})。

    対象は goods_kbn が no1_free / no1_premium の新聞予想家
    （umai_sell は有料予想の別枠で、新聞の列ではない）。
    名前は yosoka_name の <br> を除いたもの（保存形式の
    列名：本紙・CP予想 などと一致する）。
    """
    data = (payload or {}).get("data") or {}
    items = data.get("ary_item") or []
    columns: list[str] = []
    marks: dict[str, dict] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("goods_kbn") not in _NEWSPAPER_GOODS:
            continue
        name = re.sub(r"<br\s*/?>", "",
                      str(item.get("yosoka_name") or ""))
        name = clean_text(name)
        if not name:
            continue
        per = _interpret_mark_map(
            _normalize_mark_map(item.get("mark")), roster)
        if name not in columns:
            columns.append(name)
        if per:
            marks.setdefault(name, {}).update(per)
    return columns, marks


def parse_yoso_data(payload):
    """本紙 API → {馬番: 印}（yoso_shirushi、馬番明示）。

    解釈の照合用であり、単独でも本紙の印として使える。
    """
    data = (payload or {}).get("data") or {}
    raw = data.get("yoso_shirushi")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else []
        except ValueError:
            raw = []
    out: dict = {}
    for entry in raw or []:
        if not isinstance(entry, dict):
            continue
        number = entry.get("Umaban")
        glyph = _mark_code_glyph(entry.get("MarkID"))
        if number is None or not glyph:
            continue
        out[str(number)] = glyph
    return out


def choose_newspaper_marks(pro_columns, pro_marks, honshi_api):
    """pro 一覧の解釈を本紙 API と照合し、最終的な
    (列の並び, {予想家: {馬番: 印}}) を決める。

    本紙については馬番明示の API が正なので、pro 一覧側の
    本紙に API の印を馬ごとに上書き・補完する（API が
    部分的な場合に pro 一覧側の印を消さないため、全置換は
    しない）。pro 一覧に本紙が無い場合は API の本紙を補う。
    """
    columns = list(pro_columns)
    marks = {name: dict(per) for name, per in pro_marks.items()}
    if honshi_api:
        if "本紙" in marks:
            marks["本紙"].update(honshi_api)
        else:
            marks["本紙"] = dict(honshi_api)
            if "本紙" not in columns:
                columns.insert(0, "本紙")
    return columns, marks



def _oikiri_rows(html: str) -> dict:
    """newspaper.html の追い切り表 -> {馬番(str): {"header", "rows"}}.

    行は表示どおりの文字列のまま（日付・コース・馬場・乗り役・
    ラップ・位置・脚色・短評・評価）。解釈は材料側で行う。
    """
    try:
        from bs4 import BeautifulSoup
        import arvexq_research_training as rt
        soup = BeautifulSoup(html, "html.parser")
        out = {}
        for header, horses in rt._oikiri_tables(soup):
            for number, rows in horses:
                out.setdefault(str(number), {"header": header, "rows": rows})
        return out
    except Exception:  # noqa: BLE001 - 検証用の付帯情報
        return {}

def parse_oikiri(html: str) -> dict:
    """新聞ページ内の調教表（OikiriTable）→ {馬番: 短評+評価}。

    実ページ（2026-11-30 公開HTMLで確認）：データ行は
    12セルで、[10] が短評（class Training_Critic、例：
    好調子）、[11] が評価（class Rank_*、例：B）。保存形式の
    chokyo は「動き平凡D」のように短評＋評価を連結した形。
    1頭に複数行ある場合は先頭行（最新）を採る。
    """
    soup = BeautifulSoup(html, "html.parser")
    out: dict = {}
    for table in soup.find_all("table"):
        classes = table.get("class") or []
        rows = table_rows(table)
        if "OikiriTable" not in classes:
            head_text = ""
            if rows:
                head_text = " ".join(
                    clean_text(c.get_text(" ", strip=True))
                    for c in rows[0])
            if "調教タイム" not in head_text:
                continue
        for cells in rows[1:]:
            texts = [clean_text(c.get_text(" ", strip=True))
                     for c in cells]
            number = None
            for c in cells:
                if "Umaban" in (c.get("class") or []):
                    number = horse_number_cell(
                        clean_text(c.get_text(" ", strip=True)))
                    break
            if number is None and len(texts) > 1:
                number = horse_number_cell(texts[1])
            if number is None or str(number) in out:
                continue
            critic = None
            grade = None
            for c in cells:
                cls = c.get("class") or []
                text = clean_text(c.get_text(" ", strip=True))
                if "Training_Critic" in cls:
                    critic = text or None
                if any(x.startswith("Rank_") for x in cls) \
                        and re.fullmatch(r"[A-E]", text):
                    grade = text
            if critic is None and len(texts) >= 2:
                critic = texts[-2] or None
            if grade is None and texts \
                    and re.fullmatch(r"[A-E]", texts[-1]):
                grade = texts[-1]
            if critic:
                out[str(number)] = critic + (grade or "")
    return out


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
    """ペース予測の区分 → "H" / "M" / "S"（読めなければ None）。

    実ページ（新聞ビュー内の展開予想）の正は
    <dl class="RacePace"><dt>ペース</dt><dd class="Pace_M">M</dd>
    の dd（class の Pace_[HMS] が最も確実）。次に本文の
    「ペース, S」「ペース：M」表記、最後に日本語の区分語。
    """
    soup = BeautifulSoup(html, "html.parser")
    dd = soup.select_one("dl.RacePace dd")
    if dd is not None:
        for cls in dd.get("class") or []:
            m = re.fullmatch(r"Pace_([HMS])", cls)
            if m:
                return m.group(1)
        letter = clean_text(dd.get_text(" ", strip=True))
        if letter in ("H", "M", "S"):
            return letter
    text = clean_text(soup.get_text(" ", strip=True))
    m = re.search(r"ペース\s*(?:予測|予想)?\s*[,、：:]?\s*([HMS])\b",
                  text)
    if m:
        return m.group(1)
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


_GROUP_LABELS = ("先頭", "先団", "中団", "後方")
_PHASE_ORDER = ("start", "c3", "c4")


def _chip_number(text: str, roster: dict):
    """位置取り図のチップ文字列 → 馬番。

    チップは「馬番だけ」または「馬番+短縮馬名」（例：4ラヴノ）
    の形。数字だけのセルはそのまま、名前つきは名簿の馬名と
    前方一致で照合できた場合だけ採用する（推測で拾わない）。
    """
    text = clean_text(text)
    n = horse_number_cell(text)
    if n is not None:
        return n
    m = re.fullmatch(r"(\d{1,2})\s*(.+)", text)
    if not m:
        return None
    number = int(m.group(1))
    entry = roster.get(str(number))
    if not entry:
        return None
    name = (entry.get("name") or "")
    chip_name = m.group(2).strip()
    if name and (name.startswith(chip_name)
                 or chip_name.startswith(name)):
        return number
    return None


def _deploy_groups_from_dl(dl_list, roster: dict) -> list[list[int]]:
    """<dl><dt>先頭/先団/中団/後方</dt><dd><ul><li>チップ… の
    並び → グループ（前→後ろの順）のリスト。"""
    groups: list[list[int]] = []
    for dl in dl_list:
        dt = dl.find("dt")
        if dt is None:
            continue
        label = clean_text(dt.get_text(" ", strip=True))
        if label not in _GROUP_LABELS:
            continue
        chips: list[int] = []
        dd = dl.find("dd")
        if dd is not None:
            for li in dd.find_all("li"):
                n = _chip_number(li.get_text(" ", strip=True),
                                  roster)
                if n is not None and n not in chips:
                    chips.append(n)
            if not chips:
                # li でなく dd 直下にチップが並ぶ形
                for el in dd.find_all(True):
                    if len(el.find_all(True)) == 0:
                        n = _chip_number(
                            el.get_text(" ", strip=True), roster)
                        if n is not None and n not in chips:
                            chips.append(n)
        groups.append(chips)
    return groups


def _deploy_sequences(soup, roster: dict) -> dict:
    """展開予想の位置取り図（実構造）→ {start/c3/c4: グループ}。

    正の構造（新聞ビュー内の section.Sec_Deploy_Race）：
    .DeployRace_SlideBoxItem が文書順に スタート後 / 3コーナー /
    4コーナー で、各アイテム内に 先頭・先団・中団・後方 の
    dl グループがある。スライド構造が無い場合は、文書中の
    グループ見出し（先頭〜後方）の繰り返しを時点の区切りとして
    同じ形に組み立てる。
    """
    items = soup.select(".DeployRace_SlideBoxItem")
    sequences: dict[str, list] = {}
    if items:
        for phase, item in zip(_PHASE_ORDER, items):
            groups = _deploy_groups_from_dl(
                item.find_all("dl"), roster)
            groups = [g for g in groups if g]
            if groups:
                sequences[phase] = groups
        if sequences:
            return sequences
    # フォールバック：dt 見出しの繰り返しから組み立てる
    blocks: list[tuple[str, list[int]]] = []
    for dl in soup.find_all("dl"):
        dt = dl.find("dt")
        if dt is None:
            continue
        label = clean_text(dt.get_text(" ", strip=True))
        if label not in _GROUP_LABELS:
            continue
        groups = _deploy_groups_from_dl([dl], roster)
        blocks.append((label, groups[0] if groups else []))
    phases: list[list[list[int]]] = []
    current: list[list[int]] = []
    for label, chips in blocks:
        if label == "先頭" and current:
            phases.append(current)
            current = []
        current.append(chips)
    if current:
        phases.append(current)
    for phase, groups in zip(_PHASE_ORDER, phases):
        groups = [g for g in groups if g]
        if groups:
            sequences[phase] = groups
    return sequences


_DEVELOP_PHASES = (("DevelopImg01", "start"),
                   ("DevelopImg02", "c3"),
                   ("DevelopImg03", "c4"))


def _develop_img_sequences(soup, roster: dict) -> dict:
    """AI展開予測（AiTenkai）の位置取り図 → {phase: グループ}。

    地方の新聞ビューには Sec_Deploy_Race が無く、代わりに
    AiTenkai の DevelopImg01/02/03 が HorseIcon の絶対配置で
    位置取りを示す（タブ Corner01=スタート後 / Corner02=
    3コーナー / Corner03=4コーナー に対応）。アイコンの
    文書順が前→後ろの並び（実ページで確認：金沢1R の
    DevelopImg01 の並び [10,4,6,8,9,3,2,7,1,5] が実際の
    位置取り順）。グループ分けのラベルは無いため1グループ
    にまとめる（ビルダーはグループを順序どおり平坦化する
    ので順序の意味は保たれる）。素の HTML に載るのは
    DevelopImg01 だけのことがある（02/03 は JS 切替側で、
    実走#2/#3 の地方分も start 分しか取れていない）。
    ある分だけ返す。
    """
    sequences: dict[str, list] = {}
    roster_numbers = set(roster.keys())
    for cls, phase in _DEVELOP_PHASES:
        block = soup.select_one(f".{cls}")
        if block is None:
            continue
        chips: list[int] = []
        for icon in block.select(".HorseIcon"):
            number = None
            waku = icon.select_one(".Waku")
            if waku is not None:
                number = horse_number_cell(
                    waku.get_text(" ", strip=True))
            if number is None:
                m = re.fullmatch(r"Horse(\d{1,2})",
                                 icon.get("id") or "")
                if m:
                    number = int(m.group(1))
            if number is not None \
                    and str(number) in roster_numbers \
                    and number not in chips:
                chips.append(number)
        if chips:
            sequences[phase] = [chips]
    return sequences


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


_AI_CASE_RE = re.compile(r"case\s+'([^']+)'\s*:")
_AI_POS_RE = re.compile(
    r"\$\(\s*[\"']#Horse(\d+)[\"']\s*\)\.css\(\{\s*[\"']top[\"']"
    r"\s*:\s*[\"'](-?[\d.]+)%[\"']\s*,\s*[\"']left[\"']\s*:\s*"
    r"[\"'](-?[\d.]+)%[\"']")


def _group_ai_points(points: list, *, reverse: bool):
    """AI展開予測の (馬番, top, left) 群 → 位置グループ。

    top（縦位置）が近い馬を同じグループとし、グループ内は
    left（横位置）の順に並べる。並び方向は本番ブラウザ収集
    との実値照合で確定：中央は left 降順、地方は left 昇順
    （2026-11-30 東京12R・大井12R で照合）。グループの区切り
    は top の差 0.6 ポイント以内を同一とみなす。
    """
    ordered = sorted(points, key=lambda p: p[1])
    groups: list[list[tuple]] = []
    for point in ordered:
        if groups and abs(point[1] - groups[-1][0][1]) <= 0.6:
            groups[-1].append(point)
        else:
            groups.append([point])
    return [[p[0] for p in sorted(g, key=lambda p: p[2],
                                  reverse=reverse)]
            for g in groups]


def _ai_script_positions(html: str, roster_numbers: set,
                         circuit: str | None):
    """新聞ページ内スクリプトの updateHorsePosition が持つ
    局面別位置データ → {"start":…, "c3":…, "c4":…}。

    スクリプトは同じ局面ラベル（Corner01/02/03）を
    チェック有無の組合せごとに繰り返すが、最初に出てくる
    3局面（チェックなし＝標準表示）が本番ブラウザ収集の
    位置取りと一致する（2026-11-30 実ページで照合）。
    馬の集合が出走表と一致しない場合は採用しない（地方の
    PC新聞ページには頭数の合わないダミーのスクリプトが
    埋め込まれている実例があるため）。
    """
    # スクリプトが JS 文字列として埋め込まれているページでは
    # 引用符が \' の形でエスケープされているため、先に
    # エスケープを解いてから読む。
    text = html.replace("\\'", "'").replace('\\"', '"')
    blocks: list[tuple[str, str]] = []
    matches = list(_AI_CASE_RE.finditer(text))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) \
            else len(text)
        blocks.append((m.group(1), text[m.start():end]))
    first: dict[str, str] = {}
    for label, segment in blocks:
        if label not in first:
            first[label] = segment
    phases = {}
    for label, phase in (("Corner01", "start"),
                         ("Corner02", "c3"),
                         ("Corner03", "c4")):
        segment = first.get(label)
        if segment is None:
            continue
        points = [(int(n), float(t), float(l))
                  for n, t, l in _AI_POS_RE.findall(segment)]
        if not points:
            continue
        if roster_numbers and {str(p[0]) for p in points} \
                != roster_numbers:
            # その局面の図だけが出走表と合わない（ダミー
            # スクリプト等）。局面ごとに弾き、合っている
            # 局面は残す（2026-12-21: 従来は1局面の不一致で
            # 全局面を捨てていた）。
            continue
        phases[phase] = _group_ai_points(
            points, reverse=(circuit != "nar"))
    return phases or None


def _ai_static_positions(soup, roster_numbers: set,
                         circuit: str | None):
    """AI展開予測の静的図（AiTenkaiArea01 の最初の
    DevelopImg01 = スタート後）→ {"start": …}。

    アイコンの style（top/left %）がスクリプトの
    Corner01 と同じ座標を持つ（実ページで照合済み）。
    スクリプトが使えない場合の受け皿。
    """
    area = soup.find(class_="AiTenkaiArea01")
    if area is None:
        return None
    figure = area.find(class_="DevelopImg01")
    if figure is None:
        return None
    points = []
    for icon in figure.find_all(class_="HorseIcon"):
        m = re.fullmatch(r"Horse(\d+)", icon.get("id") or "")
        style = icon.get("style") or ""
        top = re.search(r"top:\s*(-?[\d.]+)%", style)
        left = re.search(r"left:\s*(-?[\d.]+)%", style)
        if m and top and left:
            points.append((int(m.group(1)), float(top.group(1)),
                           float(left.group(1))))
    if not points:
        return None
    if roster_numbers and {str(p[0]) for p in points} \
            != roster_numbers:
        return None
    return {"start": _group_ai_points(
        points, reverse=(circuit != "nar"))}


def _ai_pace_label(soup):
    """AI展開予測のペース区分（AiTenkai 内の
    .Data.Pace_[HMS].NoCheckData の文字）→ "H"/"M"/"S"。

    本番ブラウザ収集の pace_ai はこちらが正（旧・展開予想の
    dl.RacePace とは別物で、値が食い違うレースがある）。
    """
    for el in soup.find_all(True):
        classes = el.get("class") or []
        if "NoCheckData" not in classes:
            continue
        for cls in classes:
            m = re.fullmatch(r"Pace_([HMS])", cls)
            if m:
                return m.group(1)
    return None


def _kyaku_styles(soup) -> dict:
    """脚質表（table.Kyaku_Type）→ {馬番: 脚質}。

    行見出しが脚質ラベル（逃げ/先行/差し/追込）で、各行に
    Kyaku_Type_box（馬番＋短縮馬名）が並ぶ構造。地方の
    新聞ビューでサーバー描画されており、本番ブラウザ収集の
    style_class と完全一致する（2026-11-30 大井12R で照合）。
    中央の新聞ページにはこの表が無い（その場合は空）。
    """
    out: dict = {}
    table = soup.find("table", class_="Kyaku_Type")
    if table is None:
        return out
    for row in table.find_all("tr"):
        th = row.find("th")
        if th is None:
            continue
        label = next((s for s in STYLE_LABELS
                      if s in clean_text(
                          th.get_text(" ", strip=True))), None)
        if label is None:
            continue
        for box in row.find_all(class_="Kyaku_Type_box"):
            # 馬番の置き場は PC/SP で違う（PC: Kyaku_Type_Num、
            # SP: Waku_Umaban の span）。どちらも無ければ
            # ボックス先頭の数字を読む。
            num_el = box.find(class_="Kyaku_Type_Num") \
                or box.find(class_="Waku_Umaban")
            number = None
            if num_el is not None:
                number = horse_number_cell(clean_text(
                    num_el.get_text(" ", strip=True)))
            if number is None:
                m = re.match(r"\s*(\d{1,2})\b", clean_text(
                    box.get_text(" ", strip=True)))
                if m:
                    number = int(m.group(1))
            if number is not None:
                out[str(number)] = label
    return out


def parse_pace(html: str, roster: dict,
               circuit: str | None = None) -> dict | None:
    soup = BeautifulSoup(html, "html.parser")
    roster_numbers = set(roster.keys())
    # 本命は AI展開予測（新聞ビュー内）：本番ブラウザ収集の
    # positions / pace_ai はこの図が正（旧・展開予想の
    # Sec_Deploy_Race とは別予想で、並びもペースも食い違う）。
    deploy = _ai_script_positions(html, roster_numbers, circuit)
    if not deploy:
        deploy = _ai_static_positions(soup, roster_numbers,
                                      circuit)
    if not deploy or len(deploy) < 3:
        # 局面単位の穴埋め（2026-12-21）。従来は最初に取れた
        # 図で打ち切っていたため、静的図（スタート後だけ）が
        # 取れたページでは同じページの DevelopImg02/03
        # （3・4コーナー）を読まず、コーナー位置がほぼ全滅
        # していた（当日48レース中47レースが start のみ）。
        # 既存の優先順のまま、欠けた局面だけを後続の読み手
        # から補う。チップ列の発見的手法は従来どおり最後の
        # 受け皿のまま（タブのラベルで誤読して start を c4 に
        # 入れた実走#2/#3 の退行を戻さない）。
        for extra in (_deploy_sequences(soup, roster),
                      _develop_img_sequences(soup, roster)):
            if not extra:
                continue
            merged = dict(deploy or {})
            for phase, groups in extra.items():
                merged.setdefault(phase, groups)
            deploy = merged
            if len(deploy) >= 3:
                break
    if not deploy:
        sequences = _phase_chip_sequences(soup, roster_numbers)
        deploy = {phase: [seq] for phase, seq in sequences.items()}
    # 脚質分類：まず脚質表（Kyaku_Type）、無ければ脚質の
    # 見出しを持つ表から馬ごとに拾う
    style: dict = _kyaku_styles(soup)
    if not style:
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
    if not deploy and not style:
        return None
    groups = deploy
    extra = {}
    for number, entry in roster.items():
        extra[number] = {
            "name": (entry or {}).get("name"),
            "stretch": None,
            "style_class": style.get(number),
        }
    pace_ai = _ai_pace_label(soup) or parse_pace_label(html)
    return {"pace_ai": pace_ai,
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


# The course-analysis tab URLs, as the page itself links them
# (checked 2026-12-10 on nar.netkeiba.com): 枠順 / 脚質 / 騎手 / 調教師
# are mode=courseanalysis&cid=0..3 and 種牡馬 is mode=coursedata&cid=1.
# Used when the page's own links cannot be read.
_COURSE_TAB_QUERY = {
    "有利な枠順": "mode=courseanalysis&cid=0",
    "有利な脚質": "mode=courseanalysis&cid=1",
    "得意な騎手": "mode=courseanalysis&cid=2",
    "得意な調教師": "mode=courseanalysis&cid=3",
    "得意な種牡馬": "mode=coursedata&cid=1",
}


def discover_course_tabs(html: str, race_id: str | None = None) -> dict:
    """コース分析ページのタブリンクから {セクション名: URL} を
    発見する（cid の番号順を仮定しない）。

    2026-12-10: only a real tab link counts — a data_list.html link
    for this race with mode=courseanalysis / coursedata and a cid.
    The page also carries other links whose text says 騎手 / 枠 /
    種牡馬 (the 出走馬 section, premium sign-up links that carry the
    course-analysis URL as their return address); taking the first
    of those made every tab but 調教師 fetch the wrong page, so the
    jockey table was collected for 1 race in 4 days.  A section whose
    tab link is not found falls back to the known URL."""
    soup = BeautifulSoup(html, "html.parser")
    found: dict = {}
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "data_list.html" not in href or "cid=" not in href:
            continue
        if "mode=courseanalysis" not in href \
                and "mode=coursedata" not in href:
            continue
        if race_id and f"race_id={race_id}" not in href:
            continue
        if "regist" in href or "login" in href:
            continue
        text = clean_text(a.get_text(" ", strip=True))
        for section, keys in _COURSE_SECTIONS:
            if section in found:
                continue
            if any(k in text for k in keys):
                found[section] = href.split("#", 1)[0]
                break
    if race_id:
        for section, query in _COURSE_TAB_QUERY.items():
            found.setdefault(
                section, f"data_list.html?race_id={race_id}&{query}")
    return found


def parse_aggregation_period(html: str):
    soup = BeautifulSoup(html, "html.parser")
    text = clean_text(soup.get_text(" ", strip=True))
    m = re.search(r"過去\s*\d+\s*年間", text)
    return m.group(0).replace(" ", "") if m else None


def parse_course_descriptor(html: str, track: str):
    """コース分析ページ自身の表記から完全なコース表記
    （例：東京芝1400m）を抜く。

    ページの title / meta description に
    「東京芝1400mの有利な枠順 データ分析…」の形で入っている。
    本番ブラウザ収集の「コース」値はこの形で、ビルダー側は
    この表記でコース照合するため、会場名だけだと外れる。
    """
    if not track:
        return None
    soup = BeautifulSoup(html, "html.parser")
    texts: list[str] = []
    if soup.title is not None:
        texts.append(soup.title.get_text(" ", strip=True))
    for meta in soup.find_all("meta"):
        if (meta.get("name") or "") in ("description",
                                        "og:description") \
                or (meta.get("property") or "") == "og:description":
            texts.append(meta.get("content") or "")
    pattern = re.compile(
        re.escape(track) + r"(?:芝|ダート|障害)\d{3,4}m")
    for text in texts:
        m = pattern.search(clean_text(text))
        if m:
            return m.group(0)
    m = pattern.search(clean_text(soup.get_text(" ", strip=True)))
    return m.group(0) if m else None


# ------------------------------------------------------------------
# 調子偏差値（nk-judgements）/ 厩舎コメント（stable-comments）
# 既存の公開ページ収集スクリプト（arvexq_nk_page_collect.py）の
# パーサと同一ロジック。違いは取得にサインイン済みセッションを
# 使うこと（コメントの全頭分がセッション表示で返るため）。
# ------------------------------------------------------------------

_DEVIATION_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)")


def parse_barometer(html: str) -> dict | None:
    soup = BeautifulSoup(html, "html.parser")
    best: dict = {}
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
        # 2026-12-12: 最初に見つかった表ではなく、一番多く読めた表を
        # 使う（12/5〜12/12 の中央は全レースで1〜3番の3頭しか値が
        # 無かった）。
        if len(out) > len(best):
            best = out
    return best or None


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

def _odds_cell_value(cell_text: str):
    win = to_float(cell_text)
    if win is None:
        m = re.search(r"(\d+(?:\.\d+)?)", cell_text)
        win = to_float(m.group(1)) if m else None
    if win is None or win <= 0:
        return None
    return win


def parse_shutuba_odds(html: str) -> dict | None:
    """出馬表のオッズ列 → {馬番: セル}。

    見出しに「予想」を含む列なら forecastWin、実オッズ列なら
    finalWin（複勝レンジが読めれば placeLow/placeHigh も）。
    出所を取り違えないための判定で、推測では昇格させない。

    列の特定は見出しの位置ではなくセル class を主に使う
    （2026-11-30 の実ページで確認した構造差への対応）：
      * 中央の見出しセルは class=Popular で本文が「更新」だけ
        （「オッズ」の語が無い）ため、見出しテキストでは引けない。
      * 地方の本文行は馬体重セル（class=Weight）の中に
        class="Popular Txt_R"（単勝）と "Popular Txt_C"（人気）
        の td が入れ子になった不正な HTML で、行のセル数が
        見出しと一致しない。
    単勝セルは class に Popular と Txt_R を両方持つ td。
    クラスで見つからない場合だけ、見出し位置の従来方式に落とす。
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
    # 予想／実の判定：Popular（人気列 Popular_Ninki を除く）の
    # 見出しセル、無ければ「オッズ」を含む見出しセルを見る。
    is_forecast = None
    for cell in rows[header_at]:
        classes = cell.get("class") or []
        text = clean_text(cell.get_text(" ", strip=True))
        if "Popular" in classes and "Popular_Ninki" not in classes:
            is_forecast = "予想" in text
            break
        if "オッズ" in text:
            is_forecast = "予想" in text
            break
    odds_idx = header_index(header, "オッズ")
    no_idx = header_index(header, "馬番")
    out: dict = {}
    for tr in table.find_all("tr")[header_at + 1:]:
        cells = tr.find_all(["td", "th"], recursive=False)
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        number = _row_number(texts, no_idx)
        if number is None:
            continue
        cell_text = None
        for td in tr.find_all("td"):
            classes = td.get("class") or []
            if "Popular" in classes and "Txt_R" in classes:
                cell_text = clean_text(
                    td.get_text(" ", strip=True))
                break
        if cell_text is None and odds_idx is not None \
                and len(texts) > odds_idx:
            cell_text = texts[odds_idx]
        if cell_text is None:
            continue
        win = _odds_cell_value(cell_text)
        if win is None:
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
# db.netkeiba（血統・馬プロフィール・全履歴）
# 既存の馬プロフィール収集（horse-profiles-full の parse_lib.py /
# build.py）のパース・組立ロジックを移植したもの。取得先は公開
# ページ（ログイン不要）で、出力は arvexq-horse-profiles-v1 と
# race-details（API 形式）の形に合わせる。推定で埋めない。
# ------------------------------------------------------------------

_DB_HORSE_HREF = re.compile(r"/horse/([0-9a-f]+)/?$")
_DB_COUNTRY_SUFFIX = re.compile(r"\s*\([^()]*\)\s*$")
DB_URLS = {
    "ped": "https://db.netkeiba.com/horse/ped/{id}/",
    "horse": "https://db.netkeiba.com/horse/{id}/",
    "mare": "https://db.netkeiba.com/horse/mare/{id}/",
    "result": "https://db.netkeiba.com/horse/result/{id}/",
}
PED_KEYS = ["sire", "dam", "damSire", "sireSire", "sireDam",
            "damDam", "sireSireSire", "sireSireDam", "sireDamSire",
            "sireDamDam", "damSireSire", "damSireDam", "damDamSire",
            "damDamDam"]


def _db_clean_name(text):
    if text is None:
        return None
    t = text.replace("\xa0", " ")
    t = re.sub(r"\s+", " ", t).strip()
    t = _DB_COUNTRY_SUFFIX.sub("", t).strip()
    return t or None


def _db_anchor_first_line(a):
    parts = []
    for node in a.contents:
        if getattr(node, "name", None) == "br":
            break
        parts.append(node.get_text() if hasattr(node, "get_text")
                     else str(node))
    return "".join(parts)


def _db_cell_name(cell):
    if cell is None:
        return None
    a = cell.find("a", href=_DB_HORSE_HREF)
    if a:
        return _db_clean_name(_db_anchor_first_line(a))
    parent = cell.find("div", class_="parent") or cell
    first_div = parent.find("div") or parent
    txt = first_div.get_text(" ", strip=True)
    txt = txt.split("[")[0].strip()
    txt = re.sub(r"\s*\d{4}\s.*$", "", txt).strip()
    return _db_clean_name(txt)


def _db_cell_id(cell):
    if cell is None:
        return None
    a = cell.find("a", href=_DB_HORSE_HREF)
    if a:
        m = _DB_HORSE_HREF.search(a.get("href", ""))
        if m:
            return m.group(1)
    return None


def parse_db_ped(html: str):
    """db の血統表ページ → 5代血統の各名前 + dam_id / sire_id。"""
    soup = BeautifulSoup(html, "html.parser")
    tab = soup.find("table", class_="blood_table")
    if tab is None:
        return None
    grid = {}
    rows = tab.find_all("tr")
    for ri, tr in enumerate(rows):
        ci = 0
        for cell in tr.find_all(["td", "th"], recursive=False):
            while (ri, ci) in grid:
                ci += 1
            rs = int(cell.get("rowspan") or 1)
            cs = int(cell.get("colspan") or 1)
            for dr in range(rs):
                for dc in range(cs):
                    grid[(ri + dr, ci + dc)] = cell
            ci += cs
    sire_cell = grid.get((0, 0))
    if sire_cell is None:
        return None
    R = int(sire_cell.get("rowspan") or 16)
    q, h = R // 4, R // 2
    pos = {
        "sire": (0, 0), "sireSire": (0, 1), "sireSireSire": (0, 2),
        "sireSireDam": (q, 2),
        "sireDam": (h, 1), "sireDamSire": (h, 2),
        "sireDamDam": (h + q, 2),
        "dam": (R, 0), "damSire": (R, 1), "damSireSire": (R, 2),
        "damSireDam": (R + q, 2),
        "damDam": (R + h, 1), "damDamSire": (R + h, 2),
        "damDamDam": (R + h + q, 2),
    }
    out = {}
    for key, (r, c) in pos.items():
        name = _db_cell_name(grid.get((r, c)))
        if name:
            out[key] = name
    out["dam_id"] = _db_cell_id(grid.get((R, 0)))
    out["sire_id"] = _db_cell_id(grid.get((0, 0)))
    return out


def parse_db_prof(html: str):
    """db の馬ページ → 馬主・生産者・調教師・現役表示・通算成績。"""
    soup = BeautifulSoup(html, "html.parser")
    tab = soup.find("table", class_="db_prof_table")
    prof = {}
    if tab is not None:
        for tr in tab.find_all("tr"):
            th = tr.find("th")
            td = tr.find("td")
            if th is not None and td is not None:
                prof[th.get_text(strip=True)] = \
                    td.get_text(" ", strip=True)
    status_el = soup.find(class_="txt_01")
    status_txt = status_el.get_text() if status_el is not None \
        else ""
    out = {
        "owner": prof.get("馬主") or None,
        "producer": prof.get("生産者") or None,
        "trainer": prof.get("調教師") or None,
        "status_active": "現役" in status_txt,
        "raw": prof,
    }
    rec = prof.get("通算成績") or ""
    m = re.search(r"(\d+)戦(\d+)勝", rec)
    if m:
        out["total_starts"] = int(m.group(1))
        out["total_wins"] = int(m.group(2))
    return out


def parse_db_mare(html: str):
    """db の繁殖牝馬ページ → 産駒リスト [{id, name, sex, year,
    sire}]。"""
    soup = BeautifulSoup(html, "html.parser")
    target = None
    for tab in soup.find_all("table"):
        first = tab.find("tr")
        if first is None:
            continue
        head = [c.get_text(strip=True)
                for c in first.find_all(["th", "td"])]
        if "年度" in head and "父名" in head:
            target = tab
            break
    if target is None:
        return []
    out = []
    for tr in target.find_all("tr")[1:]:
        cells = tr.find_all(["td", "th"], recursive=False)
        if len(cells) < 4:
            continue
        year_txt = cells[0].get_text(strip=True)
        name_a = cells[1].find("a", href=_DB_HORSE_HREF)
        hid = None
        if name_a:
            m = _DB_HORSE_HREF.search(name_a.get("href", ""))
            if m:
                hid = m.group(1)
        name = _db_clean_name(cells[1].get_text())
        sex = cells[2].get_text(strip=True)
        sire = _db_clean_name(cells[3].get_text())
        try:
            year = int(year_txt)
        except ValueError:
            continue
        if not name:
            continue
        out.append({"id": hid, "name": name, "sex": sex,
                    "year": year, "sire": sire})
    return out


_DB_JRA_VENUES = {"札幌", "函館", "福島", "新潟", "東京", "中山",
                  "中京", "京都", "阪神", "小倉"}
_DB_NAR_VENUES = {"門別", "盛岡", "水沢", "浦和", "船橋", "大井",
                  "川崎", "金沢", "笠松", "名古屋", "園田", "姫路",
                  "佐賀", "高知"}
_DB_GRADE_RE = re.compile(r"\((JG|Jpn|G)(I{1,3}|[123])\)")
_DB_LVL = {"I": 1, "II": 2, "III": 3, "1": 1, "2": 2, "3": 3}
_DB_SPONSOR_PREFIXES = ["東京中日スポーツ杯", "東京中日S杯",
                        "TV西日本", "テレ玉杯"]


def _is_banei_venue(venue):
    normalized = clean_text(str(venue or ""))
    folded = normalized.casefold()
    return ("帯広" in normalized or "ばんえい" in normalized
            or "obihiro" in folded or "banei" in folded)


def _db_circuit_of(venue):
    base = re.sub(r"\d+$", "", re.sub(r"^\d", "", venue or ""))
    if base in _DB_JRA_VENUES:
        return "JRA"
    if base in _DB_NAR_VENUES:
        return "NAR"
    return "OVS"


def _db_grade_of(race_name):
    m = _DB_GRADE_RE.search(race_name or "")
    if not m:
        return None
    kind, lvl = m.group(1), _DB_LVL[m.group(2)]
    if kind == "JG":
        return f"JG{lvl}"
    return f"G{lvl}"


def _db_bare_race_name(race_name):
    n = _DB_GRADE_RE.sub("", race_name or "")
    n = re.sub(r"【[^】]*】", "", n)
    n = re.sub(r"【[^】]*$", "", n).strip()
    for s in _DB_SPONSOR_PREFIXES:
        if n.startswith(s):
            n = n[len(s):]
    return n.strip()


_HEAD_GRADE_FOLD = str.maketrans({
    "（": "(", "）": ")", "Ｇ": "G", "Ｊ": "J", "ｐ": "p", "ｎ": "n",
    "Ⅰ": "I", "Ⅱ": "II", "Ⅲ": "III",
    "１": "1", "２": "2", "３": "3"})
_HEAD_GRADE_RE = re.compile(r"\((JG|Jpn|G)(I{1,3}|[123])\)", re.I)


def _head_grade_of(text):
    """見出し文字列（出馬表ページのタイトル等）→ グレード表記。

    ネット競馬の出馬表ページは <title> が
    「阪神ＪＦ(G1) 出馬表 | …」「カペラＳ(G3) 出馬表 | …」の形で、
    レース名の直後にグレードを括弧書きする（DB の成績ページの
    (G1)/(Jpn3) と同じ流儀で、実物で確認済み 2026-12-13）。
    全角括弧・全角英字・ローマ数字の揺れは半角へ寄せてから
    _DB_GRADE_RE と同じ括弧形式で拾う。通常レースの
    「(2勝クラス)」のような括弧はグレード形式に一致しないので
    拾わない。拾えなければ None（推測で埋めない）。
    戻り値は "G1" / "Jpn3" / "JG1" の形（_db_grade_of と違い
    Jpn は Jpn のまま残す。スコープ側の GRADE_RANK が区別する）。
    """
    if not text:
        return None
    folded = str(text).translate(_HEAD_GRADE_FOLD)
    m = _HEAD_GRADE_RE.search(folded)
    if not m:
        return None
    kind = {"G": "G", "JPN": "Jpn", "JG": "JG"}[m.group(1).upper()]
    return f"{kind}{_DB_LVL[m.group(2).upper()]}"


def parse_db_results_summary(html: str):
    """db の成績ページ → 兄弟馬の勝ち数集計用の要約（既存
    parse_results の移植）。"""
    soup = BeautifulSoup(html, "html.parser")
    tab = soup.find("table", class_="db_h_race_results")
    out = {"races": [], "jra_wins": 0, "nar_wins": 0, "ovs_wins": 0,
           "last_date": None, "graded": [], "win_races": []}
    if tab is None:
        return out
    for tr in tab.find_all("tr")[1:]:
        cells = [c.get_text(" ", strip=True)
                 for c in tr.find_all("td")]
        if len(cells) < 12:
            continue
        date, venue = cells[0], cells[1]
        race_name, finish = cells[4], cells[11]
        if not re.match(r"^\d{4}/\d{2}/\d{2}$", date):
            continue
        if _is_banei_venue(venue):
            continue
        circuit = _db_circuit_of(venue)
        prize = 0.0
        try:
            prize = float(cells[-1].replace(",", "")) \
                if cells[-1] else 0.0
        except ValueError:
            prize = 0.0
        race = {"date": date, "venue": venue, "circuit": circuit,
                "race_name": race_name, "finish": finish,
                "prize": prize}
        out["races"].append(race)
        if out["last_date"] is None or date > out["last_date"]:
            out["last_date"] = date
        if finish == "1":
            out[{"JRA": "jra_wins", "NAR": "nar_wins",
                 "OVS": "ovs_wins"}[circuit]] += 1
            out["win_races"].append({"date": date,
                                     "circuit": circuit})
        grade = _db_grade_of(race_name)
        if grade and finish in ("1", "2", "3"):
            out["graded"].append({
                "finish": int(finish),
                "name": _db_bare_race_name(race_name),
                "grade": grade, "prize": prize, "date": date,
                "race_name": race_name,
            })
    return out


def _time_to_sec(text):
    if not text:
        return None
    t = str(text).strip()
    m = re.match(r"^(?:(\d+):)?(\d{1,2}\.\d)$", t)
    if not m:
        return None
    return (int(m.group(1)) * 60 if m.group(1) else 0) \
        + float(m.group(2))


def _parse_passing(text: str):
    """db 成績表の「通過」文字列 → コーナー別通過順位リスト。

    形式は "4-4-3-3"（コーナー順）。ハイフン区切りの数字列
    として読めない場合は None（作らない）。
    """
    if not text:
        return None
    parts = [p.strip() for p in text.split("-")]
    if not parts or any(not p.isdigit() for p in parts):
        return None
    return [int(p) for p in parts]


def first3f_seconds(laps):
    """レースのラップ列 → 前半 3F（先頭 3 ハロンの合計）。

    ラップが 3 本未満なら None（作らない）。
    """
    if not laps or len(laps) < 3:
        return None
    try:
        return round(sum(float(x) for x in laps[:3]), 1)
    except (TypeError, ValueError):
        return None


def load_results_index(nk_results_dir):
    """結果レーンの保存済み結果（nk_results/<日付>.json）から
    netkeiba race_id → {raceLapTimes, finishers:{馬名: 行}}
    の索引を作る。ディレクトリが無い・読めないファイルは
    静かに飛ばす（索引は補助であり、無い日は付けない）。
    """
    index: dict[str, dict] = {}
    root = Path(nk_results_dir) if nk_results_dir else None
    if root is None or not root.is_dir():
        return index
    for path in sorted(root.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for race in (data.get("races") or {}).values():
            nk_id = race.get("netkeibaRaceId")
            result = race.get("result")
            if not nk_id or not result:
                continue
            finishers = {}
            for f in result.get("finishers") or []:
                if f.get("name"):
                    # 結合に使う2項目だけ残す（索引を軽く保つ）。
                    finishers[f["name"]] = {
                        "marginText": f.get("marginText"),
                        "cornerPositions": f.get("cornerPositions"),
                    }
            index[str(nk_id)] = {
                "raceLapTimes": result.get("raceLapTimes"),
                "finishers": finishers,
            }
    return index


def enrich_runs_with_results(runs, horse_name: str, index: dict):
    """過去走に結果レーンの実測を結合する。

    - 前半 3F（first3FSeconds）はレース単位のラップから。
    - 着差・通過は db 成績表で取れている分を優先し、欠けた
      分だけ結果表の当該馬の行で補う。
    索引に無いレース・読めない値は付けない（作らない）。
    """
    if not runs or not index:
        return runs
    for run in runs:
        race_id = run.get("raceId")
        if not race_id:
            continue
        entry = index.get(str(race_id))
        if entry is None:
            continue
        f3 = first3f_seconds(entry.get("raceLapTimes"))
        if f3 is not None:
            run["first3FSeconds"] = f3
        fin = (entry.get("finishers") or {}).get(horse_name)
        if fin is not None:
            if run.get("marginText") is None \
                    and fin.get("marginText") is not None:
                run["marginText"] = fin["marginText"]
            if not run.get("cornerPositions") \
                    and fin.get("cornerPositions"):
                run["cornerPositions"] = fin["cornerPositions"]
    return runs


def parse_db_result_runs(html: str):
    """db の成績ページ → 全過去走リスト（race-details の
    allPastRuns の元データ）。

    列位置は見出し（日付/開催/R/レース名/着順/距離/馬場/タイム）
    から決める。レース名のリンク先に race_id があれば raceId
    として保持する（対戦表の結合キーに使う）。読めない値は
    None のまま（作らない）。

    着差（marginText）と通過（cornerPositions）も同じ表の
    「着差」「通過」列から取る。通過は "4-4-3-3" 形式の
    コーナー別通過順位で、最後の要素が 4 角位置。前半 3F は
    馬ページには無い（レース単位のラップ）ため、ここでは
    付けない。結果レーンの raceLapTimes との結合で付ける
    （enrich_runs_with_results）。
    """
    soup = BeautifulSoup(html, "html.parser")
    tab = soup.find("table", class_="db_h_race_results")
    if tab is None:
        # 成績表が無い場合でも、ページ自体が「競走データが
        # ありません」と明示している場合は未出走（0走）として
        # 空リストを返す。取得失敗やページ構造の変化ではこの
        # 文言は出ないため、失敗（None）と区別できる（根拠:
        # 2026-12-11 に未出走馬セオドアの実ページ
        # db.netkeiba.com/horse/result/2024103839/ で確認。
        # 見出し「〜の競走成績」と本文の明示文言の両方を要求
        # するので、壊れたページを 0走と誤認しない）。
        text = soup.get_text(" ", strip=True)
        if "競走データがありません" in text \
                and "競走成績" in text:
            return []
        return None
    rows = tab.find_all("tr")
    if len(rows) < 2:
        return []
    header = [clean_text(c.get_text(" ", strip=True))
              for c in rows[0].find_all(["th", "td"])]

    # 2026-12-12: 見出しは空白を無視して照合する。実ページの見出しは
    # 「着<br>順」「馬<br>場」のように改行入りで、get_text(" ") で
    # 「着 順」になり完全一致しなかった。その結果、保存済みの過去走
    # 約3万件すべてで着順と馬場が None だった（対戦成績が全頭0、
    # 前走着順も race-details からは取れていなかった）。
    squeezed = [h.replace(" ", "") for h in header]

    def col(*names):
        for i, h in enumerate(squeezed):
            if h in names:
                return i
        return None

    i_date = col("日付")
    i_venue = col("開催")
    i_rno = col("R")
    i_title = col("レース名")
    i_finish = col("着順")
    i_dist = col("距離")
    i_cond = col("馬場")
    i_time = col("タイム")
    i_margin = col("着差")
    i_passing = col("通過")
    if i_date is None or i_title is None:
        return None
    # 標準の成績表（日付・開催・天気・R・レース名…）なら、着順は
    # 12列目・馬場は16列目。parse_db_results_summary が同じ位置で
    # 兄弟の勝ち数を読めているので、見出しが読めない時はこの位置を使う。
    standard = i_date == 0 and i_title == 4 and len(header) >= 16
    if i_finish is None and standard:
        i_finish = 11
    if i_cond is None and standard and squeezed[15].startswith("馬"):
        i_cond = 15
    # 標準レイアウトでは着差は19列目・通過は21列目（タイムの
    # 2つ後と4つ後）。見出しが読めない時だけ、見出し文字列の
    # 先頭文字で裏取りできた場合に限ってこの位置を使う。
    if i_margin is None and standard and len(header) >= 19 \
            and squeezed[18].startswith("着"):
        i_margin = 18
    if i_passing is None and standard and len(header) >= 21 \
            and squeezed[20].startswith("通"):
        i_passing = 20
    runs = []
    for tr in rows[1:]:
        cells = tr.find_all("td")
        if len(cells) <= max(i for i in (i_date, i_title)
                             if i is not None):
            continue

        def text_at(i):
            if i is None or len(cells) <= i:
                return ""
            return clean_text(cells[i].get_text(" ", strip=True))

        date_txt = text_at(i_date)
        m = re.match(r"^(\d{4})/(\d{2})/(\d{2})$", date_txt)
        if not m:
            continue
        date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        venue_raw = text_at(i_venue)
        track = re.sub(r"^\d+", "", re.sub(r"\d+$", "", venue_raw)) \
            or venue_raw
        if _is_banei_venue(track):
            continue
        title = text_at(i_title)
        race_id = None
        if i_title is not None:
            a = cells[i_title].find("a", href=True)
            if a:
                mm = re.search(r"/race/(\d{12})/?", a["href"])
                if mm:
                    race_id = mm.group(1)
        race_no = to_int(text_at(i_rno))
        if race_no is None and race_id:
            race_no = int(race_id[10:12])
        finish = to_int(text_at(i_finish))
        surface = distance = None
        dist_txt = text_at(i_dist)
        md = re.match(r"^(芝|ダ|障)[^0-9]*(\d{3,4})", dist_txt)
        if md:
            surface = {"芝": "芝", "ダ": "ダート",
                       "障": "障害"}[md.group(1)]
            distance = int(md.group(2))
        condition = text_at(i_cond) or None
        if condition == "稍":
            condition = "稍重"
        if condition == "不":
            condition = "不良"
        # 着差は勝ち馬が空欄（結果レーンの marginText と同じ
        # 意味）。列自体が無い表では None（作らない）。
        margin = text_at(i_margin) if i_margin is not None else None
        corners = _parse_passing(text_at(i_passing)) \
            if i_passing is not None else None
        runs.append({
            "date": date, "track": track, "raceNumber": race_no,
            "raceId": race_id, "title": title,
            "surface": surface, "distance": distance,
            "timeSeconds": _time_to_sec(text_at(i_time)),
            "finish": finish, "condition": condition,
            "marginText": margin, "cornerPositions": corners,
        })
    runs.sort(key=lambda r: r["date"], reverse=True)
    return runs


# -- プロフィール組立（既存 build.py の移植） --------------------

_GRADE_RANK = {"G1": 4, "JG1": 4, "G2": 3, "JG2": 3,
               "G3": 2, "JG3": 2}


def _graded_segment(graded):
    if not graded:
        return None
    best = min(g["finish"] for g in graded)
    sel = [g for g in graded if g["finish"] == best]
    dd = {}
    for g in sel:
        k = (g["name"], g["grade"])
        if k not in dd or (g["prize"], g["date"]) > \
                (dd[k]["prize"], dd[k]["date"]):
            dd[k] = g
    sel = sorted(dd.values(),
                 key=lambda g: (-_GRADE_RANK.get(g["grade"], 0),
                                g["date"]))
    names = "、".join(f"{g['name']}({g['grade']})" for g in sel)
    return f"{best}着-{names}"


def _sibling_note(off, jra_w, nar_w, ovs_w, graded, trainer,
                  status_active):
    base = f"{off['sex']}{off['year']} {off['sire']}" \
        if off.get("sire") else f"{off['sex']}{off['year']}"
    parts = []
    win_parts = []
    if jra_w:
        win_parts.append(f"{jra_w}勝")
    if nar_w:
        win_parts.append(f"地方{nar_w}勝")
    if ovs_w:
        win_parts.append(f"海外{ovs_w}勝")
    if win_parts:
        parts.append("、".join(win_parts))
    if status_active and trainer and \
            ("美浦" in trainer or "栗東" in trainer):
        parts.append("中央現役")
    seg = _graded_segment(graded)
    if seg:
        parts.append(seg)
    if parts:
        return base + " " + "、".join(parts)
    return base


def _sibling_entry(off, results_summary, prof):
    """兄弟1頭分の {name, wins, note}（既存 sibling_entry の移植。
    results_summary / prof は取得できなかった場合 None）。"""
    entry = {"name": off["name"]}
    wins = 0
    jra_w = nar_w = ovs_w = 0
    graded = []
    trainer = None
    status_active = False
    if results_summary is not None:
        jra_w = results_summary["jra_wins"]
        nar_w = results_summary["nar_wins"]
        ovs_w = results_summary["ovs_wins"]
        wins = jra_w + nar_w + ovs_w
        graded = list(results_summary["graded"])
        win_races = list(results_summary["win_races"])
    else:
        win_races = []
    if prof is not None:
        trainer = prof.get("trainer")
        status_active = bool(prof.get("status_active"))
        if prof.get("total_wins") is not None:
            total = prof["total_wins"]
            excess = wins - total
            if excess > 0:
                counts = {"JRA": jra_w, "NAR": nar_w, "OVS": ovs_w}
                dropped_dates = set()
                for wr in sorted(win_races,
                                 key=lambda w: w["date"],
                                 reverse=True):
                    if excess <= 0:
                        break
                    if counts[wr["circuit"]] > 0:
                        counts[wr["circuit"]] -= 1
                        dropped_dates.add(wr["date"])
                        excess -= 1
                jra_w, nar_w, ovs_w = (counts["JRA"], counts["NAR"],
                                       counts["OVS"])
                if dropped_dates:
                    graded = [g for g in graded
                              if not (g["finish"] == 1
                                      and g["date"] in dropped_dates)]
            wins = total
    entry["wins"] = wins
    entry["note"] = _sibling_note(off, jra_w, nar_w, ovs_w, graded,
                                  trainer, status_active)
    return entry


def assemble_profile(self_id, name, ped, prof, offspring,
                     sibling_data):
    """1頭分のプロフィール（arvexq-horse-profiles-v1 の1エントリ）。

    ped / prof / offspring はパース結果（None = ページが取れて
    いない）。sibling_data は {兄弟id: (results_summary, prof)}。
    戻り値は (profile, missing) で、missing は取れなかった
    ページ種別のリスト（黙って落とさないための記録）。
    """
    missing: list[str] = []
    profile = {"name": name}
    if ped is None:
        missing.append("ped")
        ped = {}
    for k in PED_KEYS:
        if ped.get(k):
            profile[k] = ped[k]
    if prof is not None:
        if prof.get("owner"):
            profile["owner"] = prof["owner"]
        if prof.get("producer"):
            profile["producer"] = prof["producer"]
    else:
        missing.append("horse")
    siblings = []
    if offspring is None:
        if ped.get("dam_id"):
            missing.append("mare")
    else:
        for off in offspring:
            if off.get("id") is not None and \
                    off.get("id") == self_id:
                continue
            if off.get("id") is None and off["name"] == name:
                continue
            summary = prof_s = None
            if off.get("id"):
                summary, prof_s = sibling_data.get(
                    off["id"], (None, None))
            siblings.append(_sibling_entry(off, summary, prof_s))
    profile["siblings"] = siblings
    return profile, missing


# ------------------------------------------------------------------
# 出馬表の追加情報（馬ID・枠/性齢/斤量・レース見出し）
# race-entries の保存形式は変えず、details / profiles 用にだけ
# 同じ表から拾う。
# ------------------------------------------------------------------

_HORSE_ID_RE = re.compile(r"/horse/(\d{10})/?")
_MODAL_HORSE_ID_RE = re.compile(r"horse_id=(\d{10})")


def _shutuba_table_rows(html: str):
    """出馬表の表と見出し行位置を返す（無ければ (None, None)）。"""
    soup = BeautifulSoup(html, "html.parser")
    table = find_table(soup, ("馬名",), min_rows=3)
    if table is None:
        return None, None
    rows = table_rows(table)
    for i, cells in enumerate(rows[:3]):
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if any("馬名" in t for t in texts):
            return rows, (i, texts)
    return None, None


def parse_horse_ids(html: str) -> dict:
    """出馬表 → {馬番: netkeiba 馬ID}。馬名セルのリンク
    （db の馬ページ、または SP モーダルの horse_id）から取る。"""
    rows, header_info = _shutuba_table_rows(html)
    if rows is None:
        return {}
    header_at, header = header_info
    no_idx = header_index(header, "馬番", "馬 番")
    name_idx = header_index(header, "馬名")
    if name_idx is None:
        return {}
    out: dict = {}
    for cells in rows[header_at + 1:]:
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        if len(texts) <= name_idx:
            continue
        number = None
        if no_idx is not None and len(texts) > no_idx:
            number = horse_number_cell(texts[no_idx])
        if number is None:
            for t in texts[:2]:
                number = horse_number_cell(t)
                if number is not None:
                    break
        if number is None:
            continue
        link = cells[name_idx].find("a", href=True)
        if link is None:
            continue
        href = link.get("href", "")
        m = _HORSE_ID_RE.search(href) \
            or _MODAL_HORSE_ID_RE.search(href)
        if m:
            out[str(number)] = m.group(1)
    return out


def parse_shutuba_rich(html: str) -> dict:
    """出馬表 → {馬番: {frameNumber, sex, age, carriedWeight}}
    （race-details の runner 項目用）。"""
    rows, header_info = _shutuba_table_rows(html)
    if rows is None:
        return {}
    header_at, header = header_info
    no_idx = header_index(header, "馬番", "馬 番")
    frame_idx = header_index(header, "枠番", "枠")
    sexage_idx = header_index(header, "性齢", "性別")
    weight_idx = header_index(header, "斤量")
    out: dict = {}
    for cells in rows[header_at + 1:]:
        texts = [clean_text(c.get_text(" ", strip=True))
                 for c in cells]
        number = None
        if no_idx is not None and len(texts) > no_idx:
            number = horse_number_cell(texts[no_idx])
        if number is None:
            for t in texts[:2]:
                number = horse_number_cell(t)
                if number is not None:
                    break
        if number is None:
            continue
        entry = {"frameNumber": None, "sex": None, "age": None,
                 "carriedWeight": None}
        if frame_idx is not None and len(texts) > frame_idx:
            entry["frameNumber"] = to_int(texts[frame_idx])
        if sexage_idx is not None and len(texts) > sexage_idx:
            t = texts[sexage_idx]
            if t and t[0] in "牡牝セ":
                entry["sex"] = t[0]
            ma = re.match(r"[牡牝セ](\d+)", t)
            if ma:
                entry["age"] = int(ma.group(1))
        if weight_idx is not None and len(texts) > weight_idx:
            entry["carriedWeight"] = to_float(texts[weight_idx])
        out[str(number)] = entry
    return out


def parse_race_head(html: str) -> dict:
    """出馬表の見出し → {title, weather, condition, startTime, grade}
    （race-details の detail 項目用。取れない項目は None）。

    grade はページの <title> にあるネット競馬自身のグレード表記
    （「阪神ＪＦ(G1) 出馬表 | …」）から拾う。タイトルに無ければ
    h1 の文字列も見る。どちらにも無ければ None のまま（推測で
    埋めない）。"""
    soup = BeautifulSoup(html, "html.parser")
    out = {"title": None, "weather": None, "condition": None,
           "startTime": None, "grade": None}
    h1 = soup.find("h1", class_="RaceName")
    h1_text = ""
    if h1:
        h1_text = clean_text(h1.get_text(" ", strip=True))
        out["title"] = h1_text or None
    page_title = soup.title.get_text() if soup.title else ""
    if not out["title"]:
        out["title"] = page_title.split(" 出馬表")[0].strip() or None
    out["grade"] = _head_grade_of(page_title) \
        or _head_grade_of(h1_text)
    rd = soup.find("div", class_="RaceData01")
    if rd:
        rdt = clean_text(rd.get_text(" ", strip=True))
        mwe = re.search(r"天候[:：]\s*(\S+)", rdt)
        mco = re.search(r"馬場[:：]\s*(\S+)", rdt)
        mpo = re.search(r"(\d{1,2}:\d{2})発走", rdt)
        if mwe:
            out["weather"] = mwe.group(1)
        if mco:
            out["condition"] = mco.group(1)
            if out["condition"] == "稍":
                out["condition"] = "稍重"
            if out["condition"] == "不":
                out["condition"] = "不良"
        if mpo:
            out["startTime"] = mpo.group(1)
    return out


# ------------------------------------------------------------------
# 旧形式の horse-analysis HTML パーサー。
# 現行収集は race_api AplFreqSum を使い、modal HTML は取得しない。
# ------------------------------------------------------------------

def discover_modal_links(html: str, base_url: str = "") -> dict:
    """SP 版出馬表 → {馬番: (馬ID, モーダルURL)}。

    モーダルリンクのある行から馬番（行内の最初の馬番セル）を
    引く。リンクが無いページでは空 dict（呼び出し側が候補 URL
    を組み立てて試す）。
    """
    soup = BeautifulSoup(html, "html.parser")
    out: dict = {}
    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        if "modal/horse.html" not in href:
            continue
        m = _MODAL_HORSE_ID_RE.search(href)
        if not m:
            continue
        hid = m.group(1)
        tr = a.find_parent("tr")
        number = None
        if tr is not None:
            for c in tr.find_all(["td", "th"]):
                number = horse_number_cell(
                    clean_text(c.get_text(" ", strip=True)))
                if number is not None:
                    break
        if number is None:
            continue
        from urllib.parse import urljoin
        out[str(number)] = (hid, urljoin(
            base_url or "https://race.sp.netkeiba.com/", href))
    return out


def _page_assets(html: str):
    """ページの資産一覧（スクリプト src と、インライン
    スクリプト内の URL らしき文字列）。認証情報は含まない。"""
    soup = BeautifulSoup(html, "html.parser")
    srcs = [s.get("src") for s in soup.find_all("script")
            if s.get("src")]
    inline_urls = set()
    for s in soup.find_all("script"):
        if s.get("src"):
            continue
        body = s.get_text() or ""
        inline_urls |= set(re.findall(
            r"(?:https?:)?//[A-Za-z0-9._\-/]+(?:\?[^\"'\s<>]*)?",
            body))
        inline_urls |= set(re.findall(
            r"[\"'](/[A-Za-z0-9._\-/]*(?:api|modal|horse)"
            r"[A-Za-z0-9._\-/]*(?:\?[^\"'\s<>]*)?)[\"']", body))
    return srcs, sorted(inline_urls)


def page_asset_summary(html: str, limit: int = 420) -> str:
    """シェル応答の資産を短い文字列にする（失敗理由に残し、
    次回実走の collection-failures.json から裏側の取得先を
    特定できるようにする）。"""
    srcs, inline_urls = _page_assets(html)
    parts = [f"src:{s}" for s in srcs[:8]]
    parts += [f"url:{u}" for u in inline_urls[:8]]
    return " ".join(parts)[:limit]


def describe_page_assets(html: str, label: str) -> None:
    """NK_DEBUG=1 のとき、シェルしか返らないページの裏側を特定
    するための構造診断（スクリプト src・インラインスクリプト内
    の URL らしき文字列・リンク一覧）を出す。認証情報・個人
    情報は含まない。"""
    if not DEBUG:
        return
    soup = BeautifulSoup(html, "html.parser")
    debug(f"{label}: assets of {len(html)} bytes")
    srcs, inline_urls = _page_assets(html)
    for src in srcs[:20]:
        debug(f"  script src: {src}")
    for u in inline_urls[:20]:
        debug(f"  inline url: {u}")
    hrefs = [a.get("href") for a in soup.find_all("a", href=True)]
    for h in hrefs[:30]:
        debug(f"  link: {h}")


_ANALYSIS_MARK_RE = re.compile(r"判定[^◎○▲△☆×・\-]{0,8}"
                               r"([◎○▲△☆×])")
_ANALYSIS_GRADE_RE = re.compile(r"([A-E])(?![A-Za-z])")


def _analysis_section_block(soup, section: str):
    """セクション見出しの要素から、そのセクションの内容を含む
    コンテナを返す（見出しの親要素を辿り、表か判定を含むもの）。"""
    for el in soup.find_all(True):
        if el.name in ("script", "style"):
            continue
        own = clean_text(el.get_text(" ", strip=True))
        if own != section:
            continue
        node = el
        for _ in range(4):
            parent = node.parent
            if parent is None or parent.name in (
                    "[document]", "html", "body"):
                break
            node = parent
            text = clean_text(node.get_text(" ", strip=True))
            if "判定" in text or node.find("table") is not None:
                return node
        return el.parent or el
    return None


def parse_horse_analysis(html: str, name: str | None):
    """モーダル（tab=2）の HTML → horse-analysis の1頭分
    {name, 総合評価, <セクション>: {判定, ...}}。

    ビルダーが読むのは総合評価と各セクションの判定だけだが、
    保存形式（2026-11-19 の実績形式）に合わせて、セクション内
    の集計表（着順/勝率/複勝率）が読める場合は内訳も保持する。
    評価の実体が無い（シェル・初出走表示のみ等）場合は None。
    """
    soup = BeautifulSoup(html, "html.parser")
    text = clean_text(soup.get_text(" ", strip=True))
    if "総合評価" not in text and not any(
            s in text for s in ANALYSIS_SECTIONS):
        return None
    overall = None
    for el in soup.find_all(True):
        if el.name in ("script", "style"):
            continue
        own = clean_text(el.get_text(" ", strip=True))
        if "総合評価" not in own or len(own) > 40:
            continue
        m = _ANALYSIS_GRADE_RE.search(own.replace("総合評価", ""))
        if m:
            overall = m.group(1)
            break
    if overall is None:
        m = re.search(r"総合評価[^A-E]{0,24}([A-E])(?![A-Za-z])",
                      text)
        if m:
            overall = m.group(1)
    entry: dict = {"name": name, "総合評価": overall}
    found = overall is not None
    for section in ANALYSIS_SECTIONS:
        block = _analysis_section_block(soup, section)
        if block is None:
            continue
        btext = clean_text(block.get_text(" ", strip=True))
        sec: dict = {}
        mm = _ANALYSIS_MARK_RE.search(btext)
        if mm:
            sec["判定"] = mm.group(1)
        for table in block.find_all("table"):
            rows = table_rows(table)
            if len(rows) < 2:
                continue
            head = [clean_text(c.get_text(" ", strip=True))
                    for c in rows[0]]
            if not ("着順" in head and "勝率" in head):
                continue
            for cells in rows[1:]:
                texts = [clean_text(c.get_text(" ", strip=True))
                         for c in cells]
                if len(texts) < 4 or not texts[0]:
                    continue
                sec[texts[0]] = {
                    "着順": texts[1], "勝率": texts[2],
                    "複勝率": texts[3]}
        note = re.search(r"※[^\s]{4,}", btext)
        if note and "注記" not in sec:
            sec["注記"] = note.group(0)
        if sec:
            entry[section] = sec
            found = True
    if not found:
        return None
    return entry


def analysis_absent_reason(html: str):
    """評価が無いことがページ側で明示されている場合の理由。
    初出走馬は評価自体が無い（2026-11-23 に実物確認済み）。
    それ以外は None（取りこぼしとして扱う）。"""
    text = clean_text(BeautifulSoup(html, "html.parser")
                      .get_text(" ", strip=True))
    if "総合評価" in text:
        return None
    if "初出走" in text:
        return "初出走のため評価なし（ページ明示）"
    return None


def _analysis_score_mark(value, *, blood: bool = False):
    """netkeiba の表示スコアを、画面上の印に対応させる。"""
    try:
        score = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if blood:
        if 6.1 <= score <= 10:
            return "◎"
        if 3.1 <= score <= 6:
            return "○"
        if 1 <= score <= 3:
            return "△"
    else:
        if 6.5 <= score <= 10:
            return "◎"
        if 4.1 <= score <= 6.4:
            return "○"
        if 2 <= score <= 4:
            return "△"
    return None


def _analysis_api_subrow(root: dict, key: str, horse_id: str):
    rows = root.get(key)
    if isinstance(rows, dict):
        row = rows.get(horse_id)
        return row if isinstance(row, dict) else None
    if isinstance(rows, list):
        return next((row for row in rows
                     if isinstance(row, dict)
                     and str(row.get("horse_id") or "") == horse_id),
                    None)
    return None


def parse_horse_analysis_api(api_root: dict, roster: dict,
                             horse_ids: dict | None = None):
    """AplFreqSum API response を保存・予想用の馬番別データにする。"""
    rows = api_root.get("freq_horse")
    if not isinstance(rows, list):
        raise CollectError("AplFreqSum に freq_horse 配列がない")
    by_id: dict[str, dict] = {}
    by_name: dict[str, list[dict]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        horse_id = str(row.get("horse_id") or "")
        if horse_id:
            by_id[horse_id] = row
        name = clean_text(str(row.get("horse_name") or ""))
        if name:
            by_name.setdefault(name, []).append(row)

    horses: dict[str, dict] = {}
    absent: dict[str, str] = {}
    missing: list[str] = []
    horse_ids = horse_ids or {}
    sections = (
        ("コース", "course_score", False),
        ("距離", "kyori_score", False),
        ("産駒", "blood_score", True),
        ("ローテ", "rotate_score", False),
        ("枠順", "waku_score", False),
        ("その他", "other_score", False),
    )
    for number, runner in roster.items():
        number = str(number)
        runner = runner if isinstance(runner, dict) else {}
        horse_id = str(horse_ids.get(number) or "")
        row = by_id.get(horse_id) if horse_id else None
        if row is None:
            name = clean_text(str(runner.get("name") or ""))
            matches = by_name.get(name, [])
            if len(matches) == 1:
                row = matches[0]
                horse_id = str(row.get("horse_id") or "")
        if row is None:
            # The frontend renders "初出走" when AplFreqSum has no
            # row for the requested horse ID.
            absent[number] = "AplFreqSumに当該馬の評価行なし（初出走表示）"
            continue

        grade = str(row.get("total_eval") or "").strip().upper()
        if grade not in ("A", "B", "C", "D", "E"):
            grade = None
        entry: dict = {
            "name": row.get("horse_name") or runner.get("name"),
            "総合評価": grade,
            "api": {"freq_horse": row},
        }
        for key in ("freq_sire", "freq_bms", "freq_jockey",
                    "freq_trainer"):
            child = _analysis_api_subrow(api_root, key, horse_id)
            if child is not None:
                entry["api"][key] = child
        has_score = grade is not None
        for section, field, blood in sections:
            raw_score = row.get(field)
            mark = _analysis_score_mark(raw_score, blood=blood)
            if raw_score not in (None, ""):
                entry[section] = {"score": raw_score}
                if mark:
                    entry[section]["判定"] = mark
                has_score = True
        if has_score:
            horses[number] = entry
            continue

        try:
            starts = int(row.get("race_count") or 0)
        except (TypeError, ValueError):
            starts = None
        if starts == 0:
            absent[number] = "AplFreqSumに評価スコアなし（出走歴なし）"
        else:
            missing.append(number)
    return horses, absent, missing


# ------------------------------------------------------------------
# 収集オーケストレーション
# ------------------------------------------------------------------

# 2026-12-13 本人決定: 調子偏差値（judgements）は「ポイントを使う
# からいらん」ため収集を停止する。ALL_MATERIALS から外すことで
# barometer フェーズは走らず nk-judgements.json は新規に書かれない。
# _collect_judgements 本体と出力コードは再開可能な形で残してあり、
# 再開する場合はここへ "judgements" を戻すか、実行時に
# --materials で明示指定する。
ALL_MATERIALS = ("speed", "newspaper", "pace", "course",
                 "odds", "comments", "analysis",
                 "details", "profiles")

# 各馬評価（データ分析タブ）のセクション名。ビルダーは「判定を
# 持つ dict 値のキー」をセクションとして読むため、ページ側の
# セクション集合が正であり、このリストは発見の起点にすぎない。
ANALYSIS_SECTIONS = ("コース", "距離", "産駒", "ローテ", "枠順",
                     "その他")


def venue_slug(track: str | None, race_id: str) -> str:
    if track and track in VENUE_SLUGS:
        return VENUE_SLUGS[track]
    return f"venue{race_id[4:6]}"


def track_from_code(race_id: str, circuit: str):
    code = race_id[4:6]
    if circuit == "jra":
        return JRA_VENUES.get(code)
    return NAR_VENUES_KNOWN.get(code)


def _is_restriction_error(exc: BaseException) -> bool:
    """netkeiba 側の制限・認証系の失敗かどうか。

    ペーシングの減速判断にだけ使う。fetch_full の理由文のうち
    403/429・会員ゲート・セッション切れを制限シグナルとし、
    404 や通常の通信失敗は含めない。"""
    text = str(exc)
    return ("HTTP 403" in text or "HTTP 429" in text
            or "PREMIUM_ACCESS_DENIED" in text
            or "SESSION_EXPIRED" in text)


class RateLimiter:
    """スレッド間で共有する間隔制限（礼儀正しい範囲の並列化用）。

    acquire のたびに次回開始時刻を interval ずつ先へ送る。
    interval は固定ではなく、取得結果に応じて適応させる
    （AIMD 方式）：
    - 成功が success_window 回連続したら interval を少し
      縮める（min_interval が下限）。開始直後は従来どおり
      0.35 秒で、速くなるのは実績が積み上がってから。
    - 制限シグナル（403/429・会員ゲート・セッション切れ）を
      受けたら interval を倍にして即座に減速する。通常の
      失敗でも少し広げる。
    - 制限シグナルが restriction_lock_threshold 回に達したら
      その実行の間は減速を固定する（interval を
      restriction_lock_floor 未満にしない）。制限を受け続ける
      状態で加速側に倒れないための安全弁。
    間隔の変更はすべてログに残す。"""

    def __init__(self, interval: float, *,
                 min_interval: float = 0.15,
                 max_interval: float = 1.4,
                 success_window: int = 40,
                 decrease_factor: float = 0.9,
                 failure_factor: float = 1.25,
                 restriction_factor: float = 2.0,
                 restriction_lock_threshold: int = 6,
                 restriction_lock_floor: float = 1.0):
        self.interval = interval
        self.min_interval = min_interval
        self.max_interval = max_interval
        self.success_window = success_window
        self.decrease_factor = decrease_factor
        self.failure_factor = failure_factor
        self.restriction_factor = restriction_factor
        self.restriction_lock_threshold = restriction_lock_threshold
        self.restriction_lock_floor = restriction_lock_floor
        self._lock = threading.Lock()
        self._next = 0.0
        self._streak = 0
        self._restrictions = 0
        self._locked = False

    def acquire(self) -> None:
        if self.interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            wait = max(0.0, self._next - now)
            self._next = max(now, self._next) + self.interval
        if wait:
            time.sleep(wait)

    def _set_interval(self, new_interval: float, reason: str) -> None:
        """interval の変更（呼び出し側でロック取得済み）。
        実際に変わったときだけログに残す。"""
        new_interval = max(self.min_interval,
                           min(self.max_interval, new_interval))
        if self._locked:
            new_interval = max(new_interval,
                               self.restriction_lock_floor)
        if abs(new_interval - self.interval) > 1e-9:
            log(f"rate limiter: interval "
                f"{self.interval:.2f}s -> {new_interval:.2f}s "
                f"({reason})")
            self.interval = new_interval

    def report_success(self) -> None:
        """取得成功の報告。成功が続く間だけ少しずつ加速する。"""
        with self._lock:
            self._streak += 1
            if self._streak >= self.success_window:
                self._streak = 0
                if not self._locked:
                    self._set_interval(
                        self.interval * self.decrease_factor,
                        f"success streak {self.success_window}")

    def report_failure(self, *, restriction: bool = False) -> None:
        """取得失敗の報告。制限シグナルでは強く減速する。"""
        with self._lock:
            self._streak = 0
            if restriction:
                self._restrictions += 1
                self._set_interval(
                    self.interval * self.restriction_factor,
                    f"restriction signal x{self._restrictions}")
                if (not self._locked
                        and self._restrictions
                        >= self.restriction_lock_threshold):
                    self._locked = True
                    self._set_interval(
                        max(self.interval,
                            self.restriction_lock_floor),
                        "restriction lock for this run")
            else:
                self._set_interval(
                    self.interval * self.failure_factor,
                    "fetch failure")


# ディスクキャッシュのうち、結果由来のものは「いつの対象日
# 向けに取ったか（as_of）」で鮮度を判定する。血統・基本情報・
# 母の産駒一覧は構造情報として鮮度を問わない。
_DISK_STATIC_KINDS = ("ped", "horse", "mare")

# 過去走（result-runs）キャッシュの形式バージョン。パーサが
# 新しい項目を取り込むようになったら上げる。古い形式のまま
# as_of だけ新しいキャッシュを「鮮度あり」として使い続ける
# と、新項目が永久に欠けたままになる（2026-12-27分：着差・
# 通過を取り込む修正 c34ce128b0 より前に作られたキャッシュ
# が対象日向けとして残り、地方の過去走で着差・通過が約1割
# しか入らなかった事故）。
RESULT_RUNS_FORMAT_VERSION = 2


class HorseDiskCache:
    """馬単位ページ（db.netkeiba）の永続キャッシュ。

    置き場は <out-root>/_horse_cache/<種別>-<馬ID>.json。
    ワークフローのコミット対象（git add rewrite/data/
    nk_forward）の内側なので、日を跨いで自動で残る。
    取得済みの馬は再取得しない（実走#2で19分/3レースの
    主因だった逐次取得への対策）。
    """

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def _path(self, kind: str, hid: str) -> Path:
        return self.root / f"{kind}-{hid}.json"

    def get(self, kind: str, hid: str):
        path = self._path(kind, hid)
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return None

    def put(self, kind: str, hid: str, as_of: str,
            value) -> None:
        payload = {
            "kind": kind, "horse_id": hid, "as_of": as_of,
            "value": value}
        if kind == "result-runs":
            payload["runs_format"] = RESULT_RUNS_FORMAT_VERSION
        _atomic_write(self._path(kind, hid), payload)


# db ページのサーキットブレーカーが開く失敗件数（成功ゼロ
# のまま数える）。通常時の db は数百件規模で成功が混ざる
# ため、成功が1件でもあれば開かない。
DB_BREAKER_FAILURE_THRESHOLD = 20


class DayCollector:
    def __init__(self, session, date: str, out_root: Path,
                 delay: float, materials: tuple[str, ...],
                 cache_dir: Path | None = None,
                 workers: int = 1):
        self.session = session
        self.date = date
        self.out_root = out_root
        self.delay = delay
        self.materials = materials
        self.disk_cache = HorseDiskCache(cache_dir) \
            if cache_dir is not None else None
        self.workers = max(1, workers)
        self.rate_limiter = RateLimiter(0.35)
        self.cache_stats = {"disk_hit": 0, "disk_store": 0}
        self.day_dir = out_root / date
        # circuit -> material -> {race_id: entry}
        self.store: dict[str, dict[str, dict]] = {
            c: {m: {} for m in
                ("entries", "speed", "newspaper", "pace",
                 "course", "odds", "judgements", "comments",
                 "analysis")}
            for c in ("jra", "nar")}
        self.course_cache: dict[tuple, dict] = {}
        self._results_index_cache: dict | None = None
        self.failures: list[dict] = []
        # 「データ自体が存在しない」材料の記録（失敗とは別枠。
        # collection-status.json の notApplicable に残す）。
        self.not_applicable: list[dict] = []
        # 新馬戦と判定したレース（race_id -> 出馬表タイトル）。
        # 新馬戦は全馬が未出走で、過去走・スピード指数・
        # AplFreqSum の各馬評価は存在しない（レース条件による
        # 明示的な根拠は出馬表タイトル。collect_race で記録）。
        self.debut_race_titles: dict[str, str] = {}
        self.premium_data_races: dict[str, set[str]] = {
            "jra": set(), "nar": set()}
        # 新聞APIにおける CP予想 の掲載状態（race_id ->
        # {"listed": bool, "marks": int}）。CP が印を出して
        # いないレースをゲートの CP列チェックで落とさない
        # ための記録（collection-status.json に残す）。
        self.newspaper_cp: dict[str, dict] = {}
        self.targets: list[dict] = []
        self.venue_of_race: dict[str, tuple[str, str]] = {}
        # 馬単位の材料（血統・過去走）の状態。ラン内でキャッシュ
        # し、レースを跨いでも同じ馬・同じ母を再取得しない。
        self.horse_ids: dict[str, dict] = {}   # race_id -> {馬番: id}
        self.db_cache: dict[tuple, object] = {}  # (kind, id) -> parse結果/None
        self.db_failed: set = set()            # (kind, id) 取得失敗
        self.profiles: dict[str, dict] = {}    # horse_id -> profile
        self.profile_missing: dict[str, list] = {}
        self.profile_circuit: dict[str, str] = {}
        self.details_done: dict[str, dict] = {}  # aq_id -> 件数記録
        # db ページのサーキットブレーカー（2026-12-22）。成功
        # ゼロのまま失敗が DB_BREAKER_FAILURE_THRESHOLD 件に
        # 達したら、その実行の残りは db 取得を打ち切る。db 側
        # が出口IPを恒常的に弾く状態では、失敗2回試行＋最大
        # 間隔のペーシングで1レース約200秒を燃やし続け、75分
        # の上限で後ろの会場が丸ごと欠けた（2026-12-22朝）。
        # 失敗分は従来どおり None で記録され次回取り直せる
        # ので、印への影響はない。
        self._db_ok = 0            # この実行で取得できた件数
        self._db_failed_jobs = 0   # この実行で失敗した件数
        self._db_last_error: str | None = None
        self._db_breaker_open = False
        self._db_state_lock = threading.Lock()

    # -- 失敗の名前つき記録 --------------------------------------
    def fail(self, circuit: str, race_id: str, aq_id: str,
             material: str, reason: str) -> None:
        item = {"date": self.date, "circuit": circuit,
                "raceId": race_id, "arvexqRaceId": aq_id,
                "material": material, "reason": reason,
                "source": "netkeiba_direct_collect"}
        self.failures.append(item)
        log(f"FAIL {aq_id} {material}: {reason}")

    def mark_not_applicable(self, circuit: str, race_id: str,
                            aq_id: str, material: str,
                            reason: str) -> None:
        """「取得に失敗した」のではなく「データ自体が存在
        しない」材料の記録。失敗とは別枠に残し、ゲートでも
        欠けとして数えない。"""
        item = {"date": self.date, "circuit": circuit,
                "raceId": race_id, "arvexqRaceId": aq_id,
                "material": material, "reason": reason,
                "source": "netkeiba_direct_collect"}
        self.not_applicable.append(item)
        log(f"NOT-APPLICABLE {aq_id} {material}: {reason}")

    def get(self, url: str, **kw) -> str:
        if self.delay:
            time.sleep(self.delay)
        return fetch(self.session, url, **kw)

    def get_full(self, url: str, **kw) -> tuple[str, str]:
        """get の最終URLつき版（転送の切り分け用）。"""
        if self.delay:
            time.sleep(self.delay)
        return fetch_full(self.session, url, **kw)

    def get_raw(self, url: str, *, referer: str | None = None,
                headers: dict | None = None):
        """ステータスを握りつぶさない取得（API の切り分け用）。

        戻り値は (HTTPステータス|None, 本文, 最終URL)。
        短い本文・非200でも例外にせず、そのまま返して呼び出し
        側が試行メモに残せるようにする。通信エラーは
        ステータス None で返す。"""
        if self.delay:
            time.sleep(self.delay)
        req_headers = dict(headers) if headers else {}
        if referer:
            req_headers.setdefault("Referer", referer)
        try:
            resp = self.session.get(url, timeout=30,
                                    headers=req_headers or None)
            access_failure = _access_failure(
                self.session, resp.url, resp.status_code, resp.text or "")
            if access_failure:
                log(f"ACCESS FAILURE {access_failure}: {url}")
            return resp.status_code, resp.text or "", resp.url
        except requests.RequestException as exc:
            return None, "", f"{url} ({type(exc).__name__})"

    def post_json(self, url: str, data: dict, **kw) -> tuple[dict, str]:
        if self.delay:
            time.sleep(self.delay)
        return post_json(self.session, url, data, **kw)

    def _api_payload(self, base_paths, endpoint, race_id, *,
                     referer=None):
        """新聞 API（JSONP）を候補経路の順に試す。

        応答は input=UTF-8&output=jsonp を付けたときだけ
        JSONP で返る。付けないと PHP の var_export ダンプ
        （array ( 'status' => ...）が返ってパースできない
        （実走#3 で全レース empty payload になった原因は
        ログイン状態ではなくこのパラメータ欠落だった。
        パラメータの形は新聞ページの JS バンドルの実呼び
        出しで確定）。候補は「正のパス＋callback＋Referer →
        正のパス＋Referer（callback なし）→ 入れ替えた
        パス＋callback＋Referer → 正のパス＋callback
        （Referer なし）」の順で、最初にパースできたものを
        返す。戻り値は (payload|None, 試行メモのリスト)。
        メモには経路の形・HTTP ステータス・バイト数・本文
        先頭を残す（認証情報・Cookie は含まない）。次回
        実走で経路を確定するための切り分け材料。
        """
        notes: list[str] = []
        bases = list(base_paths)
        attempts = []
        if bases:
            attempts.append((bases[0], True, referer,
                             "primary+cb+ref"))
            attempts.append((bases[0], False, referer,
                             "primary+ref"))
        if len(bases) > 1:
            attempts.append((bases[1], True, referer,
                             "swapped+cb+ref"))
        if bases:
            attempts.append((bases[0], True, None, "primary+cb"))
        seen: set = set()
        for base, with_cb, ref, form in attempts:
            url = (f"{base}{endpoint}?race_id={race_id}"
                   "&input=UTF-8&output=jsonp")
            if with_cb:
                url += "&callback=arvexqcb"
            key = (url, ref is not None)
            if key in seen:
                continue
            seen.add(key)
            status, text, _final = self.get_raw(url, referer=ref)
            payload = parse_jsonp(text) if text else None
            form_label = base.rstrip("/").rsplit("/", 1)[-1]
            note = (f"{form}({form_label}/): HTTP {status} "
                    f"{len(text)}B")
            head = clean_text(text)[:50] if text else ""
            if head:
                note += f" head={head!r}"
            if text.lstrip().startswith("array ("):
                note += " [var_export形式]"
            notes.append(note)
            if payload:
                return payload, notes
        return None, notes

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
        # Obihiro banei is explicitly out of scope for ARVEXQ.
        # Exclude it at the collector boundary, before any horse pages,
        # materials, targets, or persisted records are created.
        if str(track).strip().startswith("帯広"):
            log(f"SKIP_BANEI {race_id}: {track}")
            return
        aq_id = f"{circuit}-{self.date}-{track}-{race_no:02d}"
        self.venue_of_race[race_id] = (circuit, track)
        # 馬ID（血統・過去走・各馬評価の入口）。保存形式の
        # race-entries には含めず、ラン内だけに保持する。
        self.horse_ids[race_id] = parse_horse_ids(html)
        self.store[circuit]["entries"][race_id] = {"horses": roster}
        self.targets.append({
            "netkeiba_race_id": race_id, "arvexq_race_id": aq_id,
            "track": track, "race_no": race_no,
            "surface": meta.get("surface"),
            "distance": meta.get("distance"),
            "note": "netkeiba_direct_collect"})
        log(f"{aq_id} ({race_id}): entries {len(roster)} horses")
        # 新馬戦の判定（出馬表タイトルが根拠）。新馬戦では
        # 全馬が未出走のため、過去走から作られる材料
        # （スピード指数・各馬評価）は存在しない。後の
        # フェーズが「存在しない」と「取得失敗」を区別する
        # ために、ここでタイトルを記録しておく。
        head = parse_race_head(html)
        race_title = (head or {}).get("title") or ""
        if "新馬" in race_title:
            self.debut_race_titles[race_id] = race_title
            log(f"{aq_id}: debut race (title: {race_title})")

        phases = [
            ("speed", lambda: self._collect_speed(race_id, circuit, aq_id)),
            ("newspaper", lambda: self._collect_newspaper(
                race_id, circuit, aq_id, html, roster)),
            ("pace", lambda: self._collect_pace(
                race_id, circuit, aq_id, roster, html)),
            ("course", lambda: self._collect_course(
                race_id, circuit, aq_id, track, meta)),
            ("odds", lambda: self._collect_odds(
                race_id, circuit, aq_id, html)),
            ("judgements", lambda: self._collect_judgements(
                race_id, aq_id)),
            ("comments", lambda: self._collect_comments(
                race_id, aq_id, roster)),
            ("analysis", lambda: self._collect_analysis(
                race_id, circuit, aq_id, roster)),
            ("horse-pages", lambda: self._collect_horse_pages(
                race_id, circuit, aq_id, roster, meta, html)),
        ]
        enabled = set(self.materials)
        for phase, action in phases:
            if phase == "judgements" or phase == "comments":
                if circuit != "jra" or phase not in enabled:
                    continue
            elif phase == "horse-pages":
                if not ({"details", "profiles"} & enabled):
                    continue
            elif phase not in enabled:
                continue
            phase_started = time.monotonic()
            log(f"PHASE START {aq_id}: {phase}")
            action()
            log(f"PHASE END {aq_id}: {phase} "
                f"{time.monotonic() - phase_started:.1f}s")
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
            if _speed_page_is_teaser(html):
                raise CollectError(
                    "PREMIUM_ACCESS_DENIED: speed page is the "
                    "free preview (続きはプレミアムサービス)")
            describe_page(html, f"speed {race_id}")
            main = _speed_table_parse(html, want_recent5=False)
            if main is None:
                html = self.get(url)
                main = _speed_table_parse(html, want_recent5=False)
            if main is None:
                raise CollectError("speed parse empty")
            self.premium_data_races[circuit].add(race_id)
            log(f"PREMIUM_DATA_ACCESS_OK circuit={circuit} "
                f"race_id={race_id} horse_rows={len(main)}")
            # 近5走：切替先は mode=past（実ページで確定：
            # PC/SP とも「近5走」リンクが
            # ?race_id=…&type=shutuba&mode=past を指す）。
            # 同じページ内に Past 表が同居していないか →
            # ページ内の切替リンク → 明示候補URL の順に試す。
            # 実走#1・#2の失敗は URL でなくパーサ側（2段見出し
            # 未対応）が主因で、parse_speed_recent5 で対応済み。
            recent5 = parse_speed_recent5(html)
            past_summary = parse_speed_past_summary(html) \
                if recent5 is not None else None
            if recent5 is None:
                from urllib.parse import urljoin
                candidates: list[str] = []
                link = discover_view_url(html, "近5走", "5走") \
                    or discover_link(html, "近5走", "5走")
                if link:
                    candidates.append(urljoin(url, link))
                pc = PC_HOST[circuit]
                if circuit == "jra":
                    candidates.append(
                        f"https://{sp}/?pid=speed&race_id={race_id}"
                        "&type=shutuba&mode=past")
                candidates.append(
                    f"https://{pc}/race/speed.html?race_id={race_id}"
                    "&type=shutuba&mode=past")
                candidates.append(
                    f"https://{sp}/race/speed.html?race_id={race_id}"
                    "&type=shutuba&mode=past")
                tried: set = set()
                for r5_url in candidates:
                    if r5_url in tried or r5_url == url:
                        continue
                    tried.add(r5_url)
                    try:
                        r5_html = self.get(r5_url)
                    except CollectError:
                        continue
                    recent5 = parse_speed_recent5(r5_html)
                    if recent5 is not None:
                        past_summary = parse_speed_past_summary(
                            r5_html)
                        break
            for number, entry in main.items():
                entry["nk_recent5"] = (recent5 or {}).get(number)
                # 要約列の補完：主表で読めなかった列は Past 表の
                # 過去1年最高／5走平均で埋める（どちらも本番
                # ブラウザ収集と同じ出所）。nk_recent は近5走の
                # 直近3走が本番の定義（実値照合済み）。
                summary = (past_summary or {}).get(number) or {}
                if entry.get("nk_best") is None:
                    entry["nk_best"] = summary.get("nk_best")
                if entry.get("nk_avg5") is None:
                    entry["nk_avg5"] = summary.get("nk_avg5")
                if entry.get("nk_best_src") is None:
                    entry["nk_best_src"] = summary.get(
                        "nk_best_src")
                r5 = entry.get("nk_recent5")
                if r5 and all(v is None
                              for v in entry.get("nk_recent")
                              or []):
                    entry["nk_recent"] = list(r5[2:5])
            if recent5 is None:
                self.fail(circuit, race_id, aq_id, "speed-recent5",
                          "近5走ビューが取得できなかった "
                          f"[{facts_str(page_facts(html))}]")
            self.store[circuit]["speed"][race_id] = {"horses": main}
        except CollectError as exc:
            debut_title = self.debut_race_titles.get(race_id)
            if debut_title and str(exc) == "speed parse empty":
                # 新馬戦では全馬が未出走で、過去走から算出
                # されるスピード指数は存在しない（出馬表
                # タイトルが根拠）。表が読めないのは失敗では
                # なく「存在しない」として記録する。
                self.mark_not_applicable(
                    circuit, race_id, aq_id, "speed",
                    f"新馬戦（出馬表タイトル「{debut_title}」）"
                    "のためスピード指数は存在しない")
            else:
                self.fail(circuit, race_id, aq_id, "speed",
                          str(exc))

    def _collect_newspaper(self, race_id, circuit, aq_id,
                           shutuba_html, roster):
        pc = PC_HOST[circuit]
        sp = SP_HOST[circuit]
        errors: list[str] = []
        # 1) API 経路（印の正）：PC 新聞ビューの印表は JS 描画で
        # 素の HTML に印が無いため、ページが裏で呼ぶ JSONP API
        # から取る。置き場は中央と地方で違う（実測で確定）。
        # 応答形式は input=UTF-8&output=jsonp の有無で決まる
        # （_api_payload のコメント参照）。失敗時は試行メモ
        # （経路の形・ステータス・本文先頭）を理由に残す。
        if circuit == "jra":
            api_bases = [f"https://{pc}/api/", f"https://{pc}/yoso/"]
        else:
            api_bases = [f"https://{pc}/yoso/", f"https://{pc}/api/"]
        news_referer = (f"https://{pc}/race/newspaper.html"
                        f"?race_id={race_id}")
        api_columns: list[str] = []
        api_marks: dict = {}
        payload, notes = self._api_payload(
            api_bases, "api_get_pro_yoso_list_v2.html", race_id,
            referer=news_referer)
        if payload:
            api_columns, api_marks = parse_pro_yoso_list(
                payload, roster)
        else:
            errors.append("pro list api: " + " / ".join(notes))
        honshi: dict = {}
        payload, notes = self._api_payload(
            api_bases, "api_get_yoso_data.html", race_id,
            referer=news_referer)
        if payload:
            honshi = parse_yoso_data(payload)
        else:
            errors.append("yoso data api: " + " / ".join(notes))
        columns, marks = choose_newspaper_marks(
            api_columns, api_marks, honshi)
        # CP予想の掲載状態を記録する：API の一覧に CP予想 が
        # 列としてあるのに印が0件なら「CPが印を出していない
        # レース」であって収集の欠けではない（本番ブラウザ
        # 収集でも CP 列自体が無いレースがある）。ゲートは
        # この記録を見て CP列チェックをスキップする。
        self.newspaper_cp[race_id] = {
            "listed": "CP予想" in api_columns,
            "marks": len(api_marks.get("CP予想") or {})}
        # 2) HTML 経路：調教（短評＋評価）は新聞ページ内の
        # 調教表が正。旧パーサ（サーバー描画の印表用）は
        # API で取れなかった列の補完として残す。
        candidates = [
            f"https://{pc}/race/newspaper.html?race_id={race_id}",
            f"https://{pc}/race/newspaper.html?race_id={race_id}"
            "&rf=shutuba_submenu",
            f"https://{sp}/race/newspaper.html?race_id={race_id}",
        ]
        link = discover_link(shutuba_html, "新聞")
        if link:
            from urllib.parse import urljoin
            candidates.append(urljoin(candidates[0], link))
        chokyo: dict = {}
        oikiri_rows: dict = {}
        legacy = None
        seen: set = set()
        for url in candidates:
            if url in seen:
                continue
            seen.add(url)
            try:
                html = self.get(url)
            except CollectError as exc:
                errors.append(f"{url} -> {exc}")
                continue
            if not chokyo:
                chokyo = parse_oikiri(html)
            if not oikiri_rows:
                oikiri_rows = _oikiri_rows(html)
            if legacy is None:
                try:
                    legacy = parse_newspaper(html)
                except Exception:  # noqa: BLE001 - 補完経路
                    legacy = None
            if chokyo and legacy:
                break
        if not marks and not legacy:
            self.fail(circuit, race_id, aq_id, "newspaper",
                      " | ".join(errors)[:600] or "no marks found")
            return
        legacy_horses = (legacy or {}).get("horses") or {}
        if legacy:
            for name in (legacy.get("columns") or []):
                if name not in columns:
                    columns.append(name)
            for number, entry in legacy_horses.items():
                for name, glyph in (entry.get("marks")
                                    or {}).items():
                    marks.setdefault(name, {}) \
                        .setdefault(number, glyph)
        horses: dict = {}
        for number in roster:
            per_marks = {}
            for name in columns:
                glyph = (marks.get(name) or {}).get(number)
                if glyph:
                    per_marks[name] = glyph
            leg = legacy_horses.get(number) or {}
            horses[number] = {
                "name": (roster.get(number) or {}).get("name")
                or leg.get("name"),
                "marks": per_marks,
                "chokyo": chokyo.get(number) or leg.get("chokyo"),
                "rating": leg.get("rating"),
            }
            if oikiri_rows.get(number):
                # 追い切り表の生行（2026-12-09: 調教タイムを材料に足す
                # 検証用。同じ新聞ページから取るので追加の取得なし）
                horses[number]["oikiri"] = oikiri_rows[number]
        self.store[circuit]["newspaper"][race_id] = {
            "columns": columns, "horses": horses}

    # 2026-12-10 (material coverage survey): the straight-stretch
    # rating (3 = 大きく伸びる / 2 = 伸びる / 1 = 少し伸びる) that the
    # old browser collection carried has never been parsed here —
    # parse_pace leaves "stretch" None — and its markup is behind the
    # premium login, so it cannot be read from outside.  For the
    # first STRETCH_PROBE_RACES races of each circuit per run, a raw
    # excerpt of the page around the first 伸び is saved in the race's
    # pace entry ("_stretch_probe", private store only) so the parser
    # can be written against the real markup.  Remove once parsed.
    STRETCH_PROBE_RACES = 2
    STRETCH_PROBE_CHARS = 2500

    def _stretch_probe(self, circuit, url, html):
        done = getattr(self, "_stretch_probe_done", None)
        if done is None:
            done = self._stretch_probe_done = {}
        if done.get(circuit, 0) >= self.STRETCH_PROBE_RACES * 3:
            return None
        at = html.find("伸び")
        if at < 0:
            return None
        done[circuit] = done.get(circuit, 0) + 1
        half = self.STRETCH_PROBE_CHARS // 2
        return {"url": url, "count": html.count("伸び"),
                "html": html[max(0, at - half):at + half]}

    def _collect_pace(self, race_id, circuit, aq_id, roster,
                      shutuba_html):
        template = os.environ.get("NK_PACE_URL_TEMPLATE")
        pc = PC_HOST[circuit]
        sp = SP_HOST[circuit]
        candidates = []
        if template:
            candidates.append(template.format(host=pc, rid=race_id))
        # 展開予想の実在ページは新聞ビュー（newspaper.html）の中
        # （2026-11-30 に実ページで確認：AI展開予測／レース展開
        # 予想の節にペースと位置取り図がある）。専用URLの候補
        # （pace.html 等）は実在せず 404 だったため後ろに回す。
        candidates.append(
            f"https://{pc}/race/newspaper.html?race_id={race_id}")
        candidates.append(
            f"https://{sp}/race/newspaper.html?race_id={race_id}")
        candidates += [t.format(host=pc, rid=race_id)
                       for t in PACE_URL_CANDIDATES]
        link = discover_link(shutuba_html, "展開")
        if link:
            from urllib.parse import urljoin
            candidates.append(urljoin(
                f"https://{pc}/race/shutuba.html?race_id={race_id}",
                link))
        last_error = "no candidate produced positions"
        best = None
        best_phases = -1
        best_score = (-1, -1, -1)
        style_donor = None
        probes = []
        # 2026-12-10 (owner: "出走表の下にあるやろ"): the 出馬表 page
        # itself carries the race's 展開予想 at the bottom, and it is
        # already fetched for the roster, so it is tried first with no
        # extra request.  On 12/10 midday every newspaper candidate
        # came back without positions for 12/11 (47/47 pace failures).
        shutuba_url = f"https://{pc}/race/shutuba.html?race_id={race_id}"
        pages = ([(shutuba_url, shutuba_html)] if shutuba_html else []) \
            + [(u, None) for u in candidates]
        for url, prefetched in pages:
            try:
                html = prefetched if prefetched is not None \
                    else self.get(url)
                describe_page(html, f"pace {race_id}")
                probe = self._stretch_probe(circuit, url, html)
                if probe:
                    probes.append(probe)
                result = parse_pace(html, roster, circuit)
            except CollectError as exc:
                last_error = str(exc)
                continue
            if result:
                # 脚質・伸びは局面の揃い方とは別に、持っている
                # 候補から補う（例：地方PC新聞は脚質表を持つが
                # 局面はスタート後だけ、SP新聞は局面が揃う）。
                extra = result.get("horses_extra") or {}
                if style_donor is None and any(
                        (e or {}).get("style_class")
                        or (e or {}).get("stretch")
                        for e in extra.values()):
                    style_donor = result
            if result and result.get("positions_groups"):
                phases = len(result["positions_groups"])
                debug(f"pace {race_id}: phases="
                      f"{sorted(result['positions_groups'])} "
                      f"from {url}")
                # 2026-12-13: rank candidates by how many runners
                # the diagrams actually place, not by phase count
                # alone.  A 3-phase diagram that places only half
                # the field (阪神12R on 2026-12-13: pace_start /
                # pace_c3 coverage 0.5, issuance gate failed) used
                # to win over fuller candidates and, once a style
                # donor existed, stopped the search entirely.
                groups = result["positions_groups"]
                per_phase = []
                for phase_groups in groups.values():
                    placed = {n for g in phase_groups
                              if isinstance(g, list) for n in g}
                    per_phase.append(len(placed))
                roster_n = len(roster) if roster else 0
                score = (min(per_phase) if per_phase else 0,
                         sum(per_phase), phases)
                if best is None or score > best_score:
                    best, best_phases, best_score = result, phases, score
                if roster_n and per_phase and \
                        min(per_phase) >= roster_n and \
                        style_donor is not None:
                    break
                # 局面が欠ける候補（例：地方PC新聞は静的図の
                # スタート後しか持たない）で打ち切らず、残りの
                # 候補（SP新聞等）で完全な局面を探す。
                continue
            if result:
                last_error = "pace page parsed but no positions"
        if best is not None:
            if style_donor is not None and style_donor is not best:
                donor_extra = style_donor.get("horses_extra") \
                    or {}
                for number, entry in (
                        best.get("horses_extra") or {}).items():
                    donor = donor_extra.get(number) or {}
                    if not entry.get("style_class") \
                            and donor.get("style_class"):
                        entry["style_class"] = donor[
                            "style_class"]
                    if entry.get("stretch") is None \
                            and donor.get("stretch") is not None:
                        entry["stretch"] = donor["stretch"]
            if probes:
                best = dict(best)
                best["_stretch_probe"] = probes
            self.store[circuit]["pace"][race_id] = best
            return
        self.fail(circuit, race_id, aq_id, "pace", last_error)

    def _collect_course(self, race_id, circuit, aq_id, track, meta):
        surface = meta.get("surface")
        distance = meta.get("distance")
        # The persons tables (得意な騎手 / 得意な調教師) list THIS
        # race's runners — each row ends with the horse name the
        # materials builder joins on — so a table cached from
        # another race on the same course matched only the horses
        # the two races shared (course_trainer about 50%,
        # 2026-12-10 survey).  Cache per race.
        cache_key = (circuit, race_id)
        if cache_key in self.course_cache:
            sections, period, descriptor = self.course_cache[
                cache_key]
        else:
            pc = PC_HOST[circuit]
            base = (f"https://{pc}/race/data_list.html"
                    f"?race_id={race_id}&mode=courseanalysis")
            try:
                html = self.get(base)
                describe_tables(html, f"course {race_id}")
                period = parse_aggregation_period(html)
                descriptor = parse_course_descriptor(html, track)
                tabs = discover_course_tabs(html, race_id)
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
            self.course_cache[cache_key] = (sections, period,
                                            descriptor)
        entry = {"arvexq_race_id": aq_id,
                 # コース表記はページ自身の表記（例：東京芝1400m）
                 # を正とする。レース一覧側のメタ（馬場・距離）が
                 # 欠けると「東京」だけになり、ビルダー側の
                 # コース照合（種牡馬成績など）が外れる。
                 "コース": (descriptor
                            or (f"{track}{surface or ''}"
                                f"{distance or ''}m"
                                if distance else track))}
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
            roster = ((self.store["jra"].get("entries") or {})
                      .get(race_id) or {}).get("horses") or {}
            if roster and len(values) * 2 < len(roster):
                # 一部の馬だけの値は、レース内の順位にすると歪む
                # （1〜3番だけが「調子の良い馬」になる）ので保存しない。
                raise CollectError(
                    f"調子偏差値が{len(values)}/{len(roster)}頭しか"
                    "表示されない（会員表示になっていない可能性）")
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

    # -- 各馬評価（race_api AplFreqSum） -------------------------
    def _analysis_api_payload(self, race_id, circuit):
        host = SP_HOST[circuit]
        url = f"https://{host}/race_api/"
        referer = (f"https://{host}/modal/horse.html"
                   f"?race_id={race_id}&tab=2")
        payload, _final = self.post_json(
            url,
            {
                "input": "UTF-8",
                "output": "json",
                "class": "AplFreqSum",
                "method": "get",
                "compress": "0",
                "race_id": race_id,
            },
            referer=referer,
            headers={"Origin": f"https://{host}"})
        if payload.get("status") != "OK":
            reason = clean_text(str(payload.get("reason") or ""))[:120]
            detail = f": {reason}" if reason else ""
            raise CollectError(
                f"AplFreqSum API status={payload.get('status')!r}{detail}")
        key = f"nkrace_freq_sum::{race_id}"
        data = payload.get("data")
        if not isinstance(data, dict):
            raise CollectError("AplFreqSum API response has no data object")
        root = data.get(key)
        if not isinstance(root, dict):
            # 2026-12-12: 毎日3〜5の通常レース（チャンピオンズC・中日新聞杯・
            # 2勝クラス等）がこの形で落ちていた。キーの書式違い（接頭辞なし・
            # 別名）に備えて race_id を含むキー、または freq_horse を持つ
            # 唯一の値を探す。見つからなければ従来どおり失敗。
            cands = [v for k, v in data.items()
                     if isinstance(v, dict) and str(race_id) in str(k)]
            if not cands:
                cands = [v for v in data.values()
                         if isinstance(v, dict) and "freq_horse" in v]
            if len(cands) == 1:
                root = cands[0]
            else:
                keys = ",".join(list(map(str, data.keys()))[:5])
                raise CollectError(
                    f"AplFreqSum API has no race data for {race_id}"
                    f" (keys: {keys or 'none'})")
        return root

    @staticmethod
    def _enrich_roster_persons(roster, horses):
        """Fill absent shutuba jockey/trainer fields from AplFreqSum."""
        for number, horse in horses.items():
            runner = roster.get(str(number))
            api = horse.get("api") if isinstance(horse, dict) else None
            if not isinstance(runner, dict) or not isinstance(api, dict):
                continue
            for role, key, name_key, id_key in (
                    ("jockey", "freq_jockey", "jockey_name",
                     "jockey_id"),
                    ("trainer", "freq_trainer", "trainer_name",
                     "trainer_id")):
                person = api.get(key)
                if not isinstance(person, dict):
                    continue
                name = clean_text(str(person.get(name_key) or ""))
                if name and not runner.get(role):
                    runner[role] = name
                    runner[f"{role}_source"] = (
                        "netkeiba race_api AplFreqSum")
                person_id = str(person.get(id_key) or "").strip()
                if person_id:
                    runner[f"{role}_id"] = person_id

    def _collect_analysis(self, race_id, circuit, aq_id, roster):
        try:
            try:
                root = self._analysis_api_payload(race_id, circuit)
            except CollectError as first:
                # 一時的な空応答に備えて1回だけ取り直す（2026-12-12）
                if "no race data" not in str(first):
                    raise
                time.sleep(max(self.delay or 0, 5))
                root = self._analysis_api_payload(race_id, circuit)
            horses, absent, missing = parse_horse_analysis_api(
                root, roster,
                self.horse_ids.get(race_id, {}))
        except CollectError as exc:
            debut_title = self.debut_race_titles.get(race_id)
            if debut_title:
                # 新馬戦では全馬が未出走で、AplFreqSum の
                # 各馬評価は存在しない（出馬表タイトルが
                # 根拠）。全馬を「評価なし（初出走）」として
                # 通常の absent と同じ形で保存し、失敗では
                # なく「存在しない」として記録する。
                absent = {
                    str(number): (
                        f"新馬戦（出馬表タイトル"
                        f"「{debut_title}」）のため評価行なし"
                        "（初出走）")
                    for number in roster}
                self.store[circuit]["analysis"][race_id] = {
                    "source": "netkeiba race_api AplFreqSum",
                    "horses": {}, "analysis_absent": absent}
                self.mark_not_applicable(
                    circuit, race_id, aq_id, "analysis",
                    f"新馬戦（出馬表タイトル「{debut_title}」）"
                    f"のため各馬評価は存在しない: {exc}")
                return
            self.fail(circuit, race_id, aq_id, "analysis", str(exc))
            return

        self._enrich_roster_persons(roster, horses)
        saved = {
            "source": "netkeiba race_api AplFreqSum",
            "horses": horses,
        }
        if absent:
            saved["analysis_absent"] = absent
        self.store[circuit]["analysis"][race_id] = saved
        if missing:
            self.fail(circuit, race_id, aq_id, "analysis",
                      "AplFreqSumに評価スコアがない馬番: "
                      + ",".join(missing))

    # -- db.netkeiba（血統・過去走） ------------------------------
    def _disk_fresh(self, kind: str, entry) -> bool:
        """ディスクキャッシュの鮮度：構造情報は常時可。
        結果由来は、対象日以降の取得分（as_of >= 対象日）
        だけを使う（それより古い分は、その間の出走が
        欠けるため取り直す）。"""
        if kind in _DISK_STATIC_KINDS:
            return True
        if kind == "result-runs" \
                and (entry or {}).get("runs_format", 1) \
                < RESULT_RUNS_FORMAT_VERSION:
            # パーサが着差・通過を取り込む前の形式のキャッシュは、
            # as_of が対象日以降でも使い回さない（取り直す）。
            return False
        as_of = (entry or {}).get("as_of") or ""
        return as_of >= self.date

    def _cached_db(self, key):
        """(あれば True, 値) をメモリ→ディスクの順で探す。"""
        if key in self.db_cache:
            return True, self.db_cache[key]
        if self.disk_cache is not None:
            entry = self.disk_cache.get(key[0], key[1])
            if entry is not None \
                    and self._disk_fresh(key[0], entry) \
                    and "value" in entry:
                self.db_cache[key] = entry["value"]
                self.cache_stats["disk_hit"] += 1
                return True, entry["value"]
        return False, None

    def _store_db(self, key, result) -> None:
        """取得結果をメモリとディスクへ（失敗 None は
        ディスクに残さない：次回取り直せるように）。"""
        self.db_cache[key] = result
        if result is None:
            self.db_failed.add(key)
        elif self.disk_cache is not None:
            self.disk_cache.put(key[0], key[1], self.date, result)
            self.cache_stats["disk_store"] += 1

    def _note_db_outcome(self, *, fetched: bool,
                         error: BaseException | None = None) -> None:
        """db ジョブ1件の成否を記録する（スレッド安全）。
        最後のエラー文は常に保持し、prefetch のログ行に
        出す（403 か 429 かの切り分け用）。ブレーカーを
        開くかどうかはバッチ境界の _maybe_open_db_breaker
        で判断する（バッチ後半で成功するジョブがある場合に
        先行する失敗だけで開かないため）。"""
        with self._db_state_lock:
            if error is not None:
                self._db_last_error = str(error)
            if fetched:
                self._db_ok += 1
            else:
                self._db_failed_jobs += 1

    def _maybe_open_db_breaker(self) -> None:
        """成功ゼロのまま失敗が閾値に達していたら、サー
        キットブレーカーを開いて1行ログに残す。"""
        with self._db_state_lock:
            if (self._db_breaker_open or self._db_ok > 0
                    or self._db_failed_jobs
                    < DB_BREAKER_FAILURE_THRESHOLD):
                return
            self._db_breaker_open = True
            failed = self._db_failed_jobs
            last_error = self._db_last_error
        log(f"db circuit breaker: open after {failed} db page "
            f"failures with 0 successes in this run; skipping "
            f"db fetches for the rest of this run "
            f"(last error: {last_error})")

    def _db_breaker_is_open(self) -> bool:
        with self._db_state_lock:
            return self._db_breaker_open

    def _get_db(self, kind: str, hid: str, parser, cache_kind=None):
        """db ページの取得＋パース（メモリ→ディスク→取得、
        失敗は1回だけ再取得）。戻り値はパース結果、失敗は
        None で db_failed に記録する。同じページを別の
        パーサで読む場合は cache_kind でキャッシュを分ける。
        サーキットブレーカーが開いている間は取得せず、
        失敗として記録だけして即座に None を返す。"""
        key = (cache_kind or kind, hid)
        found, value = self._cached_db(key)
        if found:
            return value
        if self._db_breaker_is_open():
            self._store_db(key, None)
            return None
        url = DB_URLS[kind].format(id=hid)
        result = None
        fetched = False
        last_error: CollectError | None = None
        for _attempt in range(2):
            try:
                html = self.get(url, min_bytes=100)
            except CollectError as exc:
                last_error = exc
                continue
            fetched = True
            result = parser(html)
            break
        self._note_db_outcome(fetched=fetched, error=last_error)
        self._maybe_open_db_breaker()
        self._store_db(key, result)
        return result

    def _clone_session(self) -> requests.Session:
        """並列取得用のセッション複製（Cookie と UA を引き継ぐ。
        共有状態の変更はメインスレッドだけが行う）。"""
        s = requests.Session()
        s.headers.update({"User-Agent": UA})
        try:
            s.cookies.update(self.session.cookies)
        except Exception:  # noqa: BLE001 - 複製失敗時は素のまま
            pass
        return s

    def _prefetch_db(self, jobs) -> None:
        """db ページ群を並列に先取りする。

        jobs は (kind, hid, parser, cache_kind) の列。取得と
        パースはワーカーで行い、キャッシュへの合流はメイン
        スレッドだけが行う（競合させない）。間隔制限つき。
        workers<=1 のときは何もしない（逐次経路に任せる）。
        """
        if self.workers <= 1:
            return
        pending: list = []
        seen: set = set()
        for kind, hid, parser, cache_kind in jobs:
            if not hid:
                continue
            key = (cache_kind or kind, hid)
            if key in seen:
                continue
            seen.add(key)
            found, _ = self._cached_db(key)
            if not found:
                pending.append((kind, hid, parser, cache_kind))
        if not pending:
            return
        if self._db_breaker_is_open():
            # 打ち切り中は取得せず、失敗として記録だけする
            # （次回取り直せる。従来の失敗記録と同じ形）。
            for kind, hid, _parser, cache_kind in pending:
                self._store_db((cache_kind or kind, hid), None)
            log(f"prefetch: skipped {len(pending)} db pages "
                f"(circuit breaker open, "
                f"last error: {self._db_last_error})")
            return

        local = threading.local()

        def run(job):
            kind, hid, parser, _ck = job
            if self._db_breaker_is_open():
                return job, None, False
            if not hasattr(local, "session"):
                local.session = self._clone_session()
            session = local.session
            url = DB_URLS[kind].format(id=hid)
            result = None
            fetched = False
            last_error: CollectError | None = None
            for _attempt in range(2):
                self.rate_limiter.acquire()
                try:
                    html = fetch(session, url, min_bytes=100)
                except CollectError as exc:
                    last_error = exc
                    continue
                fetched = True
                try:
                    result = parser(html)
                except Exception:  # noqa: BLE001 - 失敗として合流
                    result = None
                break
            # ペーシングの適応はジョブ単位の最終結果で判断する
            # （リトライ中の失敗では減速しない）。パース失敗は
            # 取得自体は成功しているので減速理由にしない。
            if fetched:
                self.rate_limiter.report_success()
            elif last_error is not None:
                self.rate_limiter.report_failure(
                    restriction=_is_restriction_error(last_error))
            self._note_db_outcome(fetched=fetched,
                                  error=last_error)
            return job, result, fetched

        done = 0
        batch_failed = 0
        with ThreadPoolExecutor(
                max_workers=self.workers) as pool:
            for job, result, fetched in pool.map(run, pending):
                kind, hid, _parser, cache_kind = job
                self._store_db((cache_kind or kind, hid), result)
                if result is not None:
                    done += 1
                if not fetched:
                    batch_failed += 1
        suffix = ""
        if batch_failed and self._db_last_error:
            # 失敗の実物をログに残す（従来は理由文が捨てられ、
            # 403 か 429 かが表に出なかった）。
            suffix = f", last_error: {self._db_last_error}"
        log(f"prefetch: {len(pending)} db pages "
            f"({done} ok, workers={self.workers}, "
            f"interval={self.rate_limiter.interval:.2f}s{suffix})")
        self._maybe_open_db_breaker()

    def _horse_runs(self, hid: str):
        """馬の全過去走（対象日より前、当日分は除く）。
        取得失敗は None、初出走（0走）は空リスト。"""
        runs = self._get_db("result", hid, parse_db_result_runs,
                            cache_kind="result-runs")
        if runs is None:
            return None
        return [r for r in runs if r["date"] < self.date]

    def _results_index(self):
        """結果レーンの保存済み結果の索引（遅延ロード）。

        置き場は out_root の同階層の nk_results（収集と結果が
        同じリポジトリで回る前提）。無い環境では空の索引に
        なり、結合は無効（過去走は db 由来の項目だけになる）。
        """
        if self._results_index_cache is None:
            self._results_index_cache = load_results_index(
                self.out_root.parent / "nk_results")
        return self._results_index_cache

    def _horse_profile(self, hid: str, name: str):
        """1頭分のプロフィール組立（ラン内キャッシュ）。
        取れなかったページ種別は self.profile_missing に残す
        （プロフィール本体の形式には混ぜない）。"""
        if hid in self.profiles:
            return self.profiles[hid]
        ped = self._get_db("ped", hid, parse_db_ped)
        prof = self._get_db("horse", hid, parse_db_prof)
        offspring = None
        sibling_data: dict = {}
        dam_id = (ped or {}).get("dam_id")
        if dam_id:
            offspring = self._get_db("mare", dam_id, parse_db_mare)
            if offspring:
                # 産駒全件を辿ると1頭あたり数十〜数百ページに
                # 膨張するため、血統の補助情報は最大12頭に制限。
                # 本馬の血統・全過去走は従来どおり全件取得する。
                for off in offspring[:12]:
                    sid = off.get("id")
                    if not sid or sid == hid:
                        continue
                    summary = self._get_db(
                        "result", sid, parse_db_results_summary,
                        cache_kind="result-summary")
                    sprof = self._get_db(
                        "horse", sid, parse_db_prof)
                    sibling_data[sid] = (summary, sprof)
        profile, missing = assemble_profile(
            hid, name, ped, prof, offspring, sibling_data)
        self.profiles[hid] = profile
        if missing:
            self.profile_missing[hid] = missing
        return profile

    def _collect_horse_pages(self, race_id, circuit, aq_id,
                             roster, meta, shutuba_html):
        """持ちタイム・対戦表の元データ（race-details）と
        血統（horse-profiles）を、レース単位で書き出す。"""
        ids = self.horse_ids.get(race_id, {})
        rich = parse_shutuba_rich(shutuba_html)
        head = parse_race_head(shutuba_html)
        # 馬ページの先取り（並列＋ディスクキャッシュ）。波は
        # 依存順：(1) 過去走・血統・基本、(2) 母の産駒一覧、
        # (3) 兄弟の成績要約・基本。以後の _get_db は
        # キャッシュから即返る。
        hids = [h for h in ids.values() if h]
        if hids:
            wave1: list = []
            for hid in hids:
                wave1.append(("result", hid,
                              parse_db_result_runs, "result-runs"))
                if "profiles" in self.materials:
                    wave1.append(("ped", hid, parse_db_ped, None))
                    wave1.append(("horse", hid, parse_db_prof,
                                  None))
            self._prefetch_db(wave1)
            if "profiles" in self.materials:
                dams: list[str] = []
                for hid in hids:
                    ped = self.db_cache.get(("ped", hid)) or {}
                    dam = ped.get("dam_id")
                    if dam and dam not in dams:
                        dams.append(dam)
                self._prefetch_db(
                    [("mare", dam, parse_db_mare, None)
                     for dam in dams])
                wave3: list = []
                for dam in dams:
                    offspring = self.db_cache.get(
                        ("mare", dam)) or []
                    # 兄弟情報の深掘りは最大12頭。全産駒を
                    # 取得してActionsを長時間占有するのを防ぐ。
                    for off in offspring[:12]:
                        sid = (off or {}).get("id")
                        if not sid:
                            continue
                        wave3.append(("result", sid,
                                      parse_db_results_summary,
                                      "result-summary"))
                        wave3.append(("horse", sid,
                                      parse_db_prof, None))
                self._prefetch_db(wave3)
        runners = []
        debut: list[str] = []
        details_missing: list[str] = []
        profiles_missing: list[str] = []
        total_horses = len(roster)
        for done_count, number in enumerate(
                sorted(roster, key=lambda n: int(n)), 1):
            if done_count % 6 == 0 or done_count == total_horses:
                log(f"{aq_id}: horse pages "
                    f"{done_count}/{total_horses}")
            info = roster[number]
            name = info.get("name")
            hid = ids.get(number)
            runs = None
            if hid:
                runs = self._horse_runs(hid)
                if "profiles" in self.materials:
                    self._horse_profile(hid, name)
                    self.profile_circuit[hid] = circuit
                    if self.profile_missing.get(hid):
                        profiles_missing.append(
                            f"{number}番{name}"
                            f"({','.join(self.profile_missing[hid])})")
            if runs:
                # 前半3F（結果レーンのラップ）と、db で欠けた
                # 着差・通過を結果表から結合する。
                enrich_runs_with_results(
                    runs, name, self._results_index())
            if runs is None:
                details_missing.append(f"{number}番{name}")
                runs = []
            elif not runs:
                debut.append(number)
            extra = rich.get(number) or {}
            runners.append({
                "horseNumber": int(number),
                "frameNumber": extra.get("frameNumber"),
                "name": name, "id": hid,
                "sex": extra.get("sex"), "age": extra.get("age"),
                "jockey": info.get("jockey"),
                "carriedWeight": extra.get("carriedWeight"),
                "trainer": info.get("trainer"),
                "recentRaces": runs[:5],
                "allPastRuns": runs,
            })
        if "details" in self.materials:
            circuit_ja = "中央" if circuit == "jra" else "地方"
            race_no = int(race_id[10:12])
            summary = {
                "race_id": aq_id, "id": aq_id, "date": self.date,
                "circuit": circuit_ja,
                "track": self.venue_of_race[race_id][1],
                "race_no": race_no, "raceNumber": race_no,
                "title": head.get("title"),
                "grade": head.get("grade"),
                "start_time": head.get("startTime"),
                "startTime": head.get("startTime"),
                "distance": meta.get("distance"),
                "surface": meta.get("surface"),
                "condition": head.get("condition"),
                "weather": head.get("weather"),
            }
            detail = {
                "id": aq_id, "date": self.date,
                "circuit": circuit_ja,
                "track": self.venue_of_race[race_id][1],
                "raceNumber": race_no, "title": head.get("title"),
                "grade": head.get("grade"),
                "distance": meta.get("distance"),
                "surface": meta.get("surface"),
                "condition": head.get("condition"),
                "weather": head.get("weather"),
                "startTime": head.get("startTime"),
                "horses": runners,
                "source": "netkeiba_direct_collect "
                          "(db.netkeiba result pages)",
                "netkeibaRaceId": race_id,
            }
            payload = {"summary": summary, "detail": detail,
                       "debutHorses": debut}
            details_dir = self.day_dir / "race-details"
            _atomic_write(details_dir / f"{aq_id}.json", payload)
            self.details_done[aq_id] = {
                "circuit": circuit, "horses": len(runners),
                "withRuns": len(runners) - len(debut)
                - len(details_missing),
                "debut": len(debut)}
            if details_missing:
                self.fail(circuit, race_id, aq_id, "details",
                          "過去走ページが取得できなかった: "
                          + "、".join(details_missing))
        if "profiles" in self.materials:
            # 既存ファイルとマージして書く（再実行が今回触ら
            # なかった馬のプロフィールを消さないため）
            profiles_path = self.day_dir / "horse-profiles.json"
            existing = (_load_json(profiles_path) or {}) \
                .get("horses") or {}
            _atomic_write(profiles_path, {
                "version": "arvexq-horse-profiles-v1",
                "date": self.date,
                "horses": _merge_profiles(existing,
                                          self.profiles)})
            if profiles_missing:
                self.fail(circuit, race_id, aq_id, "profiles",
                          "血統ページの一部が取得できなかった: "
                          + "、".join(profiles_missing))


# ------------------------------------------------------------------
# 出力（part ファイル＝チェックポイント / 箱の確定ファイル）
# ------------------------------------------------------------------

def _atomic_write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1)
                   + "\n", encoding="utf-8")
    tmp.replace(path)


def _overlay_fields(old: dict, new: dict) -> dict:
    """馬単位エントリの重ね合わせ：今回の値を優先し、今回
    None の項目は既存を保持する。"""
    merged = dict(old)
    for k, v in new.items():
        if v is not None:
            merged[k] = v
        elif k not in merged:
            merged[k] = v
    return merged


def _merge_horses(old_horses, new_horses) -> dict:
    """{馬番: エントリ} のマージ（馬ごと・項目ごとに今回
    優先、欠けた値は既存を保持）。"""
    out: dict = {}
    for no, entry in (old_horses or {}).items():
        out[no] = entry
    for no, entry in (new_horses or {}).items():
        if no in out and isinstance(out[no], dict) \
                and isinstance(entry, dict):
            out[no] = _overlay_fields(out[no], entry)
        else:
            out[no] = entry
    return out


def _merge_race_entry(material: str, old, new):
    """1レース分の材料エントリのマージ。

    実走#3 では、再実行の書き出しが前回取れていた材料
    （地方の展開など）を丸ごと置き換えて消してしまった。
    以後は「今回取れた値があれば更新、無ければ既存を保持」
    を材料ごとの形に合わせて適用する。
    """
    if not isinstance(old, dict):
        return new
    if not isinstance(new, dict):
        return old
    if material == "newspaper":
        columns = list(new.get("columns") or [])
        for name in old.get("columns") or []:
            if name not in columns:
                columns.append(name)
        old_horses = old.get("horses") or {}
        new_horses = new.get("horses") or {}
        horses: dict = {}
        for no in dict.fromkeys([*old_horses, *new_horses]):
            o = old_horses.get(no) or {}
            n = new_horses.get(no) or {}
            marks = dict(o.get("marks") or {})
            marks.update(n.get("marks") or {})
            horses[no] = {
                "name": n.get("name") or o.get("name"),
                "marks": marks,
                "chokyo": n.get("chokyo") or o.get("chokyo"),
                "rating": n.get("rating")
                if n.get("rating") is not None
                else o.get("rating"),
            }
        return {"columns": columns, "horses": horses}
    if material == "pace":
        groups: dict = {}
        for phase in ("start", "c3", "c4"):
            g = (new.get("positions_groups") or {}).get(phase)
            if not g:
                g = (old.get("positions_groups") or {}) \
                    .get(phase)
            if g:
                groups[phase] = g
        return {
            "pace_ai": new.get("pace_ai") or old.get("pace_ai"),
            "positions_groups": groups,
            "horses_extra": _merge_horses(
                old.get("horses_extra"), new.get("horses_extra")),
        }
    if material == "course":
        # レース単位の集計表：今回セクションが取れていれば
        # 今回分、無ければ既存を保持する
        meta_keys = ("arvexq_race_id", "コース", "集計期間",
                     "_note")
        has_sections = any(k not in meta_keys for k in new)
        return new if has_sections else old
    if material == "comments":
        horses = _merge_horses(old.get("horses"),
                                new.get("horses"))
        if not horses:
            return old if old.get("horses") else new
        return {"horses": horses,
                "published": bool(new.get("published"))
                or bool(old.get("published"))}
    if material == "analysis":
        horses = _merge_horses(old.get("horses"),
                               new.get("horses"))
        absent = dict(old.get("analysis_absent") or {})
        absent.update(new.get("analysis_absent") or {})
        for no in horses:
            absent.pop(no, None)
        out = {"horses": horses}
        if absent:
            out["analysis_absent"] = absent
        return out
    # entries / speed / odds / judgements：{"horses": {...}} 形
    if "horses" in old or "horses" in new:
        return {"horses": _merge_horses(old.get("horses"),
                                        new.get("horses"))}
    return new


def _merge_races(material: str, old_races, new_races) -> dict:
    """材料のレース集合のマージ。再実行で既存データが
    減らないための要：今回取れたレースは更新し、今回
    取れなかったレース・欠けた値は既存を保持する。"""
    merged: dict = {}
    for rid, entry in (old_races or {}).items():
        merged[rid] = entry
    for rid, entry in (new_races or {}).items():
        if rid in merged:
            merged[rid] = _merge_race_entry(
                material, merged[rid], entry)
        else:
            merged[rid] = entry
    return merged


def _merge_profiles(old_horses, new_profiles) -> dict:
    """horse-profiles の {馬ID: プロフィール} のマージ
    （今回分を優先し、今回触らなかった馬は既存を保持）。"""
    out: dict = {}
    for hid, prof in (old_horses or {}).items():
        out[hid] = prof
    for hid, prof in (new_profiles or {}).items():
        if hid in out and isinstance(out[hid], dict) \
                and isinstance(prof, dict):
            out[hid] = _overlay_fields(out[hid], prof)
        else:
            out[hid] = prof
    return out


_PART_SPECS = (
    # (store key, file stem, material label)
    ("speed", "speed-part-", "speed index"),
    ("newspaper", "newspaper-part-", "newspaper_marks_per_horse"),
    ("pace", "pace-part-", "pace forecast"),
    ("odds", "odds-part-", "odds forecast"),
    ("course", "course-part-", "course analysis"),
    ("analysis", "analysis-part-", "horse analysis"),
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
        # 既存の part とマージしてから書く（再実行で前回分が
        # 消えないように。_merge_races のコメント参照）
        path = box / f"{stem}{slug}.json"
        races = _merge_races(store_key, _races_of(
            _load_json(path)), races)
        _atomic_write(path, {
            "date": self.date, "material": label, "venue": track,
            "races": races})


DayCollector.write_parts = _write_parts


def _write_finals(self: DayCollector, circuit: str) -> None:
    box = self.day_dir / circuit
    store = self.store[circuit]
    date = self.date
    # 既存の箱とマージしてから書く（再実行で前回取れていた
    # 材料が消えないようにする。実走#3 で地方の展開などが
    # 丸ごと置き換わって減った事故の対策）。カバレッジと
    # ステータスもマージ後の内容で数える。
    final_races: dict[str, dict] = {}

    def merged(key: str, fname: str) -> dict:
        races = _merge_races(
            key, _races_of(_load_json(box / fname)), store[key])
        final_races[key] = races
        return races

    if store["entries"] or (box / "race-entries.json").exists():
        races = merged("entries", "race-entries.json")
        _atomic_write(box / "race-entries.json", {
            "date": date,
            "material": "race entries (horse name / jockey / "
                        "trainer per entered horse, from shutuba "
                        "pages; missing person names are enriched "
                        "from AplFreqSum)",
            "source": "netkeiba_direct_collect",
            "races": races})
    if "speed" in self.materials:
        races = merged("speed", "speed-index.json")
        speed_horses = [h for r in races.values()
                        for h in (r.get("horses") or {}).values()
                        if isinstance(h, dict)]
        with_best = sum(1 for h in speed_horses
                        if h.get("nk_best") is not None)
        with_best_src = sum(
            1 for h in speed_horses
            if isinstance(h.get("nk_best_src"), dict))
        _atomic_write(box / "speed-index.json", {
            "date": date, "material": "speed index",
            "coverage": {
                "races": sum(1 for r in races.values()
                             if r.get("horses")),
                "horses": sum(len(r.get("horses") or {})
                              for r in races.values()),
                "horses_with_best": with_best,
                "horses_with_best_src": with_best_src,
                "races_total_entries": len(races)},
            "races": races})
        if with_best and not with_best_src:
            # 2026-12-13: the nk_best source capture (materials
            # v15) reached production only after a full day had
            # been collected without it, and the absence passed
            # silently until the context build came up short.
            # Keep a whole-day absence on the record.
            log(f"BEST_SRC_MISSING circuit={circuit} date={date} "
                f"horses_with_best={with_best} "
                "horses_with_best_src=0")
    if "newspaper" in self.materials:
        races = merged("newspaper", "newspaper.json")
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
        races = merged("pace", "pace-forecast.json")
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
    if "odds" in self.materials:
        races = merged("odds", "odds.json")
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
        _atomic_write(box / "course-analysis.json",
                      merged("course", "course-analysis.json"))
    if circuit == "jra" and "judgements" in self.materials:
        races = merged("judgements", "nk-judgements.json")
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
        races = merged("comments", "stable-comments.json")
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
    if "analysis" in self.materials:
        races = merged("analysis", "horse-analysis.json")
        _atomic_write(box / "horse-analysis.json", {
            "date": date,
            "material": "horse-analysis (データ分析タブ, "
                        "modal/horse.html tab=2)",
            "source": f"{SP_HOST[circuit]} shutuba modal "
                      "(signed-in direct fetch)",
            "sections": ["総合評価", *ANALYSIS_SECTIONS],
            "races": races,
            "coverage": {
                "races": len(races),
                "horses": sum(len(r.get("horses") or {})
                              for r in races.values()),
                "horsesAbsentConfirmed": sum(
                    len(r.get("analysis_absent") or {})
                    for r in races.values())}})
    session_cookies = getattr(
        getattr(self, "session", None), "cookies", None)
    status = {
        "date": date, "circuit": circuit,
        "collector": "netkeiba_direct_collect",
        "authentication": {
            "loginCookiePresentAtCollectionEnd": bool(
                session_cookies is not None
                and session_cookies.get("nkauth")),
            "premiumDataAccess": (
                "confirmed" if self.premium_data_races[circuit]
                else "not-confirmed"),
            "premiumDataRaceIds": sorted(
                self.premium_data_races[circuit]),
        },
        "materials": {},
        "failures": [f for f in self.failures
                     if f["circuit"] == circuit],
        "notApplicable": [f for f in self.not_applicable
                          if f["circuit"] == circuit],
    }
    circuit_races = set()
    for material_map in store.values():
        if isinstance(material_map, dict):
            circuit_races |= set(material_map.keys())
    cp_records = {rid: rec for rid, rec in
                  self.newspaper_cp.items()
                  if rid in circuit_races}
    if cp_records:
        status["newspaperCp"] = cp_records
    for key, fname in (("entries", "race-entries"),
                       ("speed", "speed"), ("newspaper", "newspaper"),
                       ("pace", "pace"),
                       ("course", "course"), ("odds", "odds"),
                       ("judgements", "judgements"),
                       ("comments", "comments"),
                       ("analysis", "analysis")):
        if key not in store:
            continue
        races = final_races.get(key, store[key])
        horses = 0
        for r in races.values():
            if not isinstance(r, dict):
                continue
            if key == "course":
                horses += 0  # コース分析はレース単位の材料
            else:
                horses += len(r.get("horses")
                              or r.get("horses_extra") or {})
        status["materials"][fname] = {
            "races": len(races), "horses": horses}
    if "details" in self.materials:
        done = [v for v in self.details_done.values()
                if v["circuit"] == circuit]
        status["materials"]["details"] = {
            "races": len(done),
            "horses": sum(v["horses"] for v in done),
            "horsesWithRuns": sum(v["withRuns"] for v in done),
            "debutHorses": sum(v["debut"] for v in done)}
    if "profiles" in self.materials:
        status["materials"]["profiles"] = {
            "horses": sum(1 for c in self.profile_circuit.values()
                          if c == circuit),
            "horsesWithSireDam": sum(
                1 for hid, c in self.profile_circuit.items()
                if c == circuit
                and (self.profiles.get(hid) or {}).get("sire")
                and (self.profiles.get(hid) or {}).get("dam"))}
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
    ("judgements", "nk-judgements.json", "formdev"),
    ("comments", "stable-comments.json", "comments"),
    ("analysis", "horse-analysis.json", "analysis"),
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
        # Short races (e.g. 名古屋 920m) have no 3rd-corner forecast:
        # netkeiba shows only the start positions. Count those then.
        pg = entry.get("positions_groups") or {}
        groups = pg.get("c3") or pg.get("c4") or pg.get("start") or []
        out = set()
        for group in groups:
            if isinstance(group, list):
                out.update(str(n) for n in group)
        return out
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
    if material == "analysis":
        out = set()
        for n, h in (entry.get("horses") or {}).items():
            if not isinstance(h, dict):
                continue
            if h.get("総合評価"):
                out.add(n)
                continue
            if any(isinstance(s, dict) and s.get("判定")
                   for s in h.values()):
                out.add(n)
        return out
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
            roster = {n for n, h in ((entries.get(rid) or {})
                                     .get("horses") or {}).items()
                      if not (isinstance(h, dict) and h.get("scratched"))}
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
                roster_n = len(roster)
                if name == "course":
                    rate = 1.0 if entry else 0.0
                    count = len(roster) if entry else 0
                else:
                    denominator = roster
                    if name == "analysis":
                        # 初出走で評価自体が無いことをページで
                        # 確認できた馬は分母から除く（2026-11-23
                        # に実物確認済みの状態）
                        absent = set((entry or {}).get(
                            "analysis_absent") or {})
                        denominator = roster - absent
                        if not denominator:
                            continue
                        roster_n = len(denominator)
                    count = len(values & denominator)
                    rate = count / len(denominator)
                if rate < threshold:
                    failures.append({
                        "race": aq, "netkeibaRaceId": rid,
                        "material": name, "values": count,
                        "roster": roster_n,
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
                    # ただし収集時に API の一覧で「CP予想 は
                    # 列として載っているが印が0件」と記録されて
                    # いるレースは、CP が印を出していないだけ
                    # （本番ブラウザ収集でも CP 列自体が無い
                    # レースがある）ので落とさない。記録が無い
                    # 場合は従来どおり落とす（列まるごと欠けの
                    # 検知がこのチェックの目的）。
                    cp_status = _load_json(
                        box / "collection-status.json") or {}
                    cp_rec = (cp_status.get("newspaperCp")
                              or {}).get(rid) or {}
                    if cp_rec.get("listed") \
                            and cp_rec.get("marks") == 0:
                        continue
                    failures.append({
                        "race": aq, "netkeibaRaceId": rid,
                        "material": "newspaper-cp-column",
                        "values": 0, "roster": len(roster),
                        "rate": 0.0, "filePresent": True})
    # 日付直下の材料（race-details = 持ちタイム・対戦表の元
    # データ、horse-profiles = 血統）。どちらも馬単位の値の
    # 有無をレース単位で数える。
    if "details" in gated_materials or "profiles" in gated_materials:
        profiles_payload = _load_json(day_dir / "horse-profiles.json")
        profiles = (profiles_payload or {}).get("horses") or {}
        for target in targets:
            rid = target["netkeiba_race_id"]
            aq = target["arvexq_race_id"]
            circuit = aq.split("-", 1)[0]
            entries = _races_of(_load_json(
                day_dir / circuit / "race-entries.json"))
            roster = {n for n, h in ((entries.get(rid) or {})
                                     .get("horses") or {}).items()
                      if not (isinstance(h, dict) and h.get("scratched"))}
            if not roster:
                continue  # 名簿自体の失敗は上のループで記録済み
            payload = _load_json(
                day_dir / "race-details" / f"{aq}.json")
            detail = (payload or {}).get("detail") \
                if isinstance(payload, dict) else None
            runners = {}
            if isinstance(detail, dict):
                for h in detail.get("horses") or []:
                    if isinstance(h, dict) \
                            and h.get("horseNumber"):
                        runners[str(h["horseNumber"])] = h
            if "details" in gated_materials:
                debut = set((payload or {}).get("debutHorses")
                            or []) \
                    if isinstance(payload, dict) else set()
                denominator = roster - debut
                if denominator:
                    values = {
                        n for n, h in runners.items()
                        if (h.get("allPastRuns")
                            or h.get("recentRaces"))}
                    count = len(values & denominator)
                    rate = count / len(denominator)
                    if rate < threshold:
                        failures.append({
                            "race": aq, "netkeibaRaceId": rid,
                            "material": "details",
                            "values": count,
                            "roster": len(denominator),
                            "rate": round(rate, 4),
                            "filePresent": payload is not None})
            if "profiles" in gated_materials:
                values = set()
                for n, h in runners.items():
                    prof = profiles.get(h.get("id") or "")
                    if isinstance(prof, dict) \
                            and prof.get("sire") \
                            and prof.get("dam"):
                        values.add(n)
                count = len(values & roster)
                rate = count / len(roster)
                if rate < threshold:
                    failures.append({
                        "race": aq, "netkeibaRaceId": rid,
                        "material": "profiles",
                        "values": count,
                        "roster": len(roster),
                        "rate": round(rate, 4),
                        "filePresent": profiles_payload is not None})
    return failures


def gate_verdict(failures: list[dict], targets: list[dict], *,
                 premium_confirmed: bool,
                 premium_expected: bool) -> list[str]:
    """実行全体の合否（理由のリスト。空なら合格）。

    材料の欠け（run_gate が数えるレース・材料単位の不足）は
    ここでは落とさない。欠けは記録して表に出し、収集自体は
    「欠けありで完了」として先へ進める。全体を失敗にする
    のは、本当に全体がダメな時だけに限る:

    - プレミアムデータが1レースも取れなかった（スピードが
      対象材料で、新馬戦以外のレースがあるのに）。認証切れ
      の兆候であり、その日の材料は土台から欠ける。
    - 出走表（race-entries）が対象レースの半分以上で
      欠けた。土台の名簿自体が取れていない。

    根拠: 2026-12-11 夜の実績では、中央36レース中スピード
    31・分析28でも材料として十分使えた。一部の欠けで実行
    全体を失敗にしていた旧判定は、セッション保存（collect
    成功時のみ実行）まで止めて事故を大きくした。欠けの
    記録自体は従来どおり充足率（既定0.90）で数えるが、
    合否には使わない。
    """
    reasons: list[str] = []
    if premium_expected and not premium_confirmed:
        reasons.append(
            "プレミアムデータが1レースも取れなかった"
            "（認証切れの疑い）")
    total = len(targets)
    if total:
        entries_missing = {
            f["race"] for f in failures
            if f["material"] == "race-entries"}
        if len(entries_missing) * 2 >= total:
            reasons.append(
                f"出走表が対象{total}レース中"
                f"{len(entries_missing)}レースで欠けている")
    return reasons


# ------------------------------------------------------------------
# 対象レースの解決と main
# ------------------------------------------------------------------

def _belongs(rid: str, circuit: str) -> bool:
    """Venue code 01-10 is JRA. The NAR list also carries JRA races
    under code 65 (central races shown on the local site, seen on
    2026-11-16 as 中山 / 京都); they are not NAR races."""
    code = int(rid[4:6])
    if circuit == "jra":
        return 1 <= code <= 10
    return not (1 <= code <= 10) and code != 65


def race_list_for_date(session, date: str, circuit: str) -> list:
    ymd = date.replace("-", "")
    pc = PC_HOST[circuit]
    for path in ("race_list.html", "race_list_sub.html"):
        url = f"https://{pc}/top/{path}?kaisai_date={ymd}"
        try:
            html = fetch(session, url, min_bytes=500)
        except CollectError:
            continue
        ids = sorted(rid for rid in set(re.findall(r"race_id=(\d{12})", html))
                     if _belongs(rid, circuit))
        if ids:
            return ids
    if circuit == "jra":
        # Past dates: the race-day list pages come back without race
        # links (2026-11-16 backfill test: jra races=0), while the
        # results database still lists the day's races.
        try:
            html = fetch(session, f"https://db.netkeiba.com/race/list/{ymd}/",
                         min_bytes=500)
        except CollectError:
            return []
        return sorted(rid for rid in set(re.findall(r"/race/(\d{12})/", html))
                      if _belongs(rid, circuit))
    return []


def _rotate_targets_by_venue(
        targets: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """処理順を会場単位で回す（ラウンドロビン）。

    従来は一覧の並び順どおり（浦和→金沢→名古屋→園田）で、
    実行が時間上限で打ち切られると後ろの会場が丸ごと欠けた
    （2026-12-22朝）。会場ごとに1レースずつ回せば、打ち切
    られても欠けは全会場に薄く分散する。対象の集合と、
    会場内での順序は変えない。"""
    groups: dict[tuple, list] = {}
    order: list[tuple] = []
    for item in targets:
        race_id, circuit = item
        key = (circuit, race_id[4:6])
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(item)
    if len(order) <= 1:
        return list(targets)
    out: list = []
    idx = 0
    while len(out) < len(targets):
        group = groups[order[idx % len(order)]]
        pos = idx // len(order)
        if pos < len(group):
            out.append(group[pos])
        idx += 1
    return out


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
        log(f"TARGET SCAN START: {circuit} {args.date}")
        found = race_list_for_date(session, args.date, circuit)
        log(f"TARGET SCAN END: {circuit} races={len(found)}")
        for rid in found:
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
    parser.add_argument("--workers", type=int, default=6,
                        help="馬ページ並列取得の同時数（既定6）。"
                             "実際の要求間隔は適応型レート制限が"
                             "上限を管理する")
    parser.add_argument("--horse-cache-dir",
                        help="馬ページの永続キャッシュ置き場"
                             "（既定 <out-root>/_horse_cache）")
    parser.add_argument("--no-horse-cache", action="store_true",
                        help="馬ページの永続キャッシュを使わない")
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
    if len({(c, r[4:6]) for r, c in targets}) > 1:
        targets = _rotate_targets_by_venue(targets)
        log("targets order: rotated by venue (round-robin)")

    cache_dir = None
    if not args.no_horse_cache:
        cache_dir = Path(args.horse_cache_dir) \
            if args.horse_cache_dir \
            else Path(args.out_root) / "_horse_cache"
    collector = DayCollector(session, args.date,
                             Path(args.out_root), args.delay_sec,
                             materials, cache_dir=cache_dir,
                             workers=args.workers)
    day_dir = Path(args.out_root) / args.date

    def flush_day_files() -> None:
        """対象一覧と失敗一覧を、その時点までの分で書き出す。

        2026-12-22: these two files used to be written only after
        the whole day's loop.  A run killed by the job time cap
        (the 12-22 collection died mid-loop five times, with the
        horse pages failing for every runner) therefore left no
        course-analysis-targets.json at all, and the materials
        build read the missing file as "no races today" and
        produced an empty day.  Flushing after every race keeps
        a killed run's progress usable by the build step that
        follows it.  The merge with the existing file is the same
        as the end-of-run one, so a partial re-run never drops
        races an earlier run already listed.
        """
        targets_path = day_dir / "course-analysis-targets.json"
        by_rid = {t.get("netkeiba_race_id"): t
                  for t in (_load_json(targets_path) or {})
                  .get("targets") or []
                  if t.get("netkeiba_race_id")}
        for target in collector.targets:
            by_rid[target["netkeiba_race_id"]] = target
        _atomic_write(targets_path, {
            "date": args.date,
            "targets": sorted(
                by_rid.values(),
                key=lambda t: (t["arvexq_race_id"],))})
        _atomic_write(day_dir / "collection-failures.json", {
            "date": args.date,
            "collector": "netkeiba_direct_collect",
            "failures": collector.failures})

    total = len(targets)
    for idx, (race_id, circuit) in enumerate(targets, 1):
        started = time.monotonic()
        try:
            collector.collect_race(race_id, circuit)
        except Exception as exc:  # noqa: BLE001 - 1レースの異常で全体を止めない
            collector.fail(circuit, race_id, race_id, "race",
                           f"unexpected: {type(exc).__name__}: {exc}")
        log(f"[{idx}/{total}] {race_id} done in "
            f"{time.monotonic() - started:.0f}s "
            f"(failures so far: {len(collector.failures)}, "
            f"db disk hits: {collector.cache_stats['disk_hit']})")
        flush_day_files()
    for circuit in ("jra", "nar"):
        collector.write_finals(circuit)
    flush_day_files()

    gate_materials = set(materials)
    failures = run_gate(args.date, day_dir, collector.targets,
                        args.threshold, gate_materials)
    for failure in failures:
        log(f"GATE GAP {failure['race']} {failure['material']}: "
            f"{failure['values']}/{failure['roster']} "
            f"(rate {failure['rate']})")
    # プレミアム判定が意味を持つのは、スピードが対象材料で、
    # 新馬戦以外のレースが1つでもある時だけ（新馬戦では
    # スピード指数自体が存在しない）。
    non_debut_targets = [
        t for t in collector.targets
        if t["netkeiba_race_id"] not in collector.debut_race_titles]
    premium_expected = bool(non_debut_targets) \
        and "speed" in gate_materials
    premium_confirmed = any(collector.premium_data_races.values())
    if premium_expected and not premium_confirmed:
        # No race returned the premium speed table. With the owner's
        # browser cookie this almost always means the cookie expired
        # or was logged out (2026-12-09).
        log("::error::ネット競馬のプレミアムデータが1レースも取れませんでした。"
            "Cookieが切れた可能性があります。PCのEdgeでネット競馬にログインし、"
            "Cookie-Editor → Export → Header String でコピーして、GitHubの"
            "シークレット NETKEIBA_COOKIES を更新してください。")
    verdict_reasons = gate_verdict(
        failures, collector.targets,
        premium_confirmed=premium_confirmed,
        premium_expected=premium_expected)
    _atomic_write(day_dir / "gate-gaps.json", {
        "date": args.date,
        "gaps": failures,
        "notApplicable": collector.not_applicable,
        "verdictReasons": verdict_reasons})
    log(f"summary: races={len(collector.targets)} "
        f"collection_failures={len(collector.failures)} "
        f"gate_gaps={len(failures)} "
        f"not_applicable={len(collector.not_applicable)} "
        f"db_cache(disk_hit={collector.cache_stats['disk_hit']}, "
        f"disk_store={collector.cache_stats['disk_store']}, "
        f"memory={len(collector.db_cache)})")
    if verdict_reasons and not args.no_gate:
        for reason in verdict_reasons:
            log(f"::error::GATE VERDICT FAIL: {reason}")
        log("RESULT: FAIL (全体の材料が取れていない)")
        return 1
    if verdict_reasons:
        log("RESULT: gate verdict reasons present (--no-gate): "
            + "; ".join(verdict_reasons))
    if failures:
        log(f"::warning::収集は完了しましたが材料に欠けがあります"
            f"（{len(failures)}件）。内訳は gate-gaps.json と "
            "GATE GAP の行を参照してください。")
        log(f"RESULT: PASS WITH GAPS ({len(failures)} gaps)")
    else:
        log("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())