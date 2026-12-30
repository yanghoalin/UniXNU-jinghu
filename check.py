"""Repeat the jinghu source, firmware and host checks, fully offline."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from tools import sources
from tools.sources import ASSETS, CORE, ROOT
from tools.validation import require

OUT = ROOT / "build"


def fixture(name):
    return json.loads((ROOT / f"fixtures/{name}.json").read_text(encoding="utf-8"))


def test_guards():
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful() or result.testsRun < 28:
        raise RuntimeError("Guard tests failed or missing")
    return result.testsRun


def porting_record():
    import tomllib

    subprocess.run(
        [sys.executable, "-X", "utf8", CORE / "scripts/porting-record.py", "check", "--device", ROOT],
        cwd=ROOT,
        check=True,
    )
    return len(tomllib.loads((ROOT / "porting.toml").read_text(encoding="utf-8"))["area"])


def cross_build():
    from tools import cross

    zig = ASSETS / "pkgs/ziglang" / ("zig.exe" if os.name == "nt" else "zig")
    if not zig.is_file():
        env_path = shutil.which("zig")
        if not env_path:
            raise RuntimeError("Zig 0.14.1 is needed for --cross and --full")
        zig = Path(env_path).resolve()
    if subprocess.check_output([zig, "version"], text=True).strip() != "0.14.1":
        raise ValueError("Expected Zig 0.14.1")
    return cross.run(zig, OUT)


def verify_inputs(folder, lib):
    from tools import goodix, stock

    actual = stock.collect(folder, lib.resolve(), OUT / "merged-o80.dtb")
    require(actual == fixture("o80"), "Reconstructed O80 reference changed")
    info = goodix.inspect(folder)
    require(info == fixture("goodix"), "Goodix headers differ")
    return {
        "device_tree_images_verified": 2,
        "goodix": info,
        "overlay_index": actual["overlay_index"],
        "overlay_id": actual["overlay_id"],
        "overlay_count": actual["overlay_count"],
    }


def verify(args):
    print("Checking pinned local sources...", flush=True)
    revisions = sources.check()
    from tools import (
        allocation,
        board,
        display,
        firmware_events,
        integration,
        loader,
        native,
        ota,
        patches,
        ram,
        storage,
        thp,
    )

    status, fdt = integration.configure(OUT)
    profile = status["board"]
    data = {
        "scope": "offline-only",
        "xnu_linked": False,
        "flashable": False,
        "device_booted": False,
        "sources": revisions,
        "configuration": integration.summary(status),
        "porting_areas": porting_record(),
        "guard_tests": test_guards(),
        "hardware_tree": board.verify_files(fdt, profile),
        "matching_firmware_inventory": native.references(),
    }
    data["darwinboot"] = loader.validate("gcc", profile, fdt, OUT)
    data["allocation"] = allocation.replay(OUT, profile)
    data["display"] = display.run(OUT)
    data["firmware_events"] = firmware_events.run(OUT)
    data["storage"] = storage.run(OUT)
    data["thp"] = thp.run(OUT)
    folder = None
    if args.full:
        folder = ASSETS / "ota"
        if args.ota or (folder / "cache").is_dir():
            source = args.ota.resolve() if args.ota else folder / "cache"
            folder = OUT / "ota-replay"
            data["ota"] = ota.extract(source, folder)
        data["factory"] = verify_inputs(folder, args.libfdt)
    stock_tree = OUT / "merged-o80.dtb" if args.full else None
    data["dynamic_ram"] = ram.run(OUT, stock_tree)
    data["host"] = native.local_tests(OUT, stock_tree)
    data["soc"] = native.soc_tests(OUT, folder)
    if args.cross or args.full:
        data["cross"] = cross_build()
    print("Checking XNU series and compiling the extracted CPU/timer functions...", flush=True)
    data["patches"] = patches.verify_patch_stack(status, OUT)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cross", action="store_true", help="Build ARM64e objects and ARM64 EFI diagnostic"
    )
    parser.add_argument("--full", action="store_true", help="Include local factory inputs and --cross")
    parser.add_argument("--ota", type=Path, help="Pinned local ZIP or range directory for --full")
    parser.add_argument("--libfdt", type=Path, default=ASSETS / "toolbin/libfdt-1.dll")
    args = parser.parse_args()
    if args.ota and not args.full:
        parser.error("--ota requires --full")
    os.environ["PATH"] = str(ASSETS / "toolbin") + os.pathsep + os.environ["PATH"]
    os.environ.update(PYTHONUTF8="1", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
    if (ASSETS / "pkgs").is_dir():
        sys.path.insert(0, str(ASSETS / "pkgs"))
    OUT.mkdir(exist_ok=True)
    results = OUT / "results.json"

    def save(data):
        tmp = OUT / "results.tmp"
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        tmp.replace(results)

    save({"status": "incomplete", "scope": "offline-only"})
    data = verify(args)
    save(
        {
            "status": "passed",
            "mode": "full" if args.full else "cross" if args.cross else "standard",
            **data,
        }
    )
    print(
        f"PASS: {data['soc']['passed']} SoC programs, {data['patches']['applied']} XNU patches. "
        "No kernel link, image assembly, device access or boot test. See build/results.json."
    )


if __name__ == "__main__":
    main()
