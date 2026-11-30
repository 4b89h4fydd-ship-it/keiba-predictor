"""Unit and workflow regression coverage for the SQLite/history repair boundary.

Uses ephemeral SQLite and synthetic payloads; never rewrites user race data.
"""
from __future__ import annotations

import sqlite3
import types
import unittest
from pathlib import Path

from scripts.arvexq_sqlite_runtime_guard import install, install_app_compat

ROOT = Path(__file__).resolve().parents[1]


class SqliteHistorySyncTests(unittest.TestCase):
    def test_short_and_long_timeouts_both_preserved(self):
        original = sqlite3.connect
        try:
            install(1.0)
            with sqlite3.connect(":memory:", timeout=0.01) as db:
                self.assertGreaterEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], 1000)
            with sqlite3.connect(":memory:", timeout=3.0) as db:
                self.assertGreaterEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], 3000)
        finally:
            sqlite3.connect = original

    def test_legacy_result_symbol_is_only_initialized_when_absent(self):
        obj = types.SimpleNamespace()
        install_app_compat(obj)
        self.assertIsNone(obj.last3f)
        obj.last3f = "existing"
        install_app_compat(obj)
        self.assertEqual(obj.last3f, "existing")

    def test_unused_hourly_history_workflow_is_removed(self):
        self.assertFalse((ROOT / ".github/workflows/arvexq-history-sync.yml").exists())
        # Preserve the standalone repair logic and race protection for research.
        repair = (ROOT / "scripts/arvexq_history_repair.py").read_text(encoding="utf-8")
        self.assertIn("changed_ids: set[str] = set()", repair)
        self.assertIn("if merged != original:", repair)
        self.assertIn("if rid in changed_ids", repair)
        self.assertIn('"repaired_count": len(changed_ids)', repair)

    def test_changed_history_sync_preserves_original_preoff_prediction(self):
        from datetime import datetime
        from arvexq.prediction.prerace_archive import JST
        from scripts.arvexq_protect_sync import guard, verify_published
        race_id = "nar-2026-10-10-大井-01"
        lock = {
            "raceId": race_id, "raceDate": "2026-10-10",
            "capturedAtEpoch": int(datetime(2026, 10, 10, 8, 0, tzinfo=JST).timestamp()),
            "horses": [{"horseNumber": 1, "mark": "◎"},
                       {"horseNumber": 2, "mark": "○"}],
            "frozen": True,
        }
        old = {"id": race_id, "date": "2026-10-10", "startTime": "13:00",
               "preRacePrediction": lock,
               "preRaceBet": {"fixedAt": "2026-10-10T08:00:00+09:00",
                              "decision": "見送り", "items": []}}
        changed = {"id": race_id, "date": old["date"], "startTime": old["startTime"],
                   "result": {"status": "確定"}}
        payload = guard({"details": [changed]}, read=lambda base, rid: old, base="https://unit.invalid")
        published = payload["details"][0]
        self.assertEqual(published["preRacePrediction"], lock)
        self.assertEqual(published["preRaceBet"], old["preRaceBet"])
        self.assertEqual(published["result"]["status"], "確定")
        self.assertEqual(verify_published(payload, base="https://unit.invalid",
                           read=lambda base, rid: published), [race_id])
        with self.assertRaisesRegex(RuntimeError, "D1_SEAL_POST_VERIFY_MISMATCH"):
            verify_published(payload, base="https://unit.invalid",
                             read=lambda base, rid: changed)

    def test_old_frozen_feature_hash_is_preserved_but_not_trained(self):
        # A legacy D1 race may contain genuine historical feature bytes with
        # a hash from an older serializer. Enriching results or career history
        # must not forge a fresh featureHash or overwrite the pre-off forecast.
        from arvexq.prediction.mass_feature_snapshot import _stable_hash
        from arvexq.ingest.career_transport import pack_detail
        from arvexq.prediction.mass_training_store import frozen_training_rows_from_detail
        frozen = {
            "raceId": "nar-2026-09-15-園田-03", "date": "2026-09-15",
            "horseCount": 1, "rows": [{"horseNumber": 1, "features": {"pace": .6}}]
        }
        frozen["featureHash"] = _stable_hash(frozen)
        original_hash = frozen["featureHash"]
        # Simulate old historical source rows differing from their declared hash.
        frozen["rows"][0]["features"]["pace"] = .7
        prediction = {"modelVersion": "frozen-before-off", "horseNumber": 1}
        detail = {
            "id": frozen["raceId"], "date": frozen["date"], "circuit": "地方",
            "horses": [{"horseNumber": 1, "name": "保存馬"}],
            "preRacePrediction": prediction,
            "massFeatureSnapshot": frozen, "massFeatureHash": original_hash,
            "result": {"status": "確定", "finishers": [{"horseNumber": 1, "finish": 1}]}
        }
        with self.assertRaisesRegex(ValueError, "origin hash mismatch"):
            pack_detail(detail)
        saved = pack_detail(detail, preserve_unverified_legacy=True)
        self.assertEqual(saved["preRacePrediction"], prediction)
        self.assertEqual(saved["massFeatureHash"], original_hash)
        self.assertEqual(saved["massFeatureArchive"]["featureHash"], original_hash)
        self.assertIs(saved["massFeatureArchive"]["originHashVerified"], False)
        self.assertEqual(saved["massFeatureArchive"]["originStatus"],
                         "legacy-unverified-not-for-training")
        self.assertEqual(frozen_training_rows_from_detail(saved), [])


if __name__ == "__main__":
    unittest.main()
