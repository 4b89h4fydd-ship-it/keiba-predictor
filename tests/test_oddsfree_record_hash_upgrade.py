"""Record-hash qualification for the odds-free upgrade.

Since the record-hash extension (2026-11-30), a publication on
the materials-only lane stamps the hash of the day record it
scored (preparedMeta.rewritePublish.oddsfreeNar / oddsfreeJra
"recordHash"). The odds-free upgrade — the one full-rebuild
freeze exception — then qualifies not only a publication with
no applied stamp (the original day-ahead adoption case) but
also a stamped publication whose CURRENT day record hashes
differently: a replaced record (corrected materials) re-issues
the race exactly once, because the re-issue stamps the new
hash. A stamp with no recorded hash (every publication issued
before record hashing existed) counts as differing, so it
qualifies once and never again.

The hashed payload is the record portion the lane consumes:
field + signals for both circuits, plus feat for NAR only
(the JRA lane never reads feat; the NAR lane does).

Train-fingerprint extension (2026-11-30, later the same day):
the stamp also carries "trainFingerprint", the fingerprint of
the training set the lane's day model actually learned from.
A stamp whose fingerprint differs from the current one (a
replaced dataset.json) qualifies once, exactly like a changed
record; a stamp with no fingerprint (every publication issued
before fingerprinting existed) counts as differing, so it
qualifies once and never again, because the re-issue stamps
the current fingerprint alongside the record hash.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo

from scripts.arvexq_rewrite_publish import (
    _oddsfree_current_record_hash,
    _oddsfree_record_hash,
    _oddsfree_upgrade_info)

JST = ZoneInfo("Asia/Tokyo")
NOW = datetime(2026, 11, 30, 10, 0, tzinfo=JST)
DATE = "2026-11-30"
JRA_RID = f"jra-{DATE}-東京-12"
NAR_RID = f"nar-{DATE}-大井-12"


def _record(rid, segment, press=10, feat_starts=5):
    return {
        "race_id": rid, "date": DATE, "segment": segment,
        "field": [1, 2, 3],
        "signals": {
            "1": {"press_all": press, "pace_c3_pct": 0.5},
            "2": {"press_all": 5, "pace_c3_pct": 0.4},
            "3": {"press_all": 3, "pace_c3_pct": 0.3}},
        "feat": {"1": {"venue_starts": feat_starts}},
    }


def _detail(rid, stamp_key=None, stamp=None):
    marker = {"publishedAt": "2026-11-30T08:18:06+09:00",
              "firstPublishedAt": "2026-11-29T22:25:19+09:00",
              "abilityLane": "v8-elo-speed2"}
    if stamp_key is not None:
        marker[stamp_key] = stamp
    return {"id": rid, "date": DATE,
            "title": "3歳以上1勝クラス", "surface": "芝",
            "preparedMeta": {"rewritePublish": marker}}


def _jra_info(detail, records):
    with patch("arvexq.prediction.oddsfree_jra.load_day_records",
               return_value=records):
        return _oddsfree_upgrade_info(detail, NOW)


def _nar_info(detail, records):
    with patch("arvexq.prediction.oddsfree_nar.load_day_records",
               return_value=records):
        return _oddsfree_upgrade_info(detail, NOW)


class RecordHashTests(TestCase):
    def test_hash_is_stable_under_key_order(self):
        rec = _record(JRA_RID, "jra")
        shuffled = {"signals": rec["signals"], "feat": rec["feat"],
                    "field": rec["field"], "segment": "jra",
                    "date": DATE, "race_id": JRA_RID}
        self.assertEqual(_oddsfree_record_hash("jra", rec),
                         _oddsfree_record_hash("jra", shuffled))

    def test_jra_hash_ignores_feat_but_tracks_signals(self):
        base = _record(JRA_RID, "jra")
        feat_only = _record(JRA_RID, "jra", feat_starts=6)
        signals = _record(JRA_RID, "jra", press=22)
        self.assertEqual(_oddsfree_record_hash("jra", base),
                         _oddsfree_record_hash("jra", feat_only))
        self.assertNotEqual(_oddsfree_record_hash("jra", base),
                            _oddsfree_record_hash("jra", signals))

    def test_nar_hash_tracks_feat(self):
        base = _record(NAR_RID, "nar")
        feat_only = _record(NAR_RID, "nar", feat_starts=6)
        self.assertNotEqual(_oddsfree_record_hash("nar", base),
                            _oddsfree_record_hash("nar", feat_only))

    def test_unreadable_record_hashes_to_none(self):
        self.assertIsNone(_oddsfree_record_hash("jra", None))
        self.assertIsNone(_oddsfree_record_hash("jra", "nope"))
        self.assertIsNone(_oddsfree_record_hash("xxx", {}))


class UpgradeQualificationTests(TestCase):
    def test_matching_hash_does_not_qualify(self):
        rec = _record(JRA_RID, "jra")
        probe = _jra_info(_detail(JRA_RID, "oddsfreeJra",
                                  {"applied": True}), {JRA_RID: rec})
        stamp = {"applied": True,
                 "recordHash": _oddsfree_record_hash("jra", rec),
                 "trainFingerprint": probe["trainFingerprint"]}
        detail = _detail(JRA_RID, "oddsfreeJra", stamp)
        self.assertIsNone(_jra_info(detail, {JRA_RID: rec}))

    def test_legacy_stamp_without_fingerprint_qualifies_once(self):
        rec = _record(JRA_RID, "jra")
        stamp = {"applied": True,
                 "recordHash": _oddsfree_record_hash("jra", rec)}
        detail = _detail(JRA_RID, "oddsfreeJra", stamp)
        info = _jra_info(detail, {JRA_RID: rec})
        self.assertIsNotNone(info)
        self.assertEqual(info["previousRecordHash"],
                         _oddsfree_record_hash("jra", rec))
        self.assertTrue(info["trainChanged"])
        self.assertIsNone(info["previousTrainFingerprint"])
        restamped = _detail(JRA_RID, "oddsfreeJra", {
            "applied": True, "recordHash": info["recordHash"],
            "trainFingerprint": info["trainFingerprint"]})
        self.assertIsNone(_jra_info(restamped, {JRA_RID: rec}))

    def test_changed_record_qualifies_exactly_once(self):
        old_rec = _record(JRA_RID, "jra", press=8)
        new_rec = _record(JRA_RID, "jra", press=22)
        stamp = {"applied": True,
                 "recordHash": _oddsfree_record_hash("jra", old_rec)}
        detail = _detail(JRA_RID, "oddsfreeJra", stamp)
        info = _jra_info(detail, {JRA_RID: new_rec})
        self.assertIsNotNone(info)
        self.assertTrue(info["recordChanged"])
        self.assertEqual(info["previousRecordHash"],
                         _oddsfree_record_hash("jra", old_rec))
        self.assertEqual(info["recordHash"],
                         _oddsfree_record_hash("jra", new_rec))
        # The re-issued pack stamps the new hash and the current
        # train fingerprint: no second fire.
        restamped = _detail(JRA_RID, "oddsfreeJra", {
            "applied": True, "recordHash": info["recordHash"],
            "trainFingerprint": info["trainFingerprint"]})
        self.assertIsNone(_jra_info(restamped, {JRA_RID: new_rec}))

    def test_unrecorded_hash_qualifies_exactly_once(self):
        rec = _record(JRA_RID, "jra")
        detail = _detail(JRA_RID, "oddsfreeJra", {"applied": True})
        info = _jra_info(detail, {JRA_RID: rec})
        self.assertIsNotNone(info)
        self.assertTrue(info["recordChanged"])
        self.assertIsNone(info["previousRecordHash"])
        restamped = _detail(JRA_RID, "oddsfreeJra", {
            "applied": True, "recordHash": info["recordHash"],
            "trainFingerprint": info["trainFingerprint"]})
        self.assertIsNone(_jra_info(restamped, {JRA_RID: rec}))

    def test_no_stamp_still_qualifies_as_adoption(self):
        rec = _record(JRA_RID, "jra")
        info = _jra_info(_detail(JRA_RID), {JRA_RID: rec})
        self.assertIsNotNone(info)
        self.assertFalse(info["recordChanged"])
        self.assertEqual(info["recordHash"],
                         _oddsfree_record_hash("jra", rec))

    def test_missing_record_never_qualifies(self):
        detail = _detail(JRA_RID, "oddsfreeJra", {"applied": True})
        self.assertIsNone(_jra_info(detail, {}))
        self.assertIsNone(_jra_info(detail, None))
        self.assertIsNone(_jra_info(
            detail, {f"jra-{DATE}-東京-11": _record(
                f"jra-{DATE}-東京-11", "jra")}))

    def test_nar_changed_record_qualifies(self):
        old_rec = _record(NAR_RID, "nar", press=8)
        new_rec = _record(NAR_RID, "nar", press=22)
        stamp = {"applied": True,
                 "recordHash": _oddsfree_record_hash("nar", old_rec)}
        detail = _detail(NAR_RID, "oddsfreeNar", stamp)
        info = _nar_info(detail, {NAR_RID: new_rec})
        self.assertIsNotNone(info)
        self.assertTrue(info["recordChanged"])
        restamped = _detail(NAR_RID, "oddsfreeNar", {
            "applied": True, "recordHash": info["recordHash"],
            "trainFingerprint": info["trainFingerprint"]})
        self.assertIsNone(_nar_info(restamped, {NAR_RID: new_rec}))


class CurrentRecordHashTests(TestCase):
    def test_reads_the_env_redirected_records_file(self):
        rec = _record(JRA_RID, "jra")
        with tempfile.TemporaryDirectory() as tmp:
            json.dump([rec], open(os.path.join(
                tmp, DATE + ".json"), "w"), ensure_ascii=False)
            with patch.dict(os.environ,
                            {"ARVEXQ_ODDSFREE_JRA_DIR": tmp}):
                got = _oddsfree_current_record_hash(
                    "jra", DATE, JRA_RID)
                missing = _oddsfree_current_record_hash(
                    "jra", DATE, f"jra-{DATE}-東京-11")
        self.assertEqual(got, _oddsfree_record_hash("jra", rec))
        self.assertIsNone(missing)
