"""Execute the currently selected DarwinBoot allocator on synthetic EFI descriptors."""

from .board import descriptors
from .host import DLOAD, EDK, STRICT, build_run
from .sources import ROOT
from .validation import require


def replay(out, profile):
    src = (DLOAD / "DarwinBoot.c").read_text(encoding="utf-8")

    def take(first, stop):
        start = src.index(first)
        return src[start : src.index(stop, start)]

    code = take("#define BLOCK_SIZE", "// Where the parts of the loaded image go")
    code += take("STATIC\nEFI_STATUS\nGetMap (", "// Large diagnostic text")
    code += take(
        "STATIC\nEFI_STATUS\nAllocateWindow (", "// The window of a kernel that accepts excluded ranges"
    )
    lo, hi = descriptors()["System RAM Main"]
    window = int(profile["payload"]["adt"]["owned_memory_size"], 0)
    constants = f"#define MAIN_START {lo}ULL\n#define MAIN_END {hi}ULL\n#define REQUEST {window}ULL\n"
    (out / "allocation_subset.h").write_text(constants + code, encoding="utf-8")
    result = build_run(
        out,
        "allocation",
        [*STRICT, "-std=gnu11", "-fshort-wchar"],
        [ROOT / "tests/allocation_test.c", ROOT / "firmware/window.c"],
        [EDK, EDK / "X64", out, ROOT / "firmware"],
    )
    require(result.startswith("PASS "), "Allocation replay")
    return {
        "test": result,
        "request_bytes": window,
        "zero_bias_first": hex(lo),
        "example_link_run": 52652010688,
        "example_bias_first": "0x10d004000",
        "offline_dts_start": "0x110000000",
        "dts_base_enforced": False,
        "actual_allocation_performed": False,
    }
