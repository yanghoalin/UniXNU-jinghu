"""Independent checks for the two small synthetic test inputs."""

import struct
import unittest
from dataclasses import replace
from zlib import crc32

from tools.boot140_storage import cases
from tools.partition_fixture import DATA, LAYOUT, entries, fixture, header


class PartitionFixture(unittest.TestCase):
    def test_cross_references(self):
        primary, backup = fixture()
        self.assertEqual(len(primary), 24576)
        self.assertEqual(len(backup), 4096)
        self.assertEqual(primary[:4096], bytes(4096))
        table = primary[8192:]
        for block, location, other, array in (
            (primary[4096:8192], 1, 129089535, 2),
            (backup, 129089535, 1, 129089531),
        ):
            self.assertEqual(block[:8], b"EFI PART")
            self.assertEqual(struct.unpack_from("<QQ", block, 24), (location, other))
            self.assertEqual(struct.unpack_from("<QIII", block, 72), (array, 128, 128, crc32(table)))
            crc = crc32(block[:16] + bytes(4) + block[20:92])
            self.assertEqual(struct.unpack_from("<I", block, 16), (crc,))
        self.assertEqual(primary[4096 + 56 : 4096 + 72], backup[56:72])
        names = []
        for start in range(0, len(table), 128):
            if any(table[start : start + 16]):
                names.append(table[start + 56 : start + 128].decode("utf-16le").rstrip("\x00"))
        self.assertEqual(names, ["userdata", "esp", "other", "linux"])

    def test_unambiguous_cases(self):
        rows = list(cases())
        self.assertEqual(len({name for name, _, _ in rows}), 16)
        self.assertEqual(len({bytes(data) for _, data, _ in rows}), 16)
        self.assertEqual({len(data) for _, data, _ in rows}, {28672})
        self.assertEqual(fixture(tuple(reversed(LAYOUT))), fixture())

    def test_invalid_input(self):
        for part in (replace(DATA, slot=0), replace(DATA, slot=129), replace(DATA, name="z" * 36)):
            with self.assertRaises(ValueError):
                entries([part])
        with self.assertRaises(ValueError):
            entries([DATA, DATA])
        with self.assertRaises(ValueError):
            header(bytes(1), False)
