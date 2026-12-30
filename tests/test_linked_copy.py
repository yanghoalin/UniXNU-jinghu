"""Byte-level checks for the host-only kernel and ADT copy."""

import struct
import sys
from tempfile import TemporaryDirectory
import unittest

from tools.linked_copy import PACKET, run_copy, verify_copy
from tools.linked_layout import verify
from tools.loader import PACKAGE
from tools.native_kernel import executable_info
from tools.sources import verify as verify_revision


def two_segments():
    # An out-of-order data segment, a zero-filled tail, a gap and a nonzero entry word.
    base = 0xFFFFFFF007004000
    hdr = struct.pack("<8I", 0xFEEDFACF, 0x100000C, 2, 2, 3, 432, 0, 0)
    fmt = "<II16s4Q4I"
    data = struct.pack(fmt, 0x19, 72, b"__DATA", base + 0x8000, 0x1234, 472, 3, 3, 3, 0, 0)
    code = struct.pack(fmt, 0x19, 72, b"__TEXT_EXEC", base, 0x4000, 464, 8, 5, 5, 0, 0)
    thread = struct.pack("<4I256xQ8x", 5, 288, 6, 68, base + 4)
    return hdr + data + code + thread + b"abcdEFGHxyz"


class KernelCopy(unittest.TestCase):
    def setUp(self):
        self.blob = two_segments()
        self.tree = b"synthetic ADT"
        self.kernel = executable_info(self.blob)
        window, start = 0xC0000000, 0x111004000
        self.layout = verify(
            self.kernel,
            (0x110000000, 0x1F0000000),
            len(self.tree),
            window,
            (window, start + 0xC000, start + 0x10000, 0x14000),
        )

    def check(self, packet):
        return verify_copy(packet, self.kernel, self.blob, self.tree, self.layout)

    def test_bad_size(self):
        with self.assertRaises(ValueError):
            self.check(b"")

    @unittest.skipUnless((PACKAGE / ".git").exists(), "Fetch the pinned DarwinBoot first")
    def test_loader_copy_and_mutations(self):
        verify_revision(PACKAGE, "28bf7aead2e1aa5db8433c58db5d3c9bad8bc71d")
        with TemporaryDirectory() as tmp:
            compiler = "clang" if sys.platform == "darwin" else "gcc"
            packet = run_copy(compiler, tmp, self.blob, self.tree, self.layout["window_bytes"])
        result = self.check(packet)
        self.assertEqual((result["segments"], result["file_bytes_copied"]), (2, 11))
        self.assertEqual(result["zero_bytes_in_span"], 0x9234 - 11)
        self.assertFalse(result["kernel_executed"])
        # Base, entry, segment count, code, BSS, gap, data, args, tree and trailing padding.
        offsets = (0, 4, 8, 0x5800, 0x8001, 0xC010, 0xC060, 0xC478, 0x10003, 0x13FFF)
        for pos in [0, 8, 16, *(PACKET.size + off for off in offsets)]:
            bad = bytearray(packet)
            bad[pos] ^= 1
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                self.check(bad)
