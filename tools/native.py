"""Build host-only C tests with simulated services and optional vendor firmware."""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

from . import discovery, handoff, ram_review
from .host import DLOAD, EDK, FDT_UNITS, STRICT, build_run, execute
from .sources import FDT_DIR, REPOS, ROOT, SOC
from .validation import require

DRIVERS = SOC / "drivers"


def firmware_fdt_objects(out):
    # Exercise the same small freestanding library as the ARM64 probe. Prefix
    # its names so host stdio and the test harness keep their normal C runtime.
    minimal = ROOT / "firmware/freestanding"
    names = ("memcmp", "memcpy", "memmove", "memchr", "strnlen", "strlen", "strrchr")
    options = [f"-D{symbol}=jh_fw_{symbol}" for symbol in names]
    compiled = []
    for source in [*FDT_UNITS, minimal / "strings.c"]:
        obj = out / (source.stem + ".host.o")
        execute(
            [
                "gcc",
                "-std=gnu11",
                "-O2",
                "-ffreestanding",
                "-fno-builtin",
                *options,
                "-I",
                FDT_DIR,
                "-I",
                minimal,
                "-c",
                source,
                "-o",
                obj,
            ]
        )
        compiled.append(obj)
    return compiled


def local_tests(out, merged=None):
    gd = ROOT / "drivers/Goodix"
    test = ROOT / "tests"
    fw = ROOT / "firmware"
    touch = build_run(
        out,
        "touch",
        [*STRICT, "-std=c11"],
        [
            test / "touch_test.c",
            test / "info_test.c",
            gd / "jh_frame.c",
            gd / "jh_spi.c",
            gd / "jh_info.c",
        ],
        [gd, DRIVERS / "XringSpi"],
    )
    fdt_objects = firmware_fdt_objects(out)
    synthetic = out / "synthetic.dtb"
    execute(["dtc", "-I", "dts", "-O", "dtb", "-o", synthetic, test / "o80_synthetic.dts"])
    probe = build_run(
        out,
        "probetest",
        [*STRICT, "-std=gnu11", "-fshort-wchar"],
        [test / "probe_test.c", fw / "probe.c", fw / "window.c", fw / "topology.c", *fdt_objects],
        [fw, EDK, EDK / "X64", DLOAD, FDT_DIR],
        [synthetic, merged] if merged else [synthetic],
    )
    require(touch.startswith("PASS ") and probe.startswith("PASS "), "Missing host test result")

    return {
        "touch": touch,
        "uefi": probe,
        "efi_fdt_synthetic": True,
        "efi_fdt_factory_replay": bool(merged),
        "freestanding_fdt_helpers": True,
        "handoff": handoff.test(out, synthetic, fdt_objects),
        "ram_review": ram_review.run(out, fdt_objects),
        "file_system": discovery.test(out),
    }


def references():
    recorded = json.loads((ROOT / "fixtures/firmware.json").read_text(encoding="utf-8"))
    manifest = (REPOS / "UniXNU-violin/proprietary-files.txt").read_text(encoding="utf-8")
    common = []
    for line in manifest.splitlines():
        if not line.startswith(("gpu/", "wireless/")):
            continue
        path, _, length, digest, _ = line.split(" | ")
        name = Path(path).name
        require(
            recorded["vendor/firmware/" + name] == {"sha256": digest, "bytes": int(length)},
            f"Vendor reference mismatch: {name}",
        )
        common.append(name)
    require(len(set(common)) == 4, "Expected four matches")
    return sorted(common)


def verify_raw_files(folder):
    records = json.loads((ROOT / "fixtures/firmware.json").read_text(encoding="utf-8"))
    files = {}
    for key, expected in records.items():
        path = folder / Path(key).name
        require(
            path.stat().st_size == expected["bytes"]
            and sha256(path.read_bytes()).hexdigest() == expected["sha256"],
            f"Firmware mismatch: {path.name}",
        )
        files[path.name] = path
    return files


ALLOCATORS = {
    "xring_dwc3_cdc": [("64u", "XR_CDC_DMA_TOTAL_BYTES", "dma")],
    "xring_usb_hotd": [
        ("4096", "XR_DCDC_P0_DMA_BYTES", "p0_dma"),
        ("4096", "XR_DCDC_P1_DMA_BYTES", "p1_dma"),
    ],
    "xring_mali_csf": [("4096U", "4096U", "dyn.pages[i]")],
}


def windows_malloc(source, out, name):
    code = source.read_text(encoding="utf-8")
    for align, size, var in ALLOCATORS[name]:
        before = f"aligned_alloc({align}, {size})"
        release = f"free({var})"
        require(code.count(before) == 1 and code.count(release) == 1, "Upstream allocator changed")
        code = code.replace(before, f"_aligned_malloc({size}, {align})").replace(
            release, "_aligned_" + release
        )
    dest = out / (name + "_windows.c")
    dest.write_text("#include <malloc.h>\n" + code, encoding="utf-8")
    return dest


def soc_tests(out, folder=None):
    blobs = verify_raw_files(folder) if folder else {}
    env = dict(os.environ)
    env.pop("VIOLIN_MT6639_FW_DIR", None)
    if folder:
        env["VIOLIN_MT6639_FW_DIR"] = str(folder)

    def run(src):
        name = src.stem.removeprefix("test_").removesuffix("_core")
        folder = src.parent.parent if src.parent.name == "tests" else src.parent
        cmd = ["g++", "-std=gnu++17"] if name == "shng_data" else ["gcc", "-std=gnu11"]
        sources = []
        args = []
        if name == "xring_mali_csf":
            sources.extend([folder / "XringMaliCsfCore.c", folder / "XringMaliCsfKmdCore.c"])
            if blobs:
                args.append(blobs["mali_csffw.bin"])
        if name == "xring_bt" and blobs:
            args.append(blobs["BT_RAM_CODE_MT6639_x12_dx3_1_hdr.bin"])
        if os.name == "nt" and name in ALLOCATORS:
            src = windows_malloc(src, out, name)
        log = build_run(out, name, [*cmd, "-O1"], [*sources, src], [folder], args, env)
        (out / (name + ".log")).write_text(log + "\n", encoding="utf-8")
        return name, log

    files = sorted(DRIVERS.rglob("test_*_core.c"))
    require(len(files) == 18, "O1 test set changed")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(run, files))
    result = {
        "test_programs": sorted(results),
        "passed": len(results),
        "mali_firmware_read": bool(blobs),
    }
    if blobs:
        match = re.search(
            r"test_live_mali_csffw \(sections=(\d+) mapped=(\d+) pages pt_tables=(\d+)\)",
            results["xring_mali_csf"],
        )
        require(match and match.groups() == ("9", "240", "10"), "Unexpected Mali host fixture")
        result["mali"] = {"sections": 9, "mapped_pages": 240, "page_tables": 10}
        require("real x12_dx3" in results["xring_mt6639"], "Wi-Fi binary input was skipped")
        require("full_suite_rc=0" in results["xring_bt"], "BT binary input failure")
        result["wifi"] = results["xring_mt6639"]
        result["bt"] = results["xring_bt"]
    return result
