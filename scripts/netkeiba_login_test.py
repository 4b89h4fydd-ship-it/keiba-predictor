#!/usr/bin/env python3
"""netkeiba ログインテスト（GitHub Actions からの直接取得が可能かの確認専用）。

Secrets NETKEIBA_ID / NETKEIBA_PASSWORD を環境変数で受け取り、
1. ログインフォームへ POST してセッションを得る
2. ログイン状態でしか見えない目印（ログアウトリンク等）を確認する
3. プレミアム側ページ（プロ予想詳細）を1ページだけ取得し、値が読めるか確認する

認証情報・Cookie の中身は一切出力しない。結果は PASS/FAIL と理由だけを出す。
"""
import os
import re
import sys

import requests

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
LOGIN_URL = "https://regist.netkeiba.com/"
TOP_URL = "https://www.netkeiba.com/"
# プロ予想詳細（馬場適正指数のページ）。2026-11-29 金沢1R（保存材料で実在確認済み）。
PREMIUM_URL = (
    "https://nar.netkeiba.com/yoso/yoso_pro_opinion_detail.html"
    "?race_id=202646112901&yosoka_id=20"
)


def main() -> int:
    login_id = os.environ.get("NETKEIBA_ID", "")
    password = os.environ.get("NETKEIBA_PASSWORD", "")
    if not login_id or not password:
        print("FAIL: secrets NETKEIBA_ID / NETKEIBA_PASSWORD が未設定")
        return 1

    s = requests.Session()
    s.headers.update({"User-Agent": UA})

    # ログインページを先に開いて初期Cookieを得る
    try:
        s.get("https://regist.netkeiba.com/?pid=login", timeout=30)
        resp = s.post(
            LOGIN_URL,
            data={
                "pid": "login",
                "action": "auth",
                "rtn_url": "",
                "login_id": login_id,
                "pswd": password,
            },
            timeout=30,
            allow_redirects=True,
        )
    except requests.RequestException as e:
        print(f"FAIL: ログインPOSTで通信エラー ({type(e).__name__})")
        return 1
    print(f"login POST status: {resp.status_code}")

    # ログイン状態の確認：トップページにログアウト導線があるか
    try:
        top = s.get(TOP_URL, timeout=30)
    except requests.RequestException as e:
        print(f"FAIL: トップ取得で通信エラー ({type(e).__name__})")
        return 1
    html = top.text
    signals = []
    if "logout" in html or "ログアウト" in html:
        signals.append("logout-link")
    if "mypage" in html or "マイページ" in html:
        signals.append("mypage-link")
    if 'name="login_id"' in html and "ログアウト" not in html:
        print("FAIL: トップにログインフォームが出たまま（ログインできていない）")
        return 1
    if not signals:
        print("FAIL: ログイン状態の目印が見つからない")
        return 1
    print(f"login state signals: {', '.join(signals)}")

    # プレミアム側ページが読めるか
    try:
        prem = s.get(PREMIUM_URL, timeout=30)
    except requests.RequestException as e:
        print(f"FAIL: プレミアムページ取得で通信エラー ({type(e).__name__})")
        return 1
    body = prem.text
    nums = len(re.findall(r"\d+\.\d", body))
    has_index_word = ("適正" in body) or ("指数" in body)
    print(f"premium page status: {prem.status_code}, bytes: {len(body)}, numeric tokens: {nums}, index words: {has_index_word}")
    if prem.status_code != 200 or len(body) < 5000:
        print("FAIL: プレミアムページが読めていない")
        return 1
    if 'name="login_id"' in body:
        print("FAIL: プレミアムページでログインフォームが出た（セッションが届いていない）")
        return 1

    print("PASS: GitHub Actions から netkeiba にログインしてページ取得できた")
    return 0


if __name__ == "__main__":
    sys.exit(main())
