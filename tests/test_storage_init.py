"""Static constructor evidence needs one match per symbol in a single bounded section."""

import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.init_map import inspect_map, owners
from tools.macho_symbols import section_addresses
from tools.storage_init import CHILD, PARENT, compare_order, initializer_tables


class Initializers(unittest.TestCase):
    def test_binary_literals_in_apple_map(self):
        rows = (
            b"# Path: /tmp/\x86kernel\r\n# Object files:\r\n"
            b"[ 11] /tmp/libStorage.a[9](IOBlockStorageDevice.o)\n"
            b"[  5] /tmp/libStorage.a(XringUfsBlock.o)\n"
            b"[  6] /tmp/libStorage.a(XringUfs\x86Block.o)\n"
            b"# Sections:\n# Address Size Segment Section\n"
            b"# Symbols:\n# Address\tSize\tFile\tName\n"
            b"0x100 0x8 [ 11] init\n0x108 0x8 [  5] init\n"
            b"0x110 0x8 [ 6] literal \x86\xff\x00\n"
            b"# Dead Stripped Symbols:\n# Address Size File Name\n0x100 0x8 [ 5] old\n"
        )
        tables = [{"address": "0x100", "segment": "__DATA_CONST", "slots": 3}]
        with TemporaryDirectory() as temp:
            archive = Path(temp) / "libStorage.a"
            path = archive.with_suffix(".map")
            path.write_bytes(rows)
            result = inspect_map(archive, tables)
            self.assertTrue(result["same_table_parent_object_first"])
            self.assertEqual(result["identified_objects"], 2)
            self.assertEqual(result["mapped_slots"], 3)
            self.assertEqual(result["live_records"], 3)
            self.assertFalse(result["runtime_order_observed"])
            path.write_bytes(rows.replace(b"# Symbols:", b"# Broken:"))
            with self.assertRaisesRegex(ValueError, "No live rows"):
                inspect_map(archive, tables)

    def test_link_map_ownership(self):
        header = [
            "# Object files:",
            "[ 11] /tmp/libStorage.a[9](IOBlockStorageDevice.o)",
            "[  5] /tmp/libStorage.a(XringUfsBlock.o)",
            "[  1] /tmp/other.a(IOBlockStorageDevice.o)",
            "# Symbols:",
        ]
        live = ["0x100 0x08 [ 11] entry", "0x108 0x08 [ 5] entry", "0x110 0x08 [ 1] other"]
        tables = [{"address": "0x100", "segment": "__DATA_CONST", "slots": 3}]

        def result(rows, sections=tables):
            return owners(header + rows, "libStorage.a", sections)["same_table_parent_object_first"]

        self.assertIs(result(live + ["# Dead Stripped Symbols:", *live]), True)
        self.assertIs(result(["0x110 0x8 [11] entry", live[1]]), False)
        self.assertIsNone(result([live[1], live[2]]))
        self.assertIsNone(result([live[0], "0x108 0x10 [5] wide"]))
        self.assertIsNone(result([live[0], live[1], "0x110 0x8 [11] again"]))
        self.assertIsNone(
            result(live, [dict(tables[0], slots=1), dict(tables[0], address="0x108", slots=2)])
        )
        with self.assertRaises(ValueError):
            result(live + [live[0]])

    def test_unambiguous_order(self):
        symbols = {PARENT: 90, CHILD: 22}
        for values, expected in [
            ((0, 90, 22), True),
            ((22, 90, 0), False),
            ((90, 90, 22), None),
            ((22, 0, 0), None),
            ((0, 0, 0), None),
        ]:
            data = struct.pack("<3Q", *values)
            result = compare_order(data, [{"offset": 0, "slots": 3}], symbols)
            self.assertIs(result["same_table_parent_first"], expected)
            self.assertFalse(result["runtime_order_observed"])
        two = [{"offset": 0, "slots": 1}, {"offset": 8, "slots": 1}]
        self.assertIsNone(
            compare_order(struct.pack("<QQ", 90, 22), two, symbols)["same_table_parent_first"]
        )
        unrelated = [{"offset": 0, "slots": 1}, {"offset": 8, "slots": 2}]
        self.assertTrue(
            compare_order(struct.pack("<QQQ", 77, 90, 22), unrelated, symbols)["same_table_parent_first"]
        )

    def test_section_extent(self):
        blob = bytearray(168)
        name = b"__DATA_CONST"
        struct.pack_into("<16s4Q", blob, 8, name, 4096, len(blob), 0, len(blob))
        struct.pack_into("<16s16sQQI", blob, 72, b"__mod_init_func", name, 4096 + 152, 16, 152)
        self.assertEqual(next(initializer_tables(blob, 0, 1))["slots"], 2)
        for offset, fmt, value in [
            (88, "16s", b"__DATA"),
            (104, "Q", 4096),
            (112, "Q", 17),
            (120, "I", 160),
        ]:
            bad = bytearray(blob)
            struct.pack_into("<" + fmt, bad, offset, value)
            with self.assertRaises(ValueError):
                list(initializer_tables(bad, 0, 1))

    def test_exact_local_name(self):
        strings = b"\0" + PARENT.encode() + b"\0"
        hdr = struct.pack("<8I", 0xFEEDFACF, 0x100000C, 2, 2, 1, 24, 0, 0)
        table = struct.pack("<6I", 2, 24, 56, 1, 72, len(strings))
        raw = hdr + table + struct.pack("<IBBHQ", 1, 0x0E, 1, 0, 123) + strings
        self.assertEqual(section_addresses(raw, [PARENT, CHILD]), {PARENT: 123})
        self.assertEqual(section_addresses(raw, [PARENT[:-4]]), {})
