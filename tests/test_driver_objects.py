"""IOKit recipe substitution and bounded Mach-O name checks on synthetic objects."""

import struct
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.driver_archive import INTEROP, IO, LINK_ENV, STORAGE, link_options
from tools.driver_objects import compile_command, storage_pair
from tools.macho_symbols import Symbols, compare, read_symbols


class StoragePairTests(unittest.TestCase):
    def test_archive_is_opt_in(self):
        self.assertEqual(STORAGE.sources[: len(IO.sources)], IO.sources)
        self.assertEqual(
            [src.stem for src, _ in STORAGE.sources[-2:]], ["IOBlockStorageDevice", "XringUfsBlock"]
        )
        self.assertNotEqual(STORAGE.path, IO.path)
        self.assertEqual(len(set(STORAGE.anchors)), 21)
        self.assertEqual(len(set(INTEROP.anchors)), 24)
        self.assertIn("_jh_thp_feed_tlv", INTEROP.anchors)
        self.assertIn("_jh_ufs_bind", INTEROP.anchors)
        self.assertNotIn("_jh_ufs_bind", STORAGE.anchors)
        self.assertEqual(INTEROP.sources[: len(STORAGE.sources)], STORAGE.sources)
        self.assertNotIn("_o80_copy_frame", STORAGE.anchors)
        self.assertIn("_jh_thp_feed", IO.anchors)
        self.assertTrue(INTEROP.storage and STORAGE.storage)
        self.assertFalse(IO.storage)
        with patch("tools.driver_archive.os.environ", {}) as env:
            with link_options(Path("tree"), None):
                self.assertNotIn(LINK_ENV, env)
            with link_options(Path("tree"), STORAGE):
                self.assertIn(STORAGE.path, env[LINK_ENV])
                self.assertIn("_xring_ufs_block_allocate", env[LINK_ENV])
                self.assertIn("-Wl,-map,tree/build/jinghu-storage/libJinghuStorage.map", env[LINK_ENV])
            with link_options(Path("tree"), IO):
                self.assertNotIn(STORAGE.path, env[LINK_ENV])
                self.assertNotIn("_xring_ufs_block_allocate", env[LINK_ENV])
            self.assertNotIn(LINK_ENV, env)

    def test_base_and_child_are_both_consumers(self):
        def names(exports, imports):
            return Symbols(None, frozenset(exports.split()), frozenset(imports.split()), frozenset())

        kernel = names(b"k", b"")
        block = names(b"a common", b"k b absent")
        base = names(b"b common", b"k a absent service")
        report = storage_pair(kernel, block, base)
        self.assertEqual(report["block_imports_supplied_by_base_only"], 1)
        self.assertEqual(report["base_imports_supplied_by_block_only"], 1)
        self.assertEqual(report["overlapping_definitions"], 1)
        self.assertEqual(report["missing_sample"], ["absent", "service"])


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
    def test_archive_scope(self):
        with patch("tools.driver_archive.os.environ", {}) as env:
            with self.assertRaises(RuntimeError), link_options(Path("build/tree"), IO):
                flags = env[LINK_ENV].split()
                self.assertEqual(flags[1:], [f"-Wl,-u,{s}" for s in IO.anchors])
                self.assertEqual(len(set(IO.anchors)), 17)
                raise RuntimeError("build failed")
            self.assertNotIn(LINK_ENV, env)
            with self.assertRaises(ValueError), link_options(Path("bad path"), IO):
                self.fail("unsafe path")
            env[LINK_ENV] = "existing"
            with self.assertRaises(ValueError), link_options(Path("tree"), IO):
                self.fail("conflicting link options")
            self.assertEqual(env[LINK_ENV], "existing")

    def test_c_recipe(self):
        ref = "kern/startup.c"
        rec = {"file": ref, "arguments": ["clang", "-c", ref, "-o", "startup.o"]}
        flags = compile_command(rec, "jh_info.c", "io.o", "inc")
        self.assertIn("-mgeneral-regs-only", flags)
        self.assertNotIn("startup.o", flags)
        with self.assertRaises(ValueError):
            compile_command(rec, "candidate.cpp", "io.o", "inc")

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
