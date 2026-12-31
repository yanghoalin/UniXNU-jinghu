"""Cross-check Boot 140 partition selection and read-only block translation on synthetic bytes."""

import argparse
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from . import boot140
from .host import SANITIZERS, STRICT, build_run
from .partition_fixture import (
    BLOCK,
    DATA,
    ESP,
    LAST,
    LAYOUT,
    LINUX_TYPE,
    OTHER,
    TARGET,
    Partition,
    fixture,
    run_original,
)
from .sources import ROOT, SOC, fetch_source, pins, verify
from .validation import require

DEVICE_FILES = {
    "JinghuShngPartition.h": "0c08abaacc21211df20729d6857e4ee63c0c5fc8290d78c2e47032a4acba7f75",
    "test_jinghu_shng_partition.c": "2a483f05439ff96cc95bfa641dedc6217e6dd85b87f09a6b1bd5a12bdd6b740b",
}
COMMON_FILES = {
    "ShngDataCore.h": "add87898c4750813975df96bd3635178d864e12e0e8a28684c02018ff384744f",
    "ShngRootCore.h": "b91da7cf5af68523a1d5d5b3829c4f66d2568edeab91f3e42b6f71a680009e42",
}

OK, MAGIC, CRC, NO_TAIL, OVERLAP, BOUNDS = 0, -2, -3, -5, -6, -8


def cases():
    def case(label, parts=LAYOUT, *, backup=OK, region=OK, esp=OK, target=TARGET, flip=None):
        raw = bytearray(b"".join(fixture(parts)))
        if flip is not None:
            raw[flip] ^= 1
        lo, hi = (0, 0) if region else (target.first, target.last)
        size = 0 if esp else ESP.last - ESP.first + 1
        window = int(not backup and not region and (lo, hi) == (TARGET.first, TARGET.last))
        return label, raw, (backup, region, esp, lo, hi, size, window)

    dedicated = replace(OTHER, name="unixnu")
    yield case("linux")
    yield case("unixnu-only", (*LAYOUT[:3], replace(TARGET, name="unixnu")))
    yield case("prefer-unixnu", (DATA, ESP, dedicated, TARGET), target=dedicated)
    yield case("no-esp", (DATA, OTHER, TARGET), esp=NO_TAIL)
    yield case("no-free-tail", (replace(DATA, last=LAST - 5),), region=NO_TAIL, esp=NO_TAIL)
    yield case("occupied-tail", LAYOUT[:3], region=OVERLAP)
    yield case("unnamed-gap", (DATA,), esp=NO_TAIL, target=Partition(1, "tail", DATA.last + 1, LAST - 5))
    yield case("duplicate-target", (*LAYOUT, Partition(1, "linux", 20, 24)), region=OVERLAP)
    yield case("overlap", (*LAYOUT, Partition(1, "other", TARGET.last, TARGET.last)), region=OVERLAP)
    yield case("duplicate-esp", (*LAYOUT, replace(ESP, slot=1, first=100, last=9000)), esp=OVERLAP)
    yield case("wrong-esp-type", (DATA, replace(ESP, kind=LINUX_TYPE), OTHER, TARGET), esp=MAGIC)
    yield case("small-esp", (DATA, replace(ESP, last=ESP.first + 4094), OTHER, TARGET), esp=BOUNDS)
    yield case("esp-neighbor", (*LAYOUT, Partition(2, "other", ESP.first, ESP.first)), esp=OVERLAP)
    yield case("bad-main-header", flip=BLOCK + 16, region=CRC, esp=CRC)
    yield case("bad-main-entries", flip=2 * BLOCK + 1, region=CRC, esp=CRC)
    yield case("bad-backup-header", flip=6 * BLOCK + 16, backup=CRC)


def stage(folder, fetch):
    boot140.prepare(fetch)
    spec = pins()[SOC.name]
    if fetch:
        fetch_source(SOC.name, spec)
    verify(SOC, spec["commit"])
    for name, digest in DEVICE_FILES.items():
        (folder / name).write_bytes(boot140.source("drivers/XringUfs/" + name, digest))
    for name, digest in COMMON_FILES.items():
        (folder / name).write_bytes(boot140.blob(SOC, "drivers/XringUfs/" + name, digest))


def run(folder, flags, fetch):
    stage(folder, fetch)
    original = run_original(folder, folder, folder, flags)
    records = list(cases())
    batch = folder / "synthetic-batch"
    batch.write_bytes(b"".join(data for _, data, _ in records))
    result = build_run(
        folder,
        "partitions",
        [*STRICT, "-std=c11", *flags, "-UNDEBUG"],
        [ROOT / "tests/ufs_boot140.c"],
        [folder],
        [batch],
    )
    for (label, _, expected), line in zip(records, result.splitlines(), strict=True):
        actual = tuple(map(int, line.split()))
        require(actual == expected, f"{label}: {actual} differs from {expected}")
    checked = sum(expected[-1] for _, _, expected in records)
    return [
        original,
        (
            f"PASS Boot 140: {len(records)} synthetic layouts, {checked} read-only windows, "
            f"{checked * 35} reads and {checked * 35} write requests checked by translation only"
        ),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        print(*run(Path(temp).resolve(), SANITIZERS if args.sanitize else (), args.fetch), sep="\n")


if __name__ == "__main__":
    main()
