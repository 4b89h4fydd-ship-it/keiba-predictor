#!/usr/bin/env python3
"""netkeiba_direct_collect のペーシング（適応型レート制限と
馬ページ並列先取り）の単体テスト。

ネットワークには出ない：モジュール内の fetch をスタブに
差し替えて DayCollector._prefetch_db を実走させ、並列度や
間隔の適応を変えても取得結果（db_cache の中身）が変わら
ないこと、制限シグナルで減速すること、並列版が速いことを
確認する。

実行: python3 -m unittest test_netkeiba_collect_pacing -v
"""
import importlib.util
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
_script = HERE.parent / "scripts" / "netkeiba_direct_collect.py"
if not _script.exists():
    _script = HERE / "netkeiba_direct_collect.py"
spec = importlib.util.spec_from_file_location(
    "netkeiba_direct_collect", _script)
nk = importlib.util.module_from_spec(spec)
sys.modules["netkeiba_direct_collect"] = nk
spec.loader.exec_module(nk)

import requests  # noqa: E402


def _parser(html):
    return {"page": html}


def _jobs(count):
    kinds = ("result", "ped", "horse", "mare")
    return [(kinds[i % len(kinds)], f"h{i:04d}", _parser, None)
            for i in range(count)]


def _collector(workers, limiter, tmp):
    collector = nk.DayCollector(
        requests.Session(), "2026-12-03", Path(tmp), 0.0,
        ("details", "profiles"), cache_dir=None, workers=workers)
    collector.rate_limiter = limiter
    return collector


class _StubFetch:
    """URL から決定的な本文を返す fetch スタブ。

    failures は {URL断片: 例外メッセージ}。latency は取得に
    かかる時間の模擬（秒）。
    """

    def __init__(self, latency=0.0, failures=None):
        self.latency = latency
        self.failures = failures or {}
        self.calls = []

    def __call__(self, session, url, **kw):
        self.calls.append(url)
        if self.latency:
            time.sleep(self.latency)
        for needle, message in self.failures.items():
            if needle in url:
                raise nk.CollectError(message)
        return f"html:{url}"


class RateLimiterTest(unittest.TestCase):
    def test_success_streak_decreases_interval_to_floor(self):
        limiter = nk.RateLimiter(
            0.35, min_interval=0.15, success_window=10)
        for _ in range(10):
            limiter.report_success()
        self.assertAlmostEqual(limiter.interval, 0.315)
        for _ in range(200):
            limiter.report_success()
        self.assertAlmostEqual(limiter.interval, 0.15)

    def test_restriction_failure_doubles_and_caps(self):
        limiter = nk.RateLimiter(
            0.35, max_interval=1.4, restriction_lock_threshold=99)
        limiter.report_failure(restriction=True)
        self.assertAlmostEqual(limiter.interval, 0.7)
        limiter.report_failure(restriction=True)
        self.assertAlmostEqual(limiter.interval, 1.4)
        limiter.report_failure(restriction=True)
        self.assertAlmostEqual(limiter.interval, 1.4)

    def test_soft_failure_widens_slightly(self):
        limiter = nk.RateLimiter(0.4, max_interval=10.0)
        limiter.report_failure(restriction=False)
        self.assertAlmostEqual(limiter.interval, 0.5)

    def test_restriction_lock_floors_interval(self):
        limiter = nk.RateLimiter(
            0.2, min_interval=0.05, max_interval=2.0,
            success_window=5, restriction_lock_threshold=3,
            restriction_lock_floor=1.0)
        for _ in range(3):
            limiter.report_failure(restriction=True)
        self.assertGreaterEqual(limiter.interval, 1.0)
        # ロック後は成功が続いても床より縮まない
        for _ in range(50):
            limiter.report_success()
        self.assertGreaterEqual(limiter.interval, 1.0)

    def test_restriction_classification(self):
        self.assertTrue(nk._is_restriction_error(nk.CollectError(
            "PREMIUM_ACCESS_DENIED: HTTP 403: https://db.netkeiba.com/")))
        self.assertTrue(nk._is_restriction_error(nk.CollectError(
            "HTTP 429: https://db.netkeiba.com/")))
        self.assertTrue(nk._is_restriction_error(nk.CollectError(
            "SESSION_EXPIRED: nkauth cookie is no longer present")))
        self.assertFalse(nk._is_restriction_error(nk.CollectError(
            "404: https://db.netkeiba.com/")))
        self.assertFalse(nk._is_restriction_error(nk.CollectError(
            "fetch failed: https://db.netkeiba.com/ (timeout)")))


class PrefetchDbTest(unittest.TestCase):
    def setUp(self):
        self._orig_fetch = nk.fetch

    def tearDown(self):
        nk.fetch = self._orig_fetch

    def _run(self, workers, limiter, stub, jobs):
        nk.fetch = stub
        with tempfile.TemporaryDirectory() as tmp:
            collector = _collector(workers, limiter, tmp)
            started = time.monotonic()
            collector._prefetch_db(jobs)
            elapsed = time.monotonic() - started
            return dict(collector.db_cache), elapsed

    def test_parallel_matches_pinned_and_is_faster(self):
        jobs = _jobs(120)
        stub = _StubFetch(latency=0.01)
        pinned = nk.RateLimiter(0.04, min_interval=0.04,
                                max_interval=0.04)
        cache_a, time_a = self._run(3, pinned, stub, jobs)
        adaptive = nk.RateLimiter(0.04, min_interval=0.008,
                                  max_interval=0.5, success_window=20)
        cache_b, time_b = self._run(6, adaptive, stub, jobs)
        # 並列度と適応を変えても取得結果は完全に一致する
        self.assertEqual(cache_a, cache_b)
        self.assertEqual(len(cache_b), len(jobs))
        self.assertTrue(all(v is not None for v in cache_b.values()))
        # 適応で間隔が縮み、固定間隔より速く終わる
        self.assertLess(adaptive.interval, 0.04)
        self.assertLess(time_b, time_a)

    def test_restriction_backs_off_and_records_failures(self):
        jobs = _jobs(12)
        stub = _StubFetch(failures={
            "": "PREMIUM_ACCESS_DENIED: HTTP 403: stub"})
        limiter = nk.RateLimiter(0.05, min_interval=0.01,
                                 max_interval=0.3,
                                 restriction_lock_floor=0.25)
        cache, _elapsed = self._run(6, limiter, stub, jobs)
        # 失敗は従来どおり None として記録される（捏造しない）
        self.assertEqual(len(cache), len(jobs))
        self.assertTrue(all(v is None for v in cache.values()))
        # 制限シグナルで減速し、ロックの床まで広がっている
        self.assertGreaterEqual(limiter.interval, 0.25)

    def test_circuit_breaker_opens_and_stops_fetching(self):
        jobs = _jobs(25)
        stub = _StubFetch(failures={"": "HTTP 403: stub"})
        nk.fetch = stub
        limiter = nk.RateLimiter(0.01, min_interval=0.005,
                                 max_interval=0.05)
        with tempfile.TemporaryDirectory() as tmp:
            collector = _collector(6, limiter, tmp)
            collector._prefetch_db(jobs)
            # 失敗25件・成功0 → バッチ境界でブレーカーが開く
            self.assertTrue(collector._db_breaker_is_open())
            calls_after_first = len(stub.calls)
            self.assertGreater(calls_after_first, 0)
            # 次のバッチは取得せず、失敗として記録だけされる
            more = [(k, f"x{i:04d}", _parser, None)
                    for i, k in enumerate(
                        ("result", "ped", "horse", "mare",
                         "result", "ped", "horse", "mare",
                         "result", "ped"))]
            collector._prefetch_db(more)
            self.assertEqual(len(stub.calls), calls_after_first)
            self.assertEqual(len(collector.db_cache), 35)
            self.assertTrue(all(
                v is None for v in collector.db_cache.values()))
            # 逐次経路（_get_db）も取得しない
            self.assertIsNone(
                collector._get_db("result", "h9999", _parser))
            self.assertEqual(len(stub.calls), calls_after_first)

    def test_circuit_breaker_stays_closed_with_successes(self):
        jobs = _jobs(30)
        stub = _StubFetch(failures={
            "h000": "PREMIUM_ACCESS_DENIED: HTTP 403: stub",
            "h001": "fetch failed: stub (timeout)"})
        nk.fetch = stub
        limiter = nk.RateLimiter(0.01, min_interval=0.005,
                                 max_interval=0.05,
                                 restriction_lock_threshold=99)
        with tempfile.TemporaryDirectory() as tmp:
            collector = _collector(6, limiter, tmp)
            collector._prefetch_db(jobs)
            # 成功が混ざっているので開かない
            self.assertFalse(collector._db_breaker_is_open())
            calls = len(stub.calls)
            more = [(k, f"y{i:04d}", _parser, None)
                    for i, k in enumerate(
                        ("result", "ped", "horse", "mare",
                         "result"))]
            collector._prefetch_db(more)
            self.assertGreater(len(stub.calls), calls)

    def test_prefetch_log_includes_last_error(self):
        jobs = _jobs(6)
        stub = _StubFetch(failures={"": "HTTP 403: stub"})
        nk.fetch = stub
        limiter = nk.RateLimiter(0.01, min_interval=0.005,
                                 max_interval=0.05)
        lines = []
        orig_log = nk.log
        nk.log = lines.append
        try:
            with tempfile.TemporaryDirectory() as tmp:
                collector = _collector(6, limiter, tmp)
                collector._prefetch_db(jobs)
        finally:
            nk.log = orig_log
        prefetch_lines = [l for l in lines
                          if l.startswith("prefetch:")]
        self.assertTrue(prefetch_lines)
        self.assertTrue(any(
            "last_error" in l and "HTTP 403" in l
            for l in prefetch_lines))

    def test_mixed_failures_keep_successes(self):
        jobs = _jobs(30)
        stub = _StubFetch(failures={
            "h000": "PREMIUM_ACCESS_DENIED: HTTP 403: stub",
            "h001": "fetch failed: stub (timeout)"})
        limiter = nk.RateLimiter(0.02, min_interval=0.005,
                                 max_interval=0.3, success_window=10,
                                 restriction_lock_threshold=99)
        cache, _elapsed = self._run(6, limiter, stub, jobs)
        failed = [k for k, v in cache.items() if v is None]
        self.assertEqual(len(failed), 20)  # h000x 10件 + h001x 10件
        self.assertEqual(
            sum(1 for v in cache.values() if v is not None), 10)


class RotateTargetsTest(unittest.TestCase):
    def _targets(self):
        out = []
        for venue, count in (("45", 3), ("48", 2), ("50", 1)):
            for i in range(count):
                out.append((f"2026{venue}{i + 1:06d}", "nar"))
        return out

    def test_rotation_interleaves_venues(self):
        targets = self._targets()
        rotated = nk._rotate_targets_by_venue(targets)
        # 集合は変わらない
        self.assertEqual(sorted(rotated), sorted(targets))
        # 先頭は各会場から1レースずつ
        self.assertEqual([r[4:6] for r, _ in rotated[:3]],
                         ["45", "48", "50"])
        # 会場内の順序は保たれる
        for venue in ("45", "48", "50"):
            self.assertEqual(
                [r for r, _ in rotated if r[4:6] == venue],
                [r for r, _ in targets if r[4:6] == venue])

    def test_rotation_single_venue_is_identity(self):
        targets = [(f"202645{i + 1:06d}", "nar") for i in range(4)]
        self.assertEqual(
            nk._rotate_targets_by_venue(targets), targets)


if __name__ == "__main__":
    unittest.main()
