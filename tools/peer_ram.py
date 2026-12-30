"""Cross-check three RAM calculations using one synthetic tree per scenario."""

import subprocess
import sys
from hashlib import sha256

from . import ram, ram_review
from .host import STRICT, execute
from .peer_inputs import O80
from .sources import FDT_DIR, ROOT
from .validation import require


def build(out, repo, flags=()):
    objects = None
    if sys.platform == "win32":
        from .native import firmware_fdt_objects

        objects = firmware_fdt_objects(out)
    program = out / "capacity.exe"
    fw = ROOT / "firmware"
    execute(
        [
            *STRICT,
            "-std=gnu11",
            *flags,
            "-I",
            repo / O80,
            "-I",
            repo / "drivers/handoff",
            "-I",
            fw,
            *(["-I", FDT_DIR] if objects else []),
            ROOT / "tests/peer_capacity.c",
            repo / O80 / "O80Capacity.c",
            fw / "topology.c",
            *(objects or ["-lfdt"]),
            "-o",
            program,
        ]
    )
    return program


def cases():
    # A model of capacity, not measurements from a 16 GiB tablet.
    for main, high in ((8, 1), (8, 5), (9, 4), (10, 3), (11, 2), (12, 1)):
        sku = 3 + main + high
        end = (4 + main) * ram.GIB - 8192
        yield f"banks-3-{main}-{high}", ram.model(main, "", high_gib=high), sku, "ok", end, end, high
    # The static factory layout cannot substantiate the 12 GiB product label.
    end = 8 * ram.GIB - 8192
    yield "8-observed-12-labelled", ram.model(4, ""), 12, "geometry", end, end, 1
    statuses = {
        "crosses-main": "fixed",
        "33-extents": "input",
        "reordered": "input",
        "9-tuples": "handoff",
        "header": "handoff",
        "unplaced": "identity",
    }
    for name, reserved, header, original, prefix, _ in ram_review.layouts():
        yield name, ram.model(8, reserved, header), 12, statuses.get(name, "ok"), original, prefix, 1


def run(out, repo, flags=()):
    adapter = ram.compile_adapter(out)
    peer = build(out, repo, flags)
    results = {}
    for name, source, sku, status, expected, cap, high in cases():
        dtb = out / f"cross-{name}.dtb"
        data = source.encode("ascii")
        subprocess.run(
            ["dtc", "-I", "dts", "-O", "dtb", "-o", dtb, "-"],
            input=data,
            check=True,
            timeout=10,
        )
        mu = execute([adapter, dtb]).split()
        require(len(mu) == 3 and int(mu[2]) == expected, f"Mu changed in {name}: {mu}")
        code, local, end4, end16, excluded = execute([peer, dtb, str(sku), *mu]).split()
        require(code == status and int(local) == cap, f"{name}: peer={code} prefix={local}")
        boundary = (cap, cap & ~0x3FFF, high * ram.GIB) if code == "ok" else (0, 0, 0)
        require(tuple(map(int, (end4, end16, excluded))) == boundary, f"{name}: capacity range")
        results[name] = {
            "dts_sha256": sha256(data).hexdigest(),
            "sku_gib": sku,
            "mu": hex(int(mu[2])),
            "local_fixed_prefix": hex(int(local)) if int(local) else None,
            "peer": code,
            "peer_4k": hex(int(end4)) if code == "ok" else None,
            "peer_16k": hex(int(end16)) if code == "ok" else None,
            "high_excluded": hex(int(excluded)) if code == "ok" else None,
        }
    return results
