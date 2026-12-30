"""Build or compare an allowlisted O80 memory summary. No USB or device access."""

import argparse
import json
from pathlib import Path
import re
import struct
import sys
from tempfile import TemporaryDirectory

from .ram_topology import MAX_RAM, bank_sizes, compile_checker, stock_summary
from .sources import ROOT
from .validation import require

REFERENCE = ROOT / "fixtures/ram-12-512.json"
SKUS = ("12+256", "12+512", "16+512", "16+1024")


def runtime_sizes(data):
    """Decode only /memory@0/reg on a board with two address and two size cells."""
    require(0 < len(data) <= 128 and len(data) % 16 == 0, "Expected raw big-endian memory tuples")
    ranges = list(struct.iter_unpack(">QQ", data))
    end = 0
    for addr, size in sorted(ranges):
        require(addr % 4096 == 0 and end <= addr and addr + size <= 1 << 40, "Invalid memory range")
        end = addr + size
    return bank_sizes([size for _, size in ranges])


def read_stock(dtb):
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        objects = None
        if sys.platform == "win32":
            from .native import firmware_fdt_objects
            from .sources import check

            check()
            objects = firmware_fdt_objects(folder)
        return stock_summary(compile_checker(folder, objects), dtb)


def validate(item):
    require(
        type(item) is dict
        and set(item)
        == {"format", "sku", "build", "memtotal_kib", "page_bytes", "android_reg_bytes", "factory"},
        "Invalid summary fields",
    )
    require(item["format"] == "jinghu-ram-v1" and item["sku"] in SKUS, "Unexpected sample format")
    build = item["build"]
    require(
        build is None
        or (
            isinstance(build, str)
            and re.fullmatch(r"OS\d{1,2}\.\d{1,3}\.\d{1,3}\.\d{1,3}\.[A-Z]OXCNXM", build)
        ),
        "Unexpected HyperOS build",
    )
    mem = item["memtotal_kib"]
    require(mem is None or (type(mem) is int and 0 < mem <= MAX_RAM // 1024), "Invalid MemTotal")
    page = item["page_bytes"]
    require(page is None or (type(page) is int and page in (4096, 16384, 65536)), "Invalid page size")
    if item["android_reg_bytes"] is not None:
        bank_sizes(item["android_reg_bytes"])
    dtb = item["factory"]
    if dtb is not None:
        require(
            build
            and type(dtb) is dict
            and set(dtb) == {"bank_bytes", "fixed", "header_subset", "dynamic"},
            "Expected a versioned factory summary",
        )
        bank_sizes(dtb["bank_bytes"])
        require(
            all(
                type(dtb[k]) is int and 0 <= dtb[k] <= 65536
                for k in ("fixed", "dynamic", "header_subset")
            ),
            "Invalid reservation counts",
        )
        require(dtb["header_subset"] <= dtb["fixed"] <= 128, "Invalid reservation subset")
    require(
        any(x is not None for x in (mem, item["android_reg_bytes"], dtb)), "Missing memory observation"
    )
    return item


def comparison(left, right):
    for item in (left, right):
        validate(item)

    def compared(name, field):
        a, b = left[name], right[name]
        return field(a, b) if a is not None and b is not None else None

    same = compared("build", lambda a, b: a == b)
    return {
        "reference_sku": left["sku"],
        "other_sku": right["sku"],
        "same_build": same,
        "memtotal_delta_kib": compared("memtotal_kib", lambda a, b: b - a),
        "page_size_matches": compared("page_bytes", lambda a, b: a == b),
        "android_reg_delta_bytes": compared("android_reg_bytes", lambda a, b: sum(b) - sum(a)),
        "same_factory_fields": compared("factory", lambda a, b: a == b) if same else None,
        "efi_map_observed": False,
    }


def read_report(path):
    with path.open("rb") as f:
        data = f.read(4097)
    require(len(data) <= 4096, "Oversized report")
    return validate(json.loads(data.decode("utf-8-sig")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sku", choices=SKUS)
    mode.add_argument("--compare", type=Path)
    parser.add_argument("--build")
    parser.add_argument("--memtotal-kib", type=int)
    parser.add_argument("--page-bytes", type=int)
    parser.add_argument("--android-reg", type=Path)
    parser.add_argument("--factory-dtb", type=Path)
    parser.add_argument(
        "--out", type=Path, help="Write a new summary file without overwriting an existing file"
    )
    args = parser.parse_args()
    if args.compare:
        if any(
            x is not None
            for x in (args.build, args.memtotal_kib, args.page_bytes, args.android_reg, args.factory_dtb)
        ):
            parser.error("Compare mode takes a saved summary")
        result = comparison(read_report(REFERENCE), read_report(args.compare))
    else:
        banks = None
        if args.android_reg:
            with args.android_reg.open("rb") as f:
                banks = runtime_sizes(f.read(129))
        result = validate(
            {
                "format": "jinghu-ram-v1",
                "sku": args.sku,
                "build": args.build,
                "memtotal_kib": args.memtotal_kib,
                "page_bytes": args.page_bytes,
                "android_reg_bytes": banks,
                "factory": read_stock(args.factory_dtb) if args.factory_dtb else None,
            }
        )
    encoded = json.dumps(result, indent=2, ensure_ascii=True) + "\n"
    if args.out:
        with args.out.open("x", encoding="utf8", newline="\n") as out:
            out.write(encoded)
    else:
        print(encoded, end="")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, TypeError):
        sys.exit("Invalid or unavailable input. Check versions, units and optional tools locally.")
