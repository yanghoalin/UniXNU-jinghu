"""IOKit recipe substitution and bounded Mach-O name checks on synthetic objects."""

import struct
import unittest

from tools.driver_objects import compile_command
from tools.macho_symbols import compare, read_symbols


def fixture(kind=1):
    header = struct.pack("<8I", 0xFEEDFACF, 0x100000C, 0x80000002, kind, 2, 48, 0, 0)
    abi = struct.pack("<6I", 0x32, 24, 2, 17 << 16, 0, 0)
    items = [
        (b"_api", 0xF, 0),
        (b"_local", 0xE, 0),
        (b"_weak", 1, 64),
        (b"_missing", 1, 0),
        (b"_debug", 0xE1, 0),
        (b"_api", 1, 0),
    ]
    entries = strings = b""
    for name, tag, flags in items:
        entries += struct.pack("<IBBHQ", len(strings) + 1, tag, 1, flags, 0)
        strings += b"\0" + name
    symtab = struct.pack("<6I", 2, 24, 80, len(items), 80 + len(entries), len(strings) + 1)
    return header + abi + symtab + entries + strings + b"\0"


class DriverObjects(unittest.TestCase):
    def test_names(self):
        s = read_symbols(fixture(), 1)
        self.assertEqual(s.deployment, (2, 17 << 16))
        self.assertEqual(s.defined, {b"_api"})
        self.assertEqual(s.weak, {b"_weak"})
        self.assertEqual(s.needed, {b"_missing", b"_api"})
        output = compare(read_symbols(fixture(2), 2), s)
        self.assertEqual(output["missing_sample"], ["_missing"])
        self.assertEqual(output["found_in_kernel"], 1)

    def test_bounded_reads(self):
        blob = fixture()
        for end in range(len(blob)):
            with self.assertRaises(ValueError):
                read_symbols(blob[:end], 1)
        for offset, value in [
            (8, 1),
            (12, 2),
            (16, 3),
            (36, 7),
            (52, 3),
            (64, 16),
            (68, 0xFFFFFFFF),
            (72, 80),
            (80, 9999),
        ]:
            raw = bytearray(blob)
            struct.pack_into("<I", raw, offset, value)
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                read_symbols(raw, 1)
        with self.assertRaises(ValueError):
            read_symbols(blob[:-1] + b"x", 1)

    def test_recipe(self):
        ref = "iokit/Kernel/IOPlatformExpert.cpp"
        args = [
            "clang",
            "-c",
            "-D",
            "XNU_TARGET_OS_OSX",
            "-Xclang",
            "-Wshadow",
            ref,
            "-MF",
            "dep",
            "-MJ",
            "ref.json",
            "-o",
            "IOPlatformExpert.cpo",
            "-Werror",
        ]
        rec = {"file": ref, "arguments": args}
        command = compile_command(rec, "candidate.cpp", "output.o", "inc")
        self.assertEqual(
            command[:7], ["clang", "-c", "-D", "XNU_TARGET_OS_OSX", "candidate.cpp", "-o", "output.o"]
        )
        self.assertIn("-Werror", command)
        self.assertFalse(
            set(command) & {"dep", "ref.json", "-Xclang", "-Wshadow", "IOPlatformExpert.cpo"}
        )
        for bad in (args[:-3], args + [ref], args + ["-o", "x"], args + ["-MF"]):
            with self.assertRaises(ValueError):
                compile_command(dict(rec, arguments=bad), "src", "dest", "inc")
