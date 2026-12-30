"""Only the selected counts and sizes are shareable. No ADB, device or firmware inputs required."""

import json
from pathlib import Path
import struct
import tempfile
import tomllib
import unittest

from tools.ram_sample import REFERENCE, ROOT, comparison, read_report, runtime_sizes, validate


class MemoryReports(unittest.TestCase):
    def setUp(self):
        self.ref = read_report(REFERENCE)
        self.sample = dict(self.ref, sku="16+1024", factory=None, memtotal_kib=None)

    def test_prior_observation(self):
        board = tomllib.loads((ROOT / "target.toml").read_text(encoding="utf8"))
        facts = json.loads((ROOT / "fixtures/o80.json").read_text(encoding="utf8"))
        self.assertEqual(self.ref["build"], board["firmware"]["build"])
        self.assertEqual(self.ref["memtotal_kib"], board["observed"]["memtotal_kib"])
        self.assertEqual(self.ref["page_bytes"], board["observed"]["android_page_bytes"])
        self.assertIsNone(self.ref["android_reg_bytes"])
        stored = self.ref["factory"]
        self.assertEqual(stored["bank_bytes"], [end - start for start, end in facts["banks"]])
        self.assertEqual(sum(stored["bank_bytes"]), 8 << 30)
        self.assertEqual(stored["dynamic"], len(facts["dynamic_reserved"]))
        self.assertEqual(stored["fixed"], sum(map(len, facts["fixed_reserved"].values())))

    def test_no_inferred_values(self):
        sample = dict(self.sample, memtotal_kib=self.ref["memtotal_kib"] + 42)
        result = comparison(self.ref, sample)
        self.assertTrue(result["same_build"])
        self.assertEqual(result["memtotal_delta_kib"], 42)
        self.assertIsNone(result["same_factory_fields"])
        self.assertIsNone(result["android_reg_delta_bytes"])
        self.assertFalse(result["efi_map_observed"])
        with self.assertRaises(ValueError):
            validate(self.sample)

    def test_versions(self):
        alt = dict(self.ref, sku="16+1024", build="OS4.0.7.0.XOXCNXM")
        result = comparison(self.ref, alt)
        self.assertFalse(result["same_build"])
        self.assertIsNone(result["same_factory_fields"])
        self.assertTrue(comparison(self.ref, self.ref)["same_factory_fields"])

    def test_raw_reg(self):
        sample = struct.pack(">6Q", 0, 3 << 30, 4 << 30, 12 << 30, 32 << 30, 1 << 30)
        sizes = runtime_sizes(sample)
        self.assertEqual(sizes, [3 << 30, 12 << 30, 1 << 30])
        item = validate(dict(self.sample, android_reg_bytes=sizes))
        self.assertNotIn(str(32 << 30), json.dumps(item))
        self.assertIsNone(item["memtotal_kib"])
        for raw in (
            sample[:-1],
            bytes(16),
            sample * 2,
            bytes(144),
            b"Permission denied",
            struct.pack(">QQ", 3, 1 << 30),
            struct.pack("<QQ", 0, 1 << 30),
        ):
            with self.assertRaises(ValueError):
                runtime_sizes(raw)

    def test_private_or_invalid_fields(self):
        for extra in (
            {"log": "private"},
            {"build": "not a system version"},
            {"page_bytes": 0},
            {"memtotal_kib": True},
            {"android_reg_bytes": [1]},
            {"sku": "unknown"},
            {"factory": dict(self.ref["factory"], path="private")},
            {"factory": dict(self.ref["factory"], header_subset=27)},
        ):
            with self.assertRaises(ValueError):
                comparison(self.ref, dict(self.ref, **extra))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "oversize.json"
            path.write_bytes(b" " * 4096 + json.dumps(self.ref).encode())
            with self.assertRaises(ValueError):
                read_report(path)
