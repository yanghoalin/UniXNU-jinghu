"""ARM64 firmware metadata checks using generated data only."""

import struct
import unittest
from uuid import UUID

from firmware.edk.pair import guid, macos_modules, pe_info

PROTOCOL = UUID("12345678-9abc-d123-8800-112233445566")


def image(kind=10, entry=0x1000):
    data = bytearray(0x240)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    struct.pack_into("<4sHHIIIHH", data, 64, b"PE\0\0", 0xAA64, 1, 0, 0, 0, 240, 0)
    struct.pack_into("<H", data, 88, 0x20B)
    struct.pack_into("<I", data, 104, entry)
    struct.pack_into("<H", data, 156, kind)
    struct.pack_into("<4I", data, 336, 64, 0x1000, 64, 512)
    struct.pack_into("<I", data, 364, 0x60000020)
    data[528:544] = PROTOCOL.bytes_le
    return data


class EfiPair(unittest.TestCase):
    def test_guid_layout(self):
        text = "File = {0x12345678,0x9abc,0xd123,{0x88,0x0,0x11,0x22,0x33,0x44,0x55,0x66}}"
        self.assertEqual(guid(text, "File"), PROTOCOL)
        with self.assertRaises(ValueError):
            guid(text + "\n" + text, "File")

    def test_menu_only(self):
        text = "INF a.inf\n!if $(ENABLE_MACOS) == 1\n  INF b.inf\n!else\n INF c.inf\n!endif\n"
        self.assertEqual(macos_modules(text), {"b.inf"})

    def test_application_and_driver(self):
        for kind in [10, 11]:
            self.assertEqual(pe_info(image(kind), kind, PROTOCOL)["entry_rva"], "0x1000")
        for sample in [image(11), image(entry=0x1040), image(entry=0x1001), image()[:-1]]:
            with self.assertRaises(ValueError):
                pe_info(sample, 10, PROTOCOL)
        with self.assertRaises(ValueError):
            pe_info(image(), 10, UUID(int=0))
        with self.assertRaises(ValueError):
            pe_info(image(), 10, UUID(int=1))
