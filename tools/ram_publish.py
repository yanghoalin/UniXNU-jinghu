"""Exercise Mu's O80 handoff choices on host buffers only, after the pure parser tests."""

from .host import STRICT, execute
from .sources import ROOT
from .validation import require


def host_model(header):
    # Keep all branching, validation and published fields. Substitute only the
    # three address translations. The cache maintenance instruction is not run.
    marker = "static inline\nUINT64\nO1DetectAndPublishDynamicRam ("
    require(header.count(marker) == 1, "Unexpected publication function")
    start = header.index(marker)
    context = """
static volatile O1_RAM_HANDOFF synthetic_ram;
static volatile UINT64 synthetic_fdt[2];
static UINT8 input_tree[O1_FDT_MAX_SIZE];
"""
    tail = header[start:]
    for pattern, replacement, count in [
        ("(volatile O1_RAM_HANDOFF *)(UINTN)O1_RAM_HANDOFF_BASE_ADDR", "&synthetic_ram", 3),
        ("(volatile UINT64 *)(UINTN)O1_FDT_HANDOFF_BASE_ADDR", "synthetic_fdt", 1),
        ("(CONST UINT8 *)(UINTN)FdtPa", "input_tree", 1),
        ("#ifdef __aarch64__", "#if 0 /* host replay, no cache maintenance */", 1),
    ]:
        require(tail.count(pattern) == count, "O1 handoff substitution changed")
        tail = tail.replace(pattern, replacement)
    require("HANDOFF_BASE_ADDR" not in tail and "(UINTN)" not in tail, "Unexpected physical reference")
    return header[:start] + context + tail


def replay(out, include, header):
    caller = include.parents[3] / "Platforms/Xiaomi/jinghuPkg/Library/MemoryMapLib/MemoryMapLib.c"
    require(
        "O1DetectAndPublishDynamicRam (0x2FFFFE000ULL, 12ULL * SIZE_1GB)"
        in caller.read_text(encoding="utf8"),
        "Review updated board defaults",
    )
    generated = out / "publish_model.h"
    generated.write_text(host_model(header), encoding="utf8", newline="\n")
    exe = out / "publish_test.exe"
    execute([*STRICT, "-std=c11", "-I", out, ROOT / "tests/ram_publish.c", "-o", exe])
    samples = ["8-gib", "12-gib", "cuts-test-window", "too-little-main"]
    result = execute([exe, *(out / (name + ".dtb") for name in samples)])
    require(result.startswith("PASS "), "Handoff replay did not complete")
    return {"test": result, "physical_access": False, "live_cache_observed": False}
