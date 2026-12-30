"""Exercise the pinned DarwinBoot C parser with this board's generated ADT."""

import ast
import struct
import subprocess

from .sources import CORE, ROOT
from .validation import require

PACKAGE = CORE / "drivers/DarwinBoot"
DRIVER = PACKAGE / "DarwinBootPkg/Driver"


def constants(script):
    upstream = (PACKAGE / "Test" / script).read_text(encoding="utf-8")
    return {
        a.targets[0].id: a.value.value
        for a in ast.parse(upstream).body
        if isinstance(a, ast.Assign)
        and isinstance(a.targets[0], ast.Name)
        and isinstance(a.value, ast.Constant)
        and isinstance(a.value.value, str)
    }


def between(source, start, end):
    i = source.index(start)
    return source[i : source.index(end, i)]


def place_image(source):
    return between(
        source, "STATIC\nVOID\nPlaceImage (", "// The table for free memory outside the window"
    )


def harness():
    definitions = constants("test-adt-window.py")
    source = (DRIVER / "DarwinBoot.c").read_text(encoding="utf-8")

    wrapper = (
        definitions["preamble"]
        + between(source, "STATIC\nBOOLEAN\nAdtNode (", "STATIC\nBOOLEAN\nValidTrustCaches")
        + place_image(source)
        + definitions["entry"]
        + (ROOT / "tests/loader_main.c").read_text(encoding="utf-8")
    )
    return DRIVER, wrapper


def validate(compiler, board, fdt, work):
    from .upstream import devicetree as dt

    driver, wrapper = harness()
    source = work / "loader_reader.c"
    source.write_text(wrapper, encoding="utf-8", newline="\n")
    exe = work / "loader_reader.exe"
    subprocess.run(
        [compiler, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", driver, source, "-o", exe],
        check=True,
    )
    raw = dt.generate(fdt, board, unique_chip_id="1")
    expected = int(board["payload"]["adt"]["owned_memory_size"], 0)
    offset = raw.index(b"darwinboot-memory-size\0") + 36

    def run(blob):
        return subprocess.run([exe], input=blob, stdout=subprocess.PIPE, check=True).stdout.strip()

    require(run(raw) == str(expected).encode("ascii"), "DarwinBoot rejected jinghu ADT")
    bad = [raw[:-1], raw + b"\0", raw[:offset] + struct.pack("<Q", expected + 1) + raw[offset + 8 :]]
    for blob in bad:
        require(run(blob) == b"REJECT", "DarwinBoot should reject invalid ADT")
    return {"consumed_bytes": len(raw), "window": expected, "negative_cases": len(bad)}
