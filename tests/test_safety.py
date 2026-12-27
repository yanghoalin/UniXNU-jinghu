"""Error cases for the offline profile, device-tree and local replay."""

import json
import struct
import tempfile
import unittest
from pathlib import Path

from tools import board, goodix, ota, stage_os, stock
from tools.sources import ROOT


class Memory(unittest.TestCase):
    def setUp(self):
        self.stock = json.loads((ROOT / "fixtures/o80.json").read_text(encoding="utf-8"))
        self.ref = board.load(ROOT / "target.toml")["reference"]
        self.regions = board.descriptors()

    def evaluate(self, start=0x110000000, end=0x1F0000000, size=0xC0000000):
        return board.check_window((start, end), size, self.stock, self.ref, self.regions)

    def test_reference_and_alignment(self):
        self.assertEqual(self.evaluate()["fixed_checked"], 26)
        for start in (0x110000001, 0x110200000, 0x10A000000):
            with self.assertRaises(ValueError):
                self.evaluate(start=start)

    def test_conflicting_banks(self):
        with self.assertRaisesRegex(ValueError, "outside|Outside"):
            self.evaluate(end=0x202000000)
        with self.assertRaises(ValueError):
            self.evaluate(start=0x1F0000000)

    def test_owned_limit(self):
        for count in [0, 0x8000000, 0xC0000001, 0x100000000]:
            with self.assertRaises(ValueError):
                self.evaluate(size=count)

    def test_fixed_and_dynamic_are_distinct(self):
        self.assertEqual(self.evaluate()["dynamic_unverified"], 10)
        self.stock["fixed_reserved"]["synthetic"] = [[0x110000000, 0x110001000]]
        with self.assertRaisesRegex(ValueError, "Reserved overlap"):
            self.evaluate()

    def test_half_open_ranges(self):
        self.assertFalse(board.overlaps((1, 2), (2, 3)))
        self.assertTrue(board.overlaps((1, 3), (2, 4)))

    def test_firmware_tail(self):
        self.ref["tail_reserved_bytes"] = 0
        with self.assertRaisesRegex(ValueError, "Bank 1"):
            self.evaluate()

    def test_gap(self):
        self.regions["UEFI Handoff"] = (0x100440000, 0x102000000)
        with self.assertRaisesRegex(ValueError, "gap"):
            self.evaluate()

    def test_logo_range(self):
        self.regions["Display Reserved"] = (0x20000000, 0x341FF000)
        with self.assertRaisesRegex(ValueError, "Display"):
            self.evaluate()

    def test_temporary_exclusion(self):
        self.regions["Temporary allocation"] = (0x130000000, 0x140000000)
        with self.assertRaisesRegex(ValueError, "Firmware overlap"):
            self.evaluate()


class BinaryFormats(unittest.TestCase):
    def test_adt_rejects_invalid_nodes(self):
        prop = struct.pack("<32sI", b"name", 2) + b"a\0\0\0"
        node = struct.pack("<II", 1, 0) + prop
        self.assertIn("/a", board.decode_adt(node))
        for data in (
            node[:-1],
            node + b"z",
            node[:-1] + b"\1",
            bytes(8),
            struct.pack("<II", 2, 0) + prop + prop,
            (struct.pack("<II", 1, 1) + prop) * 33 + node,
            struct.pack("<II", 1, 2) + prop + node + node,
        ):
            with self.assertRaises(ValueError):
                board.decode_adt(data)

    def test_vendor_boot_header(self):
        for bad in (bytes(2200), b"VNDRBOOT" + bytes(2192)):
            with self.assertRaises(ValueError):
                stock.base_tree(bad)

    def test_dtbo_index(self):
        header = struct.pack(">8I", 0xD7B7AB1E, 64, 32, 32, 1, 32, 4096, 0)
        with self.assertRaises(ValueError):
            list(stock.overlays(header + bytes(32)))
        with self.assertRaises(ValueError):
            list(stock.overlays(header[:-1] + b"\1" + bytes(32)))

    def test_goodix_truncation(self):
        for parser in [goodix.firmware_info, goodix.config_info]:
            for n in (0, 1, 17, 128, 512):
                with self.assertRaises(ValueError):
                    parser(bytes(n))

    def test_correct_checksum_wrong_metadata(self):
        fake = bytearray(512)
        struct.pack_into("<I", fake, 0, len(fake) - 8)
        fake[29] = 1
        struct.pack_into("<I", fake, 4, 256)
        with self.assertRaisesRegex(ValueError, "section lengths"):
            goodix.firmware_info(fake)

    def test_reject_unrelated_ota(self):
        with self.assertRaisesRegex(ValueError, "metadata"):
            ota.manifest(lambda off, length: bytes(length))

    def test_existing_ota_is_never_replaced(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as folder:
            path = Path(folder) / "sample"
            path.write_bytes(b"previous")
            with self.assertRaisesRegex(ValueError, "Existing"):
                ota.emit(Path(folder), "sample", b"new", ota.sha256(b"new").hexdigest())
            self.assertEqual(path.read_bytes(), b"previous")

    def test_patch_source_guard(self):
        with self.assertRaisesRegex(ValueError, "Upstream changed"):
            stage_os.pinned(ROOT / "board.toml", "0" * 64)


class GuardRails(unittest.TestCase):
    def test_offline_board(self):
        profile = board.load(ROOT / "board.toml")
        self.assertTrue(profile["board"]["example"])
        self.assertNotIn("userdata", profile)
        self.assertNotIn("root", profile)
        self.assertNotIn("runtime", profile["payload"])
        self.assertEqual(profile["payload"]["adt"]["unique_chip_id"], "required")
        self.assertNotIn("timebase-user=1", profile["payload"]["kernel_args"])

    def test_device_and_package_are_separate(self):
        target = board.load(ROOT / "target.toml")
        self.assertTrue(set(target["device"]).isdisjoint({"bootloader_locked", "rooted"}))
        self.assertTrue(set(target["observed"]).isdisjoint({"slot_at_collection", "boot_a", "boot_b", "userdata"}))
        self.assertFalse(target["observed"]["live_firmware_hashes_verified"])
        for field in ("live_memory_map_checked", "partition_layout_checked", "boot_tested"):
            self.assertFalse(target["verification"][field])
        self.assertEqual(target["factory_package"]["metadata_sha256"], ota.META_SHA)
        self.assertFalse(target["factory_package"]["signature_verified"])
        self.assertFalse(target["factory_package"]["whole_zip_verified"])
        self.assertEqual(target["factory_package"]["size"], ota.LENGTH)
