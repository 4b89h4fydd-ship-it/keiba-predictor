import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location(
    "nkm", ROOT / "scripts" / "arvexq_nk_materials_build.py")
nkm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nkm)


def race(n):
    return {"horses": {"1": {f"f{i}": 1 for i in range(n)}}}


class NoDowngradeTest(unittest.TestCase):
    def test_keeps_more_complete_existing(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            p.write_text(json.dumps({"races": {"a": race(10), "b": race(1)}}))
            new = {"a": race(2), "b": race(5), "c": race(1)}
            kept = nkm.keep_more_complete_races(new, p)
            self.assertEqual(kept, ["a"])
            self.assertEqual(len(new["a"]["horses"]["1"]), 10)
            self.assertEqual(len(new["b"]["horses"]["1"]), 5)
            self.assertIn("c", new)


if __name__ == "__main__":
    unittest.main()
