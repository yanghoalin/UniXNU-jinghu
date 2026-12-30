"""Synthetic structural checks. Never package or execute firmware."""

import lzma
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from firmware.edk.board_inspect import LZMA_SECTION, decompress, identifier, main_volume
from firmware.edk.board_route import APRIORI, early_order
from firmware.edk.board_source import stage


def wrapped(data, kind=0x17, prefix=b""):
    section = prefix + (len(data) + 4).to_bytes(3, "little") + bytes([kind]) + data
    return (
        LZMA_SECTION.bytes_le
        + struct.pack("<HH", 24, 1)
        + lzma.compress(section, format=lzma.FORMAT_ALONE)
    )


class FirmwareReader(unittest.TestCase):
    def test_early_order(self):
        fdt, gop = UUID(int=1), UUID(int=2)

        def check(*ids):
            raw = b"".join(value.bytes_le for value in ids)
            data = (len(raw) + 4).to_bytes(3, "little") + b"\x19" + raw
            index = {APRIORI: (2, data), fdt: (7, b""), gop: (7, b"")}
            return early_order(index, fdt, gop)

        self.assertEqual(check(fdt, gop)["gop_position"], 2)
        for items in [(), (gop, fdt), (fdt,), (fdt, fdt, gop), (fdt, gop, UUID(int=3))]:
            with self.assertRaises(ValueError):
                check(*items)

    def test_round_trip(self):
        payload = bytes(range(256)) * 8
        self.assertEqual(decompress(wrapped(payload)), payload)

    def test_aligned_image(self):
        for exponent in (3, 12, 16):
            size = (1 << exponent) - 4
            pad = size.to_bytes(3, "little") + b"\x19" + bytes(size - 4)
            payload = bytes(44) + struct.pack("<I", exponent << 16)
            self.assertEqual(decompress(wrapped(payload, prefix=pad)), payload)

    def test_only_one_zero_alignment_section(self):
        image = bytes(44) + struct.pack("<I", 4 << 16)
        pad = b"\x0c\x00\x00\x19" + bytes(8)
        for prefix in (
            pad + pad,
            pad[:-1] + b"x",
            b"\x04\x00\x00\x19",
            b"\x08\x00\x00\x19" + bytes(4),
            b"\x04\x00\x00\x17",
        ):
            with self.assertRaises(ValueError):
                decompress(wrapped(image, prefix=prefix))
        with self.assertRaises(ValueError):
            decompress(wrapped(b"", prefix=pad))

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
