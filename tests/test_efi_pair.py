"""ARM64 firmware metadata checks using generated data only."""

import struct
import unittest
from uuid import UUID

from firmware.edk.pair import guid, macos_modules, pe_info
from firmware.edk.volume import FFS2, executable, verify_volume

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


def fixture_file(identifier, kind, data):
    section = (4 + len(data)).to_bytes(3, "little") + b"\x10" + data
    head = bytearray(24)
    head[:16] = identifier.bytes_le
    head[18] = kind
    head[20:23] = (24 + len(section)).to_bytes(3, "little")
    head[16] = -sum(head) & 255
    head[17], head[23] = 0xAA, 0xF8
    return head + section + b"\xff" * (-len(section) % 8)


def fixture_volume(*files):
    head = bytearray(72)
    head[16:32] = FFS2.bytes_le
    struct.pack_into("<Q4sIHHHBBIIII", head, 32, 4096, b"_FVH", 0x800, 72, 0, 0, 0, 2, 1, 4096, 0, 0)
    struct.pack_into("<H", head, 50, -sum(struct.unpack("<36H", head)) & 0xFFFF)
    return (head + b"".join(files)).ljust(4096, b"\xff")


class TestVolume(unittest.TestCase):
    def setUp(self):
        app, driver = UUID(int=1), UUID(int=2)
        self.expected = {app: (9, image()), driver: (7, image(11))}
        self.app = fixture_file(app, 9, image())
        self.driver = fixture_file(driver, 7, image(11))

    def test_matches_by_file_id(self):
        result = verify_volume(fixture_volume(self.driver, self.app), self.expected)
        self.assertEqual(result["matched_files"], [str(UUID(int=2)), str(UUID(int=1))])

    def test_bytes_and_headers(self):
        for pos in [32, 40, 50, 56, 72, 89, 95, 96, 99, 105, 4094]:
            data = fixture_volume(self.app, self.driver)
            data[pos] ^= 1
            with self.subTest(offset=pos), self.assertRaises(ValueError):
                verify_volume(data, self.expected)

    def test_incomplete_or_wrong_files(self):
        for pair in [
            (self.app,),
            (self.driver, self.driver),
            (self.app, self.driver, self.driver),
            (fixture_file(UUID(int=1), 7, image()), self.driver),
            (self.app, fixture_file(UUID(int=2), 7, image())),
        ]:
            with self.assertRaises(ValueError):
                verify_volume(fixture_volume(*pair), self.expected)

    def test_invalid_sections(self):
        section = b"\x08\0\0\x10test"
        for sample in [b"", b"\xff", section[:-1], section * 2, b"\0\0\0\x10"]:
            with self.assertRaises(ValueError):
                executable(sample)
