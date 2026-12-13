#!/usr/bin/env python3
"""netkeiba レース結果の直接取得（GitHub Actions から netkeiba に
直接ログインして取得する方式）。

材料収集（scripts/netkeiba_direct_collect.py）と同じセッションで、
対象日の全レースについて netkeiba の結果ページ（成績・払戻）を
取得し、発行パックの detail.result と同形の結果ブロック
（status / finishers / source / payouts / raceLapTimes）を
リポジトリの結果置き場（rewrite/data/nk_results/<日付>.json）
へ書き出す。

位置づけ（二源原則）：
  * これは netkeiba 側の取得経路の追加であり、公式側の取り込み
    （Result Ingest）を置き換えるものではない。公式ブロックが
    正で、netkeiba は突き合わせ・欠け埋めの材料になる。既存の
    二源マージ（arvexq/ingest/result_dual_source.py）は公式と
    netkeiba の食い違いを dualSource メタに記録する設計であり、
    本ファイルはその netkeiba 側スナップショットを速く・確実に
    供給するためのもの。
  * 公式記録の付け方（発走30分前時点で最新の発行版が公式）に
    は一切触らない。ここで扱うのは結果データだけ。

設計の要点：
  * ログインは実証済みの方式（regist.netkeiba.com へ pid=login /
    action=auth / login_id / pswd を POST、材料収集と同一コード）
    をそのまま使う。認証情報・Cookie は一切出力しない。
  * パーサは既存の本番パーサ（arvexq/ingest/netkeiba_result.py
    の parse_current_result_html と arvexq/ingest/
    payout_parser.py の parse_payouts）をそのまま移植したもの
    で、出力は発行パックの result ブロックと同形になる。
  * 取得はレース単位で完結させ、1レース終わるたびに出力ファ
    イルを書き直す（チェックポイント）。途中で落ちても済んだ
    レースは残る。
  * 未確定と失敗を混ぜない：
      - settled     … 結果が確定（result.status == "確定"）
      - provisional … 速報値のみ（払戻なし・確定表記なし）
      - pending     … 結果ページはあるが結果表がまだ無い
                      （未発走・結果未掲載）。失敗ではない。
      - failed      … 通信エラー（再試行後）／結果表があるのに
                      パースできない。名前つきで記録し、
                      1件でもあれば exit 1。
  * 推定で値を埋めない。取れない項目は既存パーサの規約どおり
    None / 空のままにする。

環境変数：
  NETKEIBA_ID / NETKEIBA_PASSWORD   ログイン情報（Secrets）
  NK_DEBUG=1                         結果ページの構造診断（表の
                                     タグ・クラス・行数・先頭セル）
                                     をログに出す

使い方：
  python3 scripts/netkeiba_direct_results.py \
      --date 2026-11-30 --out-root rewrite/data/nk_results
  python3 scripts/netkeiba_direct_results.py \
      --date 2026-11-30 --race-ids 202605050901,202646120101 \
      --out-root rewrite/data/nk_results
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import requests
from bs4 import BeautifulSoup

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
DEBUG = os.environ.get("NK_DEBUG") == "1"
JST = timezone(timedelta(hours=9))

PC_HOST = {"jra": "race.netkeiba.com", "nar": "nar.netkeiba.com"}

JRA_VENUES = {
    "01": "札幌", "02": "函館", "03": "福島", "04": "新潟",
    "05": "東京", "06": "中山", "07": "中京", "08": "京都",
    "09": "阪神", "10": "小倉",
}
# netkeiba の地方会場コード（app.py の NAR_NETKEIBA_CODES と同一）。
# 帯広ばんえいは nar.netkeiba.com の対象外（全経路で除外）。
NAR_VENUES = {
    "30": "門別", "35": "盛岡", "36": "水沢", "42": "浦和",
    "43": "船橋", "44": "大井", "45": "川崎", "46": "金沢",
    "47": "笠松", "48": "名古屋", "50": "園田", "51": "姫路",
    "54": "高知", "55": "佐賀",
}

_log = logging.getLogger("netkeiba_direct_results")


class ResultsError(Exception):
    """結果取得の失敗（握りつぶさず、呼び出し側で名前つき記録）。"""


def log(msg: str) -> None:
    print(msg, flush=True)


def debug(msg: str) -> None:
    if DEBUG:
        print(f"[debug] {msg}", flush=True)


def describe_tables(html: str, label: str, limit: int = 12) -> None:
    """NK_DEBUG=1 のとき、ページ内の表の構造診断を出す。

    認証情報・個人情報は含まない（表のタグ・クラス・行数と
    先頭行のセルテキストだけ）。材料収集と同一の診断形式。"""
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


# ------------------------------------------------------------------
# セッション / ログイン（材料収集・実証済みの方式をそのまま使う）
# ------------------------------------------------------------------

def login() -> requests.Session:
    """材料収集側の共通ログイン処理を使用し、認証経路を一本化する。"""
    # 同じリポジトリの scripts ディレクトリから共通 collector を読み込む。
    try:
        from netkeiba_direct_collect import login as shared_netkeiba_login
        return shared_netkeiba_login()
    except Exception as exc:
        raise ResultsError(f"netkeiba共通認証に失敗 ({type(exc).__name__}): {exc}") from exc

def fetch(session: requests.Session, url: str, *,
          min_bytes: int = 200) -> str:
    """GET（通信エラーのみ自動で最大3回）。短すぎる本文は失敗扱い
    （途中で切れた本文をパースして「未確定」に化けさせないため）。
    材料収集と同一の取得規約。"""
    last: Exception | None = None
    for attempt in range(3):
        try:
            resp = session.get(url, timeout=30)
            if resp.status_code == 404:
                raise ResultsError(f"404: {url}")
            if resp.status_code != 200:
                raise ResultsError(
                    f"HTTP {resp.status_code}: {url}")
            text = resp.text
            if len(text) < min_bytes:
                raise ResultsError(
                    f"short body ({len(text)} bytes): {url}")
            return text
        except requests.RequestException as exc:
            last = exc
            time.sleep(2 + attempt * 2)
    raise ResultsError(f"fetch failed: {url} ({last})")


# ------------------------------------------------------------------
# 対象レースの決定（材料収集と同一の方式）
# ------------------------------------------------------------------

def race_list_for_date(session, date: str, circuit: str) -> list:
    ymd = date.replace("-", "")
    pc = PC_HOST[circuit]
    for path in ("race_list.html", "race_list_sub.html"):
        url = f"https://{pc}/top/{path}?kaisai_date={ymd}"
        try:
            html = fetch(session, url, min_bytes=500)
        except ResultsError:
            continue
        ids = sorted(set(re.findall(r"race_id=(\d{12})", html)))
        if ids:
            return ids
    return []


def circuit_of_race_id(rid: str) -> str:
    # 会場コード 01-10 は中央、それ以外は地方（app.py の
    # _netkeiba_result_urls と同じ判定）。
    return "jra" if 1 <= int(rid[4:6]) <= 10 else "nar"


def venue_of_race_id(rid: str, circuit: str) -> str | None:
    table = JRA_VENUES if circuit == "jra" else NAR_VENUES
    return table.get(rid[4:6])


def pack_race_id(date: str, rid: str, circuit: str) -> tuple[str, str | None]:
    """netkeiba race_id → 発行パックのレースID
    （jra-2026-11-29-京都-01 形式）。会場が解決できない場合は
    コード表記の ID を返し、会場名は None（推定で埋めない）。"""
    venue = venue_of_race_id(rid, circuit)
    race_no = int(rid[-2:])
    if venue:
        return f"{circuit}-{date}-{venue}-{race_no:02d}", venue
    return f"{circuit}-{date}-code{rid[4:6]}-{race_no:02d}", None


def resolve_targets(session, args) -> list[tuple[str, str]]:
    """[(netkeiba race_id, circuit)] を決める。材料収集と同一。"""
    out: list[tuple[str, str]] = []
    if args.race_ids:
        for rid in args.race_ids.split(","):
            rid = rid.strip()
            if not rid or not re.fullmatch(r"\d{12}", rid):
                continue
            out.append((rid, circuit_of_race_id(rid)))
        return out
    circuits = [c.strip() for c in args.circuits.split(",")
                if c.strip() in ("jra", "nar")]
    for circuit in circuits:
        for rid in race_list_for_date(session, args.date, circuit):
            out.append((rid, circuit))
    return out


def result_urls(rid: str, circuit: str) -> list[str]:
    """結果ページの URL（app.py の _netkeiba_result_urls と同じ
    優先順）。中央は race.netkeiba.com、地方は nar.netkeiba.com
    （PC版）が主で nar.sp.netkeiba.com が予備。"""
    if circuit == "nar":
        return [
            f"https://nar.netkeiba.com/race/result.html?race_id={rid}",
            f"https://nar.sp.netkeiba.com/race/race_result.html?race_id={rid}",
        ]
    return [f"https://race.netkeiba.com/race/result.html?race_id={rid}"]


# ------------------------------------------------------------------
# パーサへ渡す補助関数（本番 app.py の _clean /
# _jra_parse_time_seconds と同一の意味）
# ------------------------------------------------------------------

def _clean(value) -> str:
    return (value or "").strip().replace("　", " ")


def _parse_time_seconds(txt: str) -> float:
    m = re.search(r"(?<!\d)(\d{1,2}):(\d{2}\.\d)(?!\d)", txt or "")
    if not m:
        return 0.0
    return int(m.group(1)) * 60 + float(m.group(2))


# ------------------------------------------------------------------
# 払戻パーサ（arvexq/ingest/payout_parser.py の移植）
# ------------------------------------------------------------------

_PAYOUT_ALIASES = {
    "単勝": "単勝", "複勝": "複勝",
    "枠連": "枠連", "枠複": "枠連", "枠連複": "枠連",
    "枠連単": "枠連単",
    # netkeiba の結果ページは枠連単を「枠単」と表記する（オッズ
    # メニューの type=b9 も「枠単」）。この別名が無い間、金沢の
    # 枠単の行はラベル不一致で丸ごと落ちていた（2026-11-29
    # 金沢8レースで実証：パック側にだけ枠連単が存在した）。
    "枠単": "枠連単",
    "馬連": "馬連", "馬複": "馬連", "馬連複": "馬連",
    "ワイド": "ワイド",
    "馬単": "馬単", "馬連単": "馬単",
    "3連複": "3連複", "三連複": "3連複", "３連複": "3連複",
    "3連単": "3連単", "三連単": "3連単", "３連単": "3連単",
}
_PAYOUT_LABEL_KEYS = sorted(_PAYOUT_ALIASES, key=len, reverse=True)
_PAYOUT_ARITY = {
    "単勝": 1, "複勝": 1,
    "枠連": 2, "枠連単": 2, "馬連": 2, "馬単": 2, "ワイド": 2,
    "3連複": 3, "3連単": 3,
}


def _payout_norm(value) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value or "")))


def _payout_cell_lines(cell) -> list[str]:
    copy = BeautifulSoup(str(cell), "html.parser")
    for br in copy.find_all("br"):
        br.replace_with("\n")
    values: list[str] = []
    for value in copy.get_text("\n").splitlines():
        value = _payout_norm(value)
        if value:
            values.append(value)
    return values


def parse_payouts(soup: BeautifulSoup) -> list[dict[str, Any]]:
    """払戻表のパース（本番 payout_parser.parse_payouts と同一）。"""
    out: list[dict[str, Any]] = []
    positions: dict[tuple[str, str], int] = {}

    def add(kind: str, combo: str, amount: str) -> None:
        kind = _PAYOUT_ALIASES.get(kind, kind)
        combo = _payout_norm(combo)
        amount = _payout_norm(amount)
        combo_match = re.fullmatch(r"\d+(?:[-→・]\d+){0,2}", combo)
        amount_match = re.fullmatch(r"([\d,]+)円?", amount)
        if not combo_match or not amount_match:
            return
        arity = _PAYOUT_ARITY.get(kind)
        if arity is not None and len(re.findall(r"\d+", combo)) != arity:
            return
        value = int(amount_match.group(1).replace(",", ""))
        key = (kind, combo)
        if key in positions:
            kept = out[positions[key]]
            if kept["amount"] == value:
                return
            _log.warning(
                "payout amount conflict for %s %s: %s -> %s (kept final)",
                kind, combo, kept["amount"], value)
            kept["amount"] = value
            return
        positions[key] = len(out)
        out.append({"type": kind, "combination": combo, "amount": value})

    for dl in soup.find_all("dl"):
        dt = dl.find("dt")
        dd = dl.find("dd")
        if dt is None or dd is None:
            continue
        kind = _PAYOUT_ALIASES.get(_payout_norm(dt.get_text()))
        if kind is None:
            continue
        lines = dd.find_all(class_="line")
        for line in lines or [dd]:
            num_el = line.find(class_="num")
            yen_el = line.find(class_="yen")
            if num_el is None or yen_el is None:
                continue
            add(kind, num_el.get_text(), yen_el.get_text())

    for table in soup.find_all("table"):
        current = ""
        for tr in table.find_all("tr"):
            cells = tr.find_all(["th", "td"], recursive=False)
            if not cells:
                continue
            cell_lines = [_payout_cell_lines(cell) for cell in cells]
            flat = [value for group in cell_lines for value in group]
            label_i = None
            label_raw = ""
            for index, group in enumerate(cell_lines):
                for value in group:
                    hit = next((key for key in _PAYOUT_LABEL_KEYS
                                if _payout_norm(value) == _payout_norm(key)),
                               None)
                    if hit:
                        label_i = index
                        label_raw = hit
                        break
                if label_i is not None:
                    break
            if label_i is not None:
                current = _PAYOUT_ALIASES[label_raw]
                payload = [value for group in cell_lines[label_i + 1:]
                           for value in group]
            elif current:
                first = _payout_norm(cell_lines[0][0]) \
                    if cell_lines and cell_lines[0] else ""
                if (first
                        and not re.fullmatch(r"\d+(?:[-→・]\d+){0,2}", first)
                        and not re.fullmatch(r"[\d,]+円", first)):
                    current = ""
                    continue
                payload = flat
            else:
                continue

            combos = [value for value in payload
                      if re.fullmatch(r"\d+(?:[-→・]\d+){0,2}",
                                      _payout_norm(value))]
            amounts = [value for value in payload
                       if re.fullmatch(r"[\d,]+円", _payout_norm(value))]
            arity = _PAYOUT_ARITY.get(current)
            if (arity and arity > 1 and amounts
                    and len(combos) == arity * len(amounts)
                    and all(re.fullmatch(r"\d+", _payout_norm(c))
                            for c in combos)):
                combos = ["-".join(combos[i:i + arity])
                          for i in range(0, len(combos), arity)]
            for combo, amount in zip(combos, amounts):
                add(current, combo, amount)

    if not out:
        raw = unicodedata.normalize("NFKC", soup.get_text("\n"))
        raw = re.sub(r"[ \t]+", "", raw)
        labels = "|".join(re.escape(key) for key in _PAYOUT_LABEL_KEYS)
        chunks = list(re.finditer(rf"(?m)^({labels})\s*$", raw))
        for index, match in enumerate(chunks):
            kind = _PAYOUT_ALIASES.get(_payout_norm(match.group(1)),
                                       _payout_norm(match.group(1)))
            segment = raw[match.end():chunks[index + 1].start()
                          if index + 1 < len(chunks)
                          else match.end() + 500]
            combos = re.findall(r"(?m)^(?:\s*)(\d+(?:[-→・]\d+){0,2})(?:\s*)$",
                                segment)
            amounts = re.findall(r"([\d,]+)\s*円", segment)
            for combo, amount in zip(combos, amounts):
                add(kind, combo, amount + "円")
    return out


# ------------------------------------------------------------------
# 結果パーサ（arvexq/ingest/netkeiba_result.py の移植。
# 本番の parse_current_result_html と同一の抽出規則）
# ------------------------------------------------------------------

def _clock_seconds(token: str) -> float | None:
    m = re.fullmatch(r"(?:(\d+):)?(\d+(?:\.\d+)?)", token.strip())
    if not m:
        return None
    return int(m.group(1) or 0) * 60 + float(m.group(2))


def _parse_race_lap_times(soup) -> list[float]:
    """ラップタイム表（200m区間）から区間ラップを返す。表が無い・
    読めないセルがある場合は [] （部分的なラップを事実として
    出さない）。本番 _parse_race_lap_times と同一。"""
    for tb in soup.find_all("table"):
        rows = []
        is_lap_table = False
        for tr in tb.find_all("tr"):
            cells = [c.get_text(" ", strip=True)
                     for c in tr.find_all(["th", "td"])]
            if any(re.fullmatch(r"\d+m", c.replace(" ", "")) for c in cells):
                is_lap_table = True
                continue
            if is_lap_table:
                rows.append(cells)
        if not is_lap_table:
            continue
        pair_laps: list[float] = []
        pair_ok = True
        single_rows: list[list[float]] = []
        for cells in rows:
            values = [c for c in cells if c.strip()]
            if not values:
                continue
            parts = [c.replace("　", " ").split() for c in values]
            if all(len(p) == 2 for p in parts):
                for p in parts:
                    lap = _clock_seconds(p[1])
                    if lap is None or not (5.0 <= lap <= 30.0):
                        pair_ok = False
                        break
                    pair_laps.append(lap)
                if not pair_ok:
                    break
            elif all(len(p) == 1 for p in parts):
                nums = [_clock_seconds(p[0]) for p in parts]
                if all(n is not None for n in nums):
                    single_rows.append(nums)
        if pair_ok and len(pair_laps) >= 2:
            return pair_laps
        if len(single_rows) >= 2:
            cumulative, laps = single_rows[0], single_rows[-1]
            if (len(cumulative) == len(laps)
                    and all(5.0 <= lap <= 30.0 for lap in laps)):
                diffs = [cumulative[0]] + [
                    round(cumulative[i] - cumulative[i - 1], 2)
                    for i in range(1, len(cumulative))]
                if all(abs(d - lap) <= 0.15
                       for d, lap in zip(diffs, laps)):
                    return laps
    return []


def _corner_order_ranks(order_text: str) -> dict[int, int]:
    """コーナー通過順文字列 → 馬番ごとの順位。本番
    _corner_order_ranks と同一（括弧内は同順位、"*" は同組の先行）。"""
    result: dict[int, int] = {}
    place = 1
    for group in re.finditer(r"\(([^()]+)\)|(\d+)", order_text or ""):
        if group[1] is None:
            members = [(int(group[2]), False)]
        else:
            members = []
            for token in group[1].split(","):
                num = re.search(r"\d+", token)
                if num:
                    members.append((int(num.group()), "*" in token))
        unique: list[tuple[int, bool]] = []
        for no, starred in members:
            if no and no not in result and no not in [u[0] for u in unique]:
                unique.append((no, starred))
        starred_nos = [no for no, s in unique if s]
        plain_nos = [no for no, s in unique if not s]
        if starred_nos and plain_nos:
            for no in starred_nos:
                result[no] = place
            for no in plain_nos:
                result[no] = place + 1
        else:
            for no, _ in unique:
                result[no] = place
        place += len(unique)
    return result


def _parse_corner_table(soup) -> dict[int, list]:
    """コーナー通過順位表 → 馬番ごとの通過順リスト。本番
    _parse_corner_table と同一。"""
    rows: list[dict[int, int]] = []
    for tb in soup.find_all("table"):
        found = []
        for tr in tb.find_all("tr"):
            cells = [c.get_text(" ", strip=True)
                     for c in tr.find_all(["th", "td"])]
            if len(cells) < 2:
                continue
            if not re.fullmatch(r"\d+\s*コーナー",
                                cells[0].replace("　", " ")):
                continue
            order = " ".join(cells[1:])
            if re.search(r"\d", order):
                found.append(_corner_order_ranks(order))
        if found:
            rows = found
            break
    out: dict[int, list] = {}
    for idx, ranks in enumerate(rows):
        for no in ranks:
            if no not in out:
                out[no] = [None] * len(rows)
            out[no][idx] = ranks[no]
    return out


def has_result_table(html: str) -> bool:
    """結果表（着順・馬番・馬名の見出しを持つ表）があるか。
    未確定（結果未掲載）とパース失敗を切り分けるための判定で、
    パーサ本体の表検出と同じ条件を使う。"""
    if not html:
        return False
    soup = BeautifulSoup(html, "html.parser")
    for tb in soup.find_all("table"):
        for tr in tb.find_all("tr")[:4]:
            vals = [re.sub(r"\s+", "", _clean(c.get_text(" ", strip=True)))
                    for c in tr.find_all(["th", "td"])]
            if any("着順" in v for v in vals) \
                    and any("馬番" in v for v in vals) \
                    and any("馬名" in v for v in vals):
                return True
    return False


def parse_result_html(html: str) -> dict[str, Any] | None:
    """結果ページ HTML → 発行パック detail.result と同形の
    結果ブロック。本番 parse_current_result_html と同一規則。
    結果表が無い・着順3頭未満なら None（作らない）。"""
    clean = _clean
    parse_time_seconds = _parse_time_seconds
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    table = None
    headers: list[str] = []
    for tb in soup.find_all("table"):
        for tr in tb.find_all("tr")[:4]:
            vals = [re.sub(r"\s+", "", clean(c.get_text(" ", strip=True)))
                    for c in tr.find_all(["th", "td"])]
            if any("着順" in v for v in vals) \
                    and any("馬番" in v for v in vals) \
                    and any("馬名" in v for v in vals):
                table = tb
                headers = vals
                break
        if table:
            break
    if table is None:
        return None

    def hidx(*keys):
        for i, v in enumerate(headers):
            for k in keys:
                if k in v:
                    return i
        return -1

    i_fin = hidx("着順")
    i_frame = hidx("枠")
    i_no = hidx("馬番")
    i_name = hidx("馬名")
    i_time = hidx("タイム")
    i_margin = hidx("着差")
    i_corner = hidx("コーナー通過順")
    i_pop = hidx("人気")
    i_odds = hidx("単勝オッズ", "単勝")
    i_bw = hidx("馬体重")
    i_last3f = hidx("後3F", "上がり", "上り")
    finishers = []
    for tr in table.find_all("tr"):
        tds = tr.find_all("td")
        if not tds:
            continue
        vals = [clean(td.get_text(" ", strip=True)) for td in tds]

        def val(i):
            return vals[i] if 0 <= i < len(vals) else ""

        fm = re.search(r"\d+", val(i_fin)) if i_fin >= 0 else None
        fin = int(fm.group()) if fm else 0
        no = 0
        frame = 0
        mn = re.search(r"\d+", val(i_no)) if i_no >= 0 else None
        mf = re.search(r"\d+", val(i_frame)) if i_frame >= 0 else None
        if mn:
            no = int(mn.group())
        if mf:
            frame = int(mf.group())
        if not no:
            um = tr.find("td", class_=re.compile(r"Umaban", re.I))
            mm = re.search(r"\d+", clean(um.get_text(" ", strip=True))) \
                if um else None
            if mm:
                no = int(mm.group())
        name = val(i_name)
        if not name:
            na = tr.select_one(".Horse_Name a,.HorseInfo a,.Horse_Name")
            name = clean(na.get_text(" ", strip=True)) if na else ""
        tm = parse_time_seconds(val(i_time)) if i_time >= 0 else 0.0
        margin = val(i_margin).strip() if i_margin >= 0 else ""
        if i_margin < 0 and i_time >= 0:
            # スマホ版は着差列が無く、着差はタイムセルの中に
            # 入る（"1:13.4 1 (37.0)" 等）。本番パーサと同一。
            mt = re.match(r"^\s*(?:\d{1,2}:)?\d{1,2}(?:\.\d+)?\s*(.*?)\s*(?:\([^)]*\)\s*)?$",
                          val(i_time))
            if mt:
                cand = mt.group(1).strip()
                if cand and len(cand) <= 8 and ":" not in cand \
                        and "(" not in cand:
                    margin = cand
        corners = []
        cs = val(i_corner)
        cm = re.search(r"\d{1,2}(?:-\d{1,2})+", cs)
        if cm:
            corners = [int(x) for x in cm.group().split("-")]
        pop = None
        odd = None
        bw = None
        chg = None
        mp = re.search(r"\d+", val(i_pop)) if i_pop >= 0 else None
        if mp:
            try:
                pop = int(mp.group())
            except Exception:
                pass
        mo = re.search(r"\d+(?:\.\d+)?", val(i_odds)) if i_odds >= 0 else None
        if mo:
            try:
                odd = float(mo.group())
            except Exception:
                pass
        if pop is None or odd is None:
            # スマホ版は人気列が無く、オッズセルに "2.7倍 1人気"
            # と併記される。本番パーサと同一。
            for cell in vals:
                cm2 = re.search(r"(\d+(?:\.\d+)?)\s*倍\s*(\d+)\s*人気", cell)
                if cm2:
                    if odd is None:
                        try:
                            odd = float(cm2.group(1))
                        except Exception:
                            pass
                    if pop is None:
                        try:
                            pop = int(cm2.group(2))
                        except Exception:
                            pass
                    break
        mb = re.search(r"(\d{3})(?:\s*[（(]\s*([+\-]?\d+)\s*[）)])?",
                       val(i_bw)) if i_bw >= 0 else None
        if mb:
            try:
                bw = int(mb.group(1))
                chg = int(mb.group(2)) if mb.group(2) is not None else None
            except Exception:
                pass
        # 上がり3F：PC版は専用列、スマホ版はタイムセル末尾の
        # 括弧。本番パーサと同一（両綴いのキーを出す）。
        last3f = None
        if i_last3f >= 0:
            lm = re.fullmatch(r"\d{1,2}\.\d{1,2}", val(i_last3f).strip())
            if lm:
                try:
                    last3f = float(lm.group())
                except Exception:
                    last3f = None
        if last3f is None and i_time >= 0:
            pm = re.search(r"\((\d{1,2}\.\d{1,2})\)\s*$", val(i_time).strip())
            if pm:
                try:
                    last3f = float(pm.group(1))
                except Exception:
                    last3f = None
        if last3f is not None and not (15.0 <= last3f <= 90.0):
            last3f = None
        finisher = {"finish": fin,
                    "finishLabel": str(fin) + "着" if fin else val(i_fin),
                    "horseNumber": no, "frameNumber": frame, "name": name,
                    "timeSeconds": tm, "marginText": margin,
                    "cornerPositions": corners, "winOdds": odd,
                    "popularity": pop, "bodyWeight": bw,
                    "bodyWeightChange": chg}
        if last3f is not None:
            finisher["last3fSeconds"] = last3f
            finisher["last3FSeconds"] = last3f
        if no and name:
            finishers.append(finisher)
    finishers.sort(key=lambda x: (int(x.get("finish") or 999),
                                  int(x.get("horseNumber") or 999)))
    if len(finishers) < 3:
        return None
    corner_map = _parse_corner_table(soup)
    if corner_map:
        for f in finishers:
            if not f.get("cornerPositions"):
                pos = corner_map.get(int(f.get("horseNumber") or 0))
                if pos:
                    f["cornerPositions"] = pos
    payouts = parse_payouts(soup)
    status = "確定" if payouts or re.search(
        r"確定", clean(soup.get_text(" ", strip=True))) else "速報"
    result: dict[str, Any] = {"status": status, "finishers": finishers,
                              "source": "netkeiba結果", "payouts": payouts}
    laps = _parse_race_lap_times(soup)
    if laps:
        result["raceLapTimes"] = laps
    return result


# ------------------------------------------------------------------
# レース単位の取得と状態判定
# ------------------------------------------------------------------

# state の意味：
#   settled     … result.status == "確定"
#   provisional … 結果表は取れたが速報（払戻なし・確定表記なし）
#   pending     … 結果ページは取得できたが結果表がまだ無い
#                 （未発走・結果未掲載。失敗ではない）
#   failed      … 通信エラー（再試行後）／結果表があるのに
#                 パースできない（名前つきで記録する）
_PERSONS: dict[int, dict] = {}


def parse_persons(html: str) -> dict[str, dict]:
    """Jockey, trainer and carried weight per horse number from the
    result table, kept beside the result block (2026-12-02, jockey-habit
    research). The 斤量 column rides along (2026-12-03): the weight a
    horse actually carried is published only in this table, and the
    research archive merges it into each finisher for the learning-data
    foundation. The result block itself keeps the pack shape."""
    out: dict[str, dict] = {}
    clean = _clean
    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception:
        return out
    for tb in soup.find_all("table"):
        head = None
        for tr in tb.find_all("tr"):
            cells = [re.sub(r"\s+", "", clean(c.get_text(" ", strip=True))) for c in tr.find_all(["th", "td"])]
            if head is None:
                if any("馬番" in c for c in cells) and any("騎手" in c for c in cells):
                    head = cells
                continue
            tds = tr.find_all("td")
            if not tds:
                continue
            vals = [clean(td.get_text(" ", strip=True)) for td in tds]
            def at(key):
                for i, h in enumerate(head):
                    if key in h and i < len(vals):
                        return vals[i]
                return ""
            m = re.search(r"\d+", at("馬番"))
            if not m:
                continue
            jk = re.sub(r"^[▲△☆◇★]+\s*", "", at("騎手")).strip()
            tn = re.sub(r"^\[[^\]]*\]\s*", "", at("調教師") or at("厩舎")).strip()
            rec = {k: v for k, v in (("jockey", jk), ("trainer", tn)) if v}
            wm = re.search(r"\d+(?:\.\d+)?", at("斤量"))
            if wm:
                try:
                    rec["carriedWeight"] = float(wm.group())
                except ValueError:
                    pass
            if rec:
                out[m.group()] = rec
        if out:
            break
    return out


_META: dict[int, dict] = {}


def parse_race_meta(html: str) -> dict:
    """Title, distance, surface, weather and going from the result page
    header, kept beside the result block (2026-12-02, 展開予想 study;
    title added 2026-12-03 for the learning-data foundation — the
    research archive spreads raceMeta into each archived race)."""
    out: dict = {}
    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception:
        return out
    # Race title: the header name box (RaceName on the shutuba lane's
    # pages, Race_Name in the current RaceList_NameBox), else the
    # document title. Result pages are titled "<レース名> 結果・払戻 |
    # ..." on both JRA and NAR (verified live 2026-12-03); only that
    # exact form is trusted, never a generic page title.
    title = ""
    h1 = soup.find("h1", class_="RaceName") or \
        soup.find(["h1", "dt", "dd"], class_="Race_Name")
    if h1:
        title = _clean(h1.get_text(" ", strip=True))
    if not title and soup.title:
        raw = _clean(soup.title.get_text(" ", strip=True))
        if " 結果・払戻" in raw:
            title = raw.split(" 結果・払戻")[0].strip()
    if title:
        out["title"] = title
    rd = soup.find("div", class_="RaceData01") or soup.find("div", class_="RaceData")
    text = _clean(rd.get_text(" ", strip=True)) if rd else ""
    if not text:
        body = _clean(soup.get_text(" ", strip=True))
        m = re.search(r"(?:芝|ダ)[^\n]{0,60}(?:天候|馬場)[^\n]{0,40}", body)
        text = m.group() if m else ""
    m = re.search(r"(芝|ダート|ダ|障)\s*(?:[右左直外内]\S*\s*)?(\d{3,4})\s*m", text) or re.search(r"(芝|ダート|ダ|障)(\d{3,4})", text)
    if m:
        out["surface"] = {"芝": "芝", "ダート": "ダート", "ダ": "ダート", "障": "障害"}[m.group(1)]
        out["distance"] = int(m.group(2))
    mw = re.search(r"天候\s*[:：]\s*(\S+)", text)
    mc = re.search(r"馬場\s*[:：]\s*(\S+)", text)
    if mw:
        out["weather"] = mw.group(1)
    if mc:
        c = mc.group(1)
        out["condition"] = {"稍": "稍重", "不": "不良"}.get(c, c)
    return out


def has_finisher_evidence(html: str) -> bool:
    """結果表の中に「確定した着順」を持つ行が1行でもあるか。

    地方（nar.netkeiba.com）の結果ページは未発走でも出馬表形式の
    表（着順・馬番・馬名の見出し付き）を返すため、表の有無だけでは
    未掲載とパース失敗を切り分けられない（2026-12-13 修理：
    未発走の地方全レースが parse-empty で failed になり、ジョブが
    毎回失敗扱いになっていた）。着順列に数字が入った行が1つも
    無ければ、まだ結果が出ていない＝未掲載として扱う。"""
    if not html:
        return False
    soup = BeautifulSoup(html, "html.parser")
    for tb in soup.find_all("table"):
        headers: list[str] = []
        i_fin = -1
        for tr in tb.find_all("tr")[:4]:
            vals = [re.sub(r"\s+", "", _clean(c.get_text(" ", strip=True)))
                    for c in tr.find_all(["th", "td"])]
            if any("着順" in v for v in vals) \
                    and any("馬番" in v for v in vals) \
                    and any("馬名" in v for v in vals):
                headers = vals
                for i, v in enumerate(headers):
                    if "着順" in v:
                        i_fin = i
                        break
                break
        if not headers or i_fin < 0:
            continue
        for tr in tb.find_all("tr"):
            tds = tr.find_all("td")
            if not tds or i_fin >= len(tds):
                continue
            cell = _clean(tds[i_fin].get_text(" ", strip=True))
            if re.fullmatch(r"\d{1,2}", cell or ""):
                return True
        return False
    return False


def classify_page(html: str) -> tuple[str, dict | None, str | None]:
    """取得済み HTML の状態判定（純関数・テスト対象）。"""
    if not has_result_table(html):
        return "pending", None, "result-not-published"
    result = parse_result_html(html)
    if result is not None:
        _PERSONS[id(result)] = parse_persons(html)
        _META[id(result)] = parse_race_meta(html)
    if result is None:
        if not has_finisher_evidence(html):
            # 結果表の枠はあるが着順が1行も入っていない＝未発走・
            # 結果未掲載。パース失敗ではないので pending に倒す。
            return "pending", None, "result-not-published"
        return "failed", None, "parse-empty: result table present " \
                               "but fewer than 3 finishers parsed"
    if result.get("status") == "確定":
        return "settled", result, None
    return "provisional", result, None


def collect_race(session, rid: str, circuit: str) -> tuple[str, dict | None, str | None, str | None]:
    """1レース分の結果取得。戻り値：(state, result, error, source_url)。

    URL候補（地方は PC → SP の順）を試し、結果表を含むページが
    取れた時点で確定する。どの候補でもページ自体は取れたが
    結果表が無い場合は pending。全候補が通信エラーの場合だけ
    failed（最後のエラーを名前つきで返す）。"""
    last_error: str | None = None
    saw_page = False
    for url in result_urls(rid, circuit):
        try:
            html = fetch(session, url)
        except ResultsError as exc:
            last_error = str(exc)
            continue
        saw_page = True
        describe_tables(html, f"result {rid} ({url})")
        state, result, reason = classify_page(html)
        if state in ("settled", "provisional"):
            return state, result, None, url
        if state == "failed":
            return state, None, reason, url
        # pending はこの URL では未掲載。次の候補（地方 SP）も
        # 確認してから pending と確定する。
    if saw_page:
        return "pending", None, "result-not-published", None
    return "failed", None, last_error or "fetch failed", None


# ------------------------------------------------------------------
# 出力（チェックポイント：レースごとに書き直す）
# ------------------------------------------------------------------

def build_payload(date: str, races: dict[str, dict]) -> dict:
    summary = {"settled": [], "provisional": [], "pending": [],
               "failed": []}
    for pack_id, entry in races.items():
        summary[entry["state"]].append(pack_id)
    for key in summary:
        summary[key].sort()
    return {
        "date": date,
        "source": "netkeiba-direct",
        "fetchedAt": datetime.now(JST).isoformat(timespec="seconds"),
        "races": races,
        "summary": summary,
    }


def write_payload(out_path: Path, date: str, races: dict[str, dict]) -> None:
    payload = build_payload(date, races)
    tmp = out_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    tmp.replace(out_path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True,
                        help="対象日 YYYY-MM-DD")
    parser.add_argument("--out-root", required=True,
                        help="出力先ルート（<out-root>/<date>.json）")
    parser.add_argument("--race-ids",
                        help="カンマ区切りの netkeiba race_id（任意）")
    parser.add_argument("--circuits", default="jra,nar")
    parser.add_argument("--delay-sec", type=float, default=0.7)
    args = parser.parse_args()

    session = login()
    targets = resolve_targets(session, args)
    if not targets:
        log(f"no target races for {args.date}")
        return 1
    log(f"targets: {len(targets)} races for {args.date}")

    out_root = Path(args.out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    out_path = out_root / f"{args.date}.json"

    races: dict[str, dict] = {}
    if out_path.is_file():
        try:
            prev = json.loads(out_path.read_text(encoding="utf-8"))
            if prev.get("date") == args.date:
                races = prev.get("races") or {}
        except Exception:
            races = {}

    failed = 0
    for rid, circuit in targets:
        pack_id, venue = pack_race_id(args.date, rid, circuit)
        prev_entry = races.get(pack_id)
        if prev_entry and prev_entry.get("state") == "settled":
            # 確定済みは取り直さない（結果は確定後に変わらない。
            # 公式側との突き合わせは取り込み側の仕事）。
            continue
        state, result, error, source_url = collect_race(
            session, rid, circuit)
        # jockey/trainer go beside the result (the result block keeps the
        # pack shape): {horseNumber: {"jockey", "trainer"}}
        persons = _PERSONS.pop(id(result), {}) if result is not None else {}
        race_meta = _META.pop(id(result), {}) if result is not None else {}
        entry: dict[str, Any] = {
            "netkeibaRaceId": rid,
            "circuit": circuit,
            "track": venue,
            "raceNumber": int(rid[-2:]),
            "state": state,
            "result": result,
            "error": error,
            "sourceUrl": source_url,
            "fetchedAt": datetime.now(JST).isoformat(timespec="seconds"),
        }
        if persons:
            entry["persons"] = persons
        if race_meta:
            entry["raceMeta"] = race_meta
        if venue is None:
            entry["venueUnresolved"] = True
        races[pack_id] = entry
        write_payload(out_path, args.date, races)
        if state == "failed":
            failed += 1
            log(f"FAILED {pack_id} ({rid}): {error}")
        else:
            log(f"{state}: {pack_id} ({rid})")
        time.sleep(args.delay_sec)

    payload = build_payload(args.date, races)
    s = payload["summary"]
    log(f"done: settled={len(s['settled'])} "
        f"provisional={len(s['provisional'])} "
        f"pending={len(s['pending'])} failed={len(s['failed'])}")
    if s["pending"]:
        log(f"pending (not failures): {', '.join(s['pending'])}")
    if s["failed"]:
        log(f"failed: {', '.join(s['failed'])}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
