"""The published update must verify with the key in update.json, and a changed manifest must not."""
import os
import tempfile

os.environ["POE2_APPRAISER_HOME"] = tempfile.mkdtemp(prefix="poe2-appraiser-tests-")   # never the player's data
import json
import unittest
from pathlib import Path

from appraiser import updater

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "update"


@unittest.skipUnless((OUT / "manifest.json").exists(), "no published update here")
class Signed(unittest.TestCase):
    def test_signature(self):
        raw, sig = (OUT / "manifest.json").read_bytes(), (OUT / "manifest.sig").read_text().strip()
        key = json.loads((ROOT / "update.json").read_text())["pubkey"]
        self.assertTrue(updater.check_manifest(raw, sig, key))
        with self.assertRaises(Exception):
            updater.check_manifest(raw.replace(b'"version"', b'"versiom"'), sig, key)
        files = json.loads(raw)["files"]
        for rel, digest in files.items():
            self.assertRegex(rel, updater.ALLOWED)
            self.assertEqual(updater.sha256(OUT / "files" / rel), digest)


if __name__ == "__main__":
    unittest.main()
