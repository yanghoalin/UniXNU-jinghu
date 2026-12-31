# SPDX-License-Identifier: MIT
"""Supply the public O80 host test with synthetic bytes only. No disk image or real GPT needed."""

import argparse
import struct
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID
from zlib import crc32

BLOCK = 4096
LAST = 129089535
COUNT = 128
ENTRY = 128
HEADER = 92
ESP_TYPE = UUID("c12a7328-f81f-11d2-ba4b-00a0c93ec93b").bytes_le
LINUX_TYPE = UUID("0fc63daf-8483-4772-8e79-3d69d8477de4").bytes_le
DISK = UUID(int=0x10000).bytes_le


@dataclass(frozen=True)
class Partition:
    slot: int
    name: str
    first: int
    last: int
    kind: bytes = LINUX_TYPE


# Only numeric geometry used by the published unit test. All identifiers are synthetic.
DATA = Partition(80, "userdata", 3400200, 66315007)
ESP = Partition(81, "esp", 66315008, 66446079, ESP_TYPE)
OTHER = Partition(82, "other", 66446080, 105767679)
TARGET = Partition(83, "linux", 105767680, 129089279)
LAYOUT = (DATA, ESP, OTHER, TARGET)


def entries(parts):
    table = bytearray(COUNT * ENTRY)
    used = set()
    for part in parts:
        name = part.name.encode("utf-16le")
        if not (
            1 <= part.slot <= COUNT
            and part.slot not in used
            and 0 < len(name) <= 70
            and len(part.kind) == 16
        ):
            raise ValueError("Invalid synthetic partition")
        used.add(part.slot)
        struct.pack_into(
            "<16s16sQQQ72s",
            table,
            (part.slot - 1) * ENTRY,
            part.kind,
            UUID(int=part.slot).bytes_le,
            part.first,
            part.last,
            0,
            name,
        )
    return bytes(table)


def header(table, backup):
    if len(table) != COUNT * ENTRY:
        raise ValueError("Wrong table size")
    here, other, array = (LAST, 1, LAST - 4) if backup else (1, LAST, 2)
    block = bytearray(BLOCK)
    struct.pack_into(
        "<8sIIII4Q16sQIII",
        block,
        0,
        b"EFI PART",
        0x10000,
        HEADER,
        0,
        0,
        here,
        other,
        6,
        LAST - 5,
        DISK,
        array,
        COUNT,
        ENTRY,
        crc32(table),
    )
    struct.pack_into("<I", block, 16, crc32(block[:HEADER]))
    return bytes(block)


def fixture(parts=LAYOUT):
    """Return exactly the two buffers consumed by test_jinghu_shng_partition.c.

    Sector zero is deliberately blank. The backup array is not an input of that test.
    """
    table = entries(parts)
    return bytes(BLOCK) + header(table, False) + table, header(table, True)


def run_original(folder, sources, common, flags=()):
    """Use an isolated temporary directory and discard the upstream test's fixed LIVE labels."""
    primary, backup = folder / "synthetic-primary", folder / "synthetic-backup"
    first, last = fixture()
    primary.write_bytes(first)
    backup.write_bytes(last)
    exe = folder / "synthetic-gpt.exe"
    cmd = [
        "gcc",
        "-std=c11",
        "-O2",
        "-Wall",
        "-Wextra",
        "-Werror",
        *flags,
        "-UNDEBUG",
        "-I",
        common,
        sources / "test_jinghu_shng_partition.c",
        "-o",
        exe,
    ]
    subprocess.run(cmd, cwd=folder, check=True, timeout=60)
    result = subprocess.run(
        [exe, primary, backup], cwd=folder, check=True, capture_output=True, text=True, timeout=15
    )
    if (
        "region=[105767680..129089279]" not in result.stdout
        or "first=110225152 last=127002367" not in result.stdout
    ):
        raise ValueError("Unexpected geometry from the O80 host test")
    return "PASS synthetic O80 partition fixture: 24 KiB primary input and 4 KiB backup header, no block device"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True, type=Path, help="Boot 140 device checkout")
    parser.add_argument("--common", required=True, type=Path, help="XRING O1 common checkout")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        print(
            run_original(
                Path(scratch).resolve(),
                args.device.resolve() / "drivers/XringUfs",
                args.common.resolve() / "drivers/XringUfs",
            )
        )


if __name__ == "__main__":
    main()
