"""Synthetic structural checks. Never package or execute firmware."""

import lzma
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from firmware.edk.board_inspect import LZMA_SECTION, decompress, identifier, main_volume
from firmware.edk.board_source import stage


def wrapped(data, kind=0x17):
    section = (len(data) + 4).to_bytes(3, "little") + bytes([kind]) + data
    return (
        LZMA_SECTION.bytes_le
        + struct.pack("<HH", 24, 1)
        + lzma.compress(section, format=lzma.FORMAT_ALONE)
    )


class FirmwareReader(unittest.TestCase):
    def test_round_trip(self):
        payload = bytes(range(256)) * 8
        self.assertEqual(decompress(wrapped(payload)), payload)

    def test_wrong_compression_or_kind(self):
        packet = wrapped(b"test")
        for item in [
            b"",
            bytes(16) + packet[16:],
            packet + packet[20:],
            wrapped(b"test", 1),
            packet[:16] + bytes(4) + packet[20:],
        ]:
            with self.assertRaises(ValueError):
                decompress(item)

    def test_wrong_fd(self):
        for item in [b"", bytes(4096), bytes(0x400000)]:
            with self.assertRaises(ValueError):
                main_volume(item)

    def test_source_boundaries(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            with self.assertRaises(ValueError):
                stage(folder)
            inf = folder / "test.inf"
            guid = UUID(int=42)
            line = f" FILE_GUID = {guid}\n"
            inf.write_text(line, encoding="utf8")
            self.assertEqual(identifier(inf), guid)
            inf.write_text(line * 2, encoding="utf8")
            with self.assertRaises(ValueError):
                identifier(inf)
