"""Opt-in local evidence for a merged factory O80 DTB. Contains physical ranges."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import ram
from .host import execute
from .ram_sample import SKUS, validate
from .ram_topology import compile_checker, stock_summary
from .validation import require


def details(checker, mu, tree):
    rows = execute([checker, tree.resolve(), "--details"]).splitlines()
    banks, reserved, header = [], [], []
    for row in rows:
        kind, low, high, *flags = row.split()
        bounds = [hex(int(low)), hex(int(high))]
        if kind in ("bank", "header"):
            (banks if kind == "bank" else header).append(bounds)
            continue
        status, no_map, reusable = flags
        require(kind in ("pool", "reg"), "Unknown reservation")
        item = {"size": bounds[0]} if kind == "pool" else {"reg": bounds}
        reserved.append({**item, "status": status, "no_map": no_map == "1", "reusable": reusable == "1"})

    run = subprocess.run([mu, tree], capture_output=True, text=True, timeout=10)
    require(run.returncode in (0, 1), "Mu adapter could not inspect the DTB")
    result = {"rejected": True}
    if not run.returncode:
        total, second, end = map(int, run.stdout.split())
        result = {"total_gib": total / ram.GIB, "bank1_gib": second / ram.GIB, "end_exclusive": hex(end)}
    return {
        "address_cells": 2,
        "size_cells": 2,
        "banks": banks,
        "reserved": reserved,
        "memreserve": header,
        "parser_sha256": ram.HEADER,
        "parser_result": result,
    }


def report(path, sku, build):
    with path.open("rb") as stream:
        data = stream.read((2 << 20) + 1)
    require(40 <= len(data) <= 2 << 20, "Invalid DTB size")
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        tree = folder / "input.dtb"
        tree.write_bytes(data)
        objects = None
        if sys.platform == "win32":
            from .native import firmware_fdt_objects
            from .sources import check

            check()
            objects = firmware_fdt_objects(folder)
        checker = compile_checker(folder, objects)
        summary = stock_summary(checker, tree)
        validate(
            {
                "format": "jinghu-ram-v1",
                "sku": sku,
                "build": build,
                "factory": summary,
                "memtotal_kib": None,
                "page_bytes": None,
                "android_reg_bytes": None,
            }
        )
        return {
            "format": "jinghu-static-v1",
            "device": {"model": "jinghu", "sku": sku, "build": build},
            "source": {"kind": "factory-merged-dtb", "sha256": sha256(data).hexdigest()},
            **details(checker, ram.compile_adapter(folder), tree),
            "unavailable_reason": {"android": "outside_static_input", "efi": "outside_static_input"},
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--factory-dtb", type=Path, required=True)
    parser.add_argument("--sku", choices=SKUS, required=True)
    parser.add_argument("--build", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = report(args.factory_dtb, args.sku, args.build)
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")
    print("Local static report contains physical addresses. Review before sharing.")
