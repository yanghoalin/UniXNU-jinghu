"""Compare Mu and the O80 probe on the same generated device trees. No live map or allocation."""

import json
import subprocess
import tempfile
from pathlib import Path

from . import ram
from .host import STRICT, execute
from .sources import FDT_DIR, ROOT
from .validation import require

MAIN = 0x10C000000
DEFAULT = 0x2FFFFE000
EARLY = 0x180000000
LATE = 0x2F0000000


def node(*starts):
    values = ", ".join(f"<{s >> 32} {s & 0xFFFFFFFF:#x} 0 0x2000>" for s in starts)
    return f"region@{starts[0]:x} {{ reg = {values}; }};"


def layouts():
    # Independent reproduction of the four layout classes reported by ericzhi in issue #1.
    # The two expected ends are for the pinned Mu revision and for the diagnostic prefix.
    later = [LATE + i * 0x10000 for i in range(32)]
    many = " ".join(map(node, later))
    yield "ends-at-main", node(MAIN - 0x2000), "", DEFAULT, DEFAULT, (1, 0, 0)
    yield "crosses-main", node(MAIN - 0x1000), "", DEFAULT, 0, (1, 0, 0)
    yield "32-extents", many, "", LATE, LATE, (32, 0, 0)
    yield "33-extents", many + node(EARLY), "", LATE, EARLY, (33, 0, 0)
    yield "reordered", node(EARLY) + many, "", EARLY, EARLY, (33, 0, 0)
    yield "8-tuples", node(*later[:8]), "", LATE, LATE, (8, 0, 0)
    yield "9-tuples", node(*later[:8], EARLY), "", LATE, EARLY, (9, 0, 0)
    header = f"/memreserve/ {EARLY:#x} 0x2000;"
    yield "header", "", header, DEFAULT, EARLY, (1, 1, 0)
    yield "both", node(EARLY), header, EARLY, EARLY, (2, 1, 0)
    yield "unplaced", "pool { size = <0 0x400000>; };", "", DEFAULT, DEFAULT, (0, 0, 1)


def run(out, objects=None):
    """Use pinned objects for the full suite, or the system libfdt for the small Linux command."""
    mu = ram.compile_adapter(out)
    checker = out / "prefix_check.exe"
    fw = ROOT / "firmware"
    flags = ["-I", FDT_DIR] if objects else []
    inputs = [ROOT / "tests/prefix_check.c", fw / "topology.c"]
    execute([*STRICT, "-std=gnu11", "-I", fw, *flags, *inputs, *(objects or ["-lfdt"]), "-o", checker])
    observed = {}
    for name, reserved, header, expected_mu, expected_prefix, counts in layouts():
        dtb = out / f"prefix-{name}.dtb"
        subprocess.run(
            ["dtc", "-I", "dts", "-O", "dtb", "-o", dtb, "-"],
            input=ram.model(8, reserved, header).encode("ascii"),
            check=True,
            timeout=10,
        )
        original = ram.read(mu, dtb, 8, expected_mu)
        end, *totals = map(int, execute([checker, dtb]).split())
        require(tuple(totals) == counts, f"{name}: fixed/header/dynamic counts {totals}")
        require(end == expected_prefix and end <= expected_mu, f"{name}: unexpected prefix {end:#x}")
        observed[name] = {
            "mu_end": original["end_exclusive"],
            "fixed_prefix_end": hex(end) if end else None,
            "unplaced": totals[2],
        }
    return {"cases": observed, "live_map_verified": False, "device_access": False}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(run(Path(folder)), indent=2))
