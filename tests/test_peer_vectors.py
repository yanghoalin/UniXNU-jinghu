"""Exercise the portable fixture set without an SDK, a device or network access."""

import json
import unittest
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from tools.peer_vectors import archive


class RamVectors(unittest.TestCase):
    def test_reproducible_bytes(self):
        first = archive()
        self.assertEqual(first, archive())
        with ZipFile(BytesIO(first)) as bundle:
            self.assertIsNone(bundle.testzip())
            data = json.loads(bundle.read("manifest.json"))
            self.assertEqual(data["format"], "jinghu-ram-v1")
            self.assertIs(data["synthetic_only"], True)
            expected = data["expected"]
            self.assertEqual(len(expected), 17)
            self.assertCountEqual(
                bundle.namelist(), ["LICENSE", "manifest.json", *(f"dts/{k}.dts" for k in expected)]
            )
            for key, record in expected.items():
                self.assertRegex(key, "^[a-z0-9-]+$")
                raw = bundle.read(f"dts/{key}.dts")
                self.assertTrue(raw.startswith(b"/dts-v1/;"))
                self.assertEqual(record["dts_sha256"], sha256(raw).hexdigest())
                for field in ("peer_4k", "peer_16k", "high_excluded"):
                    self.assertEqual(record[field] is None, record["peer"] != "ok")
            self.assertEqual(expected["header"]["peer"], "handoff")
            self.assertEqual(expected["9-tuples"]["local_fixed_prefix"], "0x180000000")
            self.assertEqual(expected["unplaced"]["peer"], "identity")
            self.assertIsNone(expected["crosses-main"]["local_fixed_prefix"])
            self.assertEqual(expected["banks-3-8-5"]["high_excluded"], "0x140000000")
