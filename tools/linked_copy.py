"""Check DarwinBoot's actual copy block against the Mach-O and O80 ADT in host memory."""

from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from .linked_layout import BLOCK, PAGE
from .loader import DRIVER, between, constants, place_image
from .sources import ROOT
from .validation import require

PACKET = struct.Struct("<3Q")


def snippets():
    source = (DRIVER / "DarwinBoot.c").read_text(encoding="utf8")
    preamble = constants("test-kernel-parser.py")["preamble"]
    types = between(source, "typedef struct {", "STATIC EFI_HANDLE")
    parse = between(source, "STATIC\nEFI_STATUS\nParseKernelHeader", "STATIC\nBOOLEAN\nAdtNode")
    copy = between(source, "  ZeroMem ((VOID *)(UINTN)Address,", "  if (Request->Ramdisk != NULL)")
    require(
        copy.rstrip().endswith("CopyMem ((VOID *)(UINTN)TreeAddress, Tree, TreeSize);"),
        "Unexpected copy boundary",
    )
    return {
        "parser.h": preamble + types + parse,
        "place.h": place_image(source),
        "copy.h": copy,
        "Base.h": "/* Host types are supplied by the test. */\n",
    }


def run_copy(compiler, out, data, tree, window):
    require(0 < len(data) <= 1 << 28 and 0 < len(tree) < 65536, "Unexpected input sizes")
    with TemporaryDirectory(dir=out) as temp:
        folder = Path(temp)
        for name, text in snippets().items():
            (folder / name).write_text(text, encoding="utf8", newline="\n")
        exe = folder / "copy.exe"
        subprocess.run(
            [
                compiler,
                "-std=c11",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-I",
                folder,
                "-I",
                DRIVER,
                ROOT / "tests/kernel_copy.c",
                "-o",
                exe,
            ],
            check=True,
            timeout=90,
        )
        packet = PACKET.pack(len(data), len(tree), window) + data + tree
        return subprocess.run([exe], input=packet, stdout=subprocess.PIPE, check=True, timeout=30).stdout


def arguments(address, base, used, window, tree_offset, size):
    # Independent encoding of boot_args v2, headless, without optional sidecars.
    page = bytearray(PAGE)
    struct.pack_into("<HH4x4Q", page, 0, 2, 2, base, address, window, address + used)
    struct.pack_into("<QI", page, 0x60, base + tree_offset, size)
    page[0x6C:0x6E] = b"-v"
    struct.pack_into("<Q", page, 0x478, window)
    return page


def verify_copy(packet, kernel, data, tree, layout):
    used = layout["used_bytes"]
    require(len(packet) == PACKET.size + used, "Unexpected copy length")
    address, entry, count = PACKET.unpack_from(packet)
    actual = memoryview(packet)[PACKET.size :]
    start = int(layout["sample_base"], 16)
    base = int(kernel["virtual_base"], 16)
    args_offset = int(layout["args"], 16) - start
    tree_offset = int(layout["tree"], 16) - start
    require(address and address % BLOCK == start % BLOCK, "Incorrect host buffer alignment")
    require(entry - address == int(layout["sample_entry"], 16) - start, "Wrong entry displacement")
    require(count == len(kernel["segments"]), "Segment count mismatch")
    require(
        kernel["span_bytes"] <= args_offset
        and tree_offset == args_offset + PAGE
        and tree_offset + len(tree) <= used,
        "Inconsistent offsets",
    )
    source = memoryview(data)
    expected = bytearray(used)
    copied = 0
    for seg in kernel["segments"]:
        pos = int(seg["address"], 16) - base
        size, offset = seg["file_bytes"], seg["offset"]
        require(0 <= pos <= pos + size <= args_offset and offset + size <= len(data), "Segment limits")
        expected[pos : pos + size] = source[offset : offset + size]
        copied += size
    expected[args_offset:tree_offset] = arguments(
        address, base, used, layout["window_bytes"], tree_offset, len(tree)
    )
    expected[tree_offset : tree_offset + len(tree)] = tree
    pc, file_pc = entry - address, kernel["entry_file_offset"]
    require(actual[pc : pc + 4] == source[file_pc : file_pc + 4], "Entry instruction differs")
    require(actual == expected, "Kernel, zero-fill, boot_args or device tree differs")
    return {
        "segments": count,
        "file_bytes_copied": copied,
        "zero_bytes_in_span": kernel["span_bytes"] - copied,
        "verified_bytes": used,
        "entry_bytes_match": True,
        "boot_args_version": 2,
        "synthetic_video_and_command_line": True,
        "kernel_executed": False,
    }


def copy_and_verify(compiler, out, kernel, data, tree, layout):
    packet = run_copy(compiler, out, data, tree, layout["window_bytes"])
    return verify_copy(packet, kernel, data, tree, layout)
