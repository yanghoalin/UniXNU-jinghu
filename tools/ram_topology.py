"""Compile and read the same bounded O80 topology adapter for fixtures and local factory trees."""

from .host import STRICT, execute
from .sources import FDT_DIR, ROOT
from .validation import require

MAX_RAM = 32 << 30


def bank_sizes(values):
    require(isinstance(values, list) and 1 <= len(values) <= 8, "Expected 1 to 8 memory ranges")
    require(all(type(n) is int and n > 0 and n % 4096 == 0 for n in values), "Invalid bank size")
    require(sum(values) <= MAX_RAM, "Unexpected total RAM")
    return values


def compile_checker(out, objects=None):
    """Use pinned objects for the full suite, or the system libfdt for the small Linux command."""
    checker = out / "prefix_check.exe"
    fw = ROOT / "firmware"
    flags = ["-I", FDT_DIR] if objects else []
    inputs = [ROOT / "tests/prefix_check.c", fw / "topology.c"]
    execute([*STRICT, "-std=gnu11", "-I", fw, *flags, *inputs, *(objects or ["-lfdt"]), "-o", checker])
    return checker


def stock_summary(checker, dtb):
    text = execute([checker, dtb.resolve(), "--summary"])
    fixed, header, dynamic, count, *sizes = map(int, text.split())
    require(count == len(sizes), "Unexpected bank count")
    return {"bank_bytes": bank_sizes(sizes), "fixed": fixed, "header_subset": header, "dynamic": dynamic}
