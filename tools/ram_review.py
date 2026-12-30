"""Compare Mu and the O80 probe on the same generated device trees. No live map or allocation."""

import json
import subprocess
import tempfile
from pathlib import Path

from . import ram
from .host import execute
from .ram_detail import details
from .ram_topology import compile_checker, stock_summary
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
    mu = ram.compile_adapter(out)
    checker = compile_checker(out, objects)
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
        summary = stock_summary(checker, dtb)
        detail = details(checker, mu, dtb)
        require(detail["parser_result"] == original, "Inconsistent Mu result")
        require(len(detail["banks"]) == 3, "Expected three ranges")
        fixed = sum("reg" in record for record in detail["reserved"])
        pools = len(detail["reserved"]) - fixed
        header_count = len(detail["memreserve"])
        require((fixed + header_count, header_count, pools) == counts, "Reservation detail mismatch")
        require(summary["bank_bytes"] == [3 << 30, 8 << 30, 1 << 30], f"{name}: unexpected banks")
        require(
            tuple(summary[k] for k in ("fixed", "header_subset", "dynamic")) == counts,
            f"{name}: inconsistent sample counts",
        )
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
