"""Calculate a candidate layout, then check the same inputs in an isolated host buffer."""

import subprocess
import sys

from .validation import require

PAGE = 1 << 14
BLOCK = 1 << 25


def align(value, unit):
    return (value + unit - 1) & -unit


def candidate(kernel, bounds):
    base = int(kernel["virtual_base"], 16)
    span = kernel["span_bytes"]
    pc = int(kernel["entry_pc"], 16)
    low, high = bounds
    start = align(low, BLOCK) + base % BLOCK
    require(0 < low < high < 1 << 64 and start + span <= high, "Offline sample is too small")
    require(start % PAGE == 0 and base <= pc < base + span, "Unexpected 16 KiB layout or entry")
    return start, start + (pc - base)


def verify(kernel, bounds, size, expected_window, values):
    start, entry = candidate(kernel, bounds)
    window, args, tree, used = values
    require(window == expected_window and start + window <= bounds[1], "ADT window does not fit")
    require(args == align(start + kernel["span_bytes"], PAGE), "Unexpected boot_args address")
    require(tree == args + PAGE and size > 0, "Unexpected device-tree address")
    require(start + used == align(tree + size, PAGE) and used <= window - BLOCK, "Insufficient space")
    return {
        "sample_base": hex(start),
        "image_bias": hex(start % BLOCK),
        "sample_entry": hex(entry),
        "args": hex(args),
        "tree": hex(tree),
        "adt_bytes": size,
        "used_bytes": used,
        "window_bytes": window,
        "efi_allocation_performed": False,
        "synthetic_identity": True,
    }


def replay(ctx, kernel, data, out):
    from .linked_copy import copy_and_verify
    from .loader import harness
    from .stock import ranges
    from .upstream import devicetree as dt
    from .validation import one

    fdt = dt.compile_hardware(ctx)
    root = dt.read_fdt(fdt.read_bytes())
    memory = one(
        node for node in root.walk() if node.strings("device_type") == ["memory"] and node.enabled()
    )
    bounds = one(ranges(memory))
    raw = dt.generate(fdt, ctx.board, unique_chip_id="1")
    expected = int(ctx.board["payload"]["adt"]["owned_memory_size"], 0)
    start, _ = candidate(kernel, bounds)
    driver, wrapper = harness()
    src = out / "linked-layout.c"
    exe = out / "linked-layout.exe"
    src.write_text(wrapper, encoding="utf8", newline="\n")
    compiler = "clang" if sys.platform == "darwin" else "gcc"
    subprocess.run(
        [compiler, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", driver, src, "-o", exe],
        check=True,
        timeout=90,
    )
    result = subprocess.run(
        [exe, str(start), str(kernel["span_bytes"])],
        input=raw,
        capture_output=True,
        check=True,
        timeout=10,
    )
    layout = verify(kernel, bounds, len(raw), expected, tuple(map(int, result.stdout.split())))
    return layout, copy_and_verify(compiler, out, kernel, data, raw, layout)
