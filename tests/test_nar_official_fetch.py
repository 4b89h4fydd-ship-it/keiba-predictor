"""keiba.go.jp daily ZIP -> today's NAR official material.

``arvexq_nar_official_fetch`` is the download half of the
material lane: one download of the official daily race file,
then the sibling converter turns the horselist into
``rewrite/data/nar_official/<date>/horselist.json``.  It is
fail-soft - a failed download, a non-ZIP response, a ZIP
without a horselist, or a day with no NAR racing all write
nothing and return 0 - and it never retries, so the official
limit for daily files (one download per 2 minutes) is met by
construction.
"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import arvexq_nar_official_fetch as fetch
from tests.test_nar_official_materials_build import HEADER, _row


def _zip_bytes(rows: list[dict], member: str = "20261213_horselist.csv",
               extra: dict | None = None) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=HEADER)
    writer.writeheader()
    writer.writerows(rows)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr(member, buf.getvalue().encode("utf-8-sig"))
        for name, text in (extra or {}).items():
            zf.writestr(name, text)
    return out.getvalue()


class NarOfficialFetchTest(TestCase):
    def test_writes_todays_material_from_the_daily_zip(self):
        blob = _zip_bytes(
            [_row(**{"競走年月日": "20261213"}),
             _row(**{"競走年月日": "20261213", "馬番": "2",
                     "馬名": "Bravo", "馬体重": "",
                     "馬体重増減": ""})],
            extra={"20261213_racelist.csv": "x"})
        with TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "nar_official"
            rc = fetch.run("2026-12-13", out_root,
                           download_fn=lambda url: blob)
            self.assertEqual(rc, 0)
            written = out_root / "2026-12-13" / "horselist.json"
            self.assertTrue(written.is_file())
            mat = json.loads(written.read_text(encoding="utf-8"))
            self.assertEqual(mat["date"], "2026-12-13")
            self.assertEqual(mat["coverage"],
                             {"races": 1, "horses": 2,
                              "horsesWithWeight": 1})

    def test_rows_for_other_dates_write_nothing(self):
        blob = _zip_bytes([_row(**{"競走年月日": "20261212"})])
        with TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "nar_official"
            rc = fetch.run("2026-12-13", out_root,
                           download_fn=lambda url: blob)
            self.assertEqual(rc, 0)
            self.assertFalse(out_root.exists())

    def test_download_failure_is_fail_soft(self):
        def boom(url):
            raise OSError("network down")
        with TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "nar_official"
            rc = fetch.run("2026-12-13", out_root, download_fn=boom)
            self.assertEqual(rc, 0)
            self.assertFalse(out_root.exists())

    def test_non_zip_response_is_fail_soft(self):
        with TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "nar_official"
            rc = fetch.run("2026-12-13", out_root,
                           download_fn=lambda url: b"<html>404</html>")
            self.assertEqual(rc, 0)
            self.assertFalse(out_root.exists())

    def test_zip_without_horselist_is_fail_soft(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as zf:
            zf.writestr("20261213_racelist.csv", "x")
        with TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "nar_official"
            rc = fetch.run("2026-12-13", out_root,
                           download_fn=lambda url: out.getvalue())
            self.assertEqual(rc, 0)
            self.assertFalse(out_root.exists())
