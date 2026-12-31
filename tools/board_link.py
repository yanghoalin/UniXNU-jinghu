"""Inspect both public display variants, then partially link the O80 objects outside XNU."""

import json
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import boot140, display_abi
from .driver_objects import object_command
from .macho_symbols import compare, read_symbols
from .validation import require

CALLBACK = b"_native_legacy_gpu_complete"
OFFER = b"_native_legacy_gpu_offer"
HANDOFF = b"_native_gop_gpu_offer"
COPY = b"_jinghu_fastfb_copy"
REFRESH = b"_jinghu_oled_set_refresh"
TOUCH = b"_native_touch_probe"
KICK = b"_jinghu_dvfs_touch_kick"
PERF = "ed34d1821410d4c2613beb9620f61668dcc1347868ef72443b808ffcfe024bcc"
DRIVER = "1d4021112442251b7ac1ae3570826ed038bd211e03305c21b2ff1a536a644e8a"
TOUCH_CORE = "71e3fafcbf529312db1556ae1bd738d87bd66ff1845e6d70b157dc2578aee121"
PROBE = "a6ba9872169de8cf7feb2d8ef645b0fd992bc1c1d3b99876982882f212faf1f5"
LID = "ac6724dfe1c7b280fa59cb749b72d24671df3df791faae8291a189dc151f51c9"


def samples(folder):
    for name, digest in [("LegacyDisplayProbe.cpp", PROBE), ("LidClamshell.h", LID)]:
        (folder / name).write_bytes(boot140.blob(display_abi.SHENG, "package/" + name, digest))
    for name, digest in [
        ("JinghuDisplay/JinghuDisplayPerf.cpp", PERF),
        ("JinghuTouch/JinghuGoodixTouch.cpp", DRIVER),
        ("JinghuTouch/JinghuGoodixCore.h", TOUCH_CORE),
    ]:
        (folder / Path(name).name).write_bytes(boot140.source(f"drivers/{name}", digest))
    return {
        "presenter": display_abi.GOP / "NativeGOPPresenter.cpp",
        "reference": display_abi.GOP / display_abi.LEGACY,
        "o80": folder / display_abi.LEGACY,
        "refresh": folder / "JinghuDisplayPerf.cpp",
        "touch": folder / "JinghuGoodixTouch.cpp",
        "probe": folder / "LegacyDisplayProbe.cpp",
    }


def label(name):
    return name.decode("ascii", "backslashreplace")


def validate_edges(objects):
    edges = (
        ("presenter", "reference", CALLBACK, False),
        ("presenter", "o80", CALLBACK, False),
        ("o80", "probe", OFFER, False),
        ("probe", "presenter", HANDOFF, False),
        ("o80", "refresh", COPY, True),
        ("o80", "refresh", REFRESH, True),
        ("touch", "refresh", KICK, True),
    )
    for left, right, symbol, weak in edges:
        imports = objects[left].weak if weak else objects[left].needed
        require(
            symbol in imports and symbol in objects[right].defined,
            f"Unconfirmed {left}/{right} {label(symbol)}",
        )
    require(TOUCH in objects["touch"].defined, "Touch probe missing")
    return [f"{left} -> {right}: {label(name)}" for left, right, name, _ in edges]


def inspect_group(kernel, linked):
    # A relocatable link may leave external dependencies. Keep every required name accounted for.
    required = linked.needed - kernel.defined
    remaining_weak = linked.weak - kernel.defined
    expected = {CALLBACK, COPY, REFRESH, TOUCH, KICK, OFFER, HANDOFF}
    require(
        expected <= linked.defined and not expected & (linked.needed | linked.weak), "Board definitions"
    )
    counts = Counter()
    for name in required:
        group = (
            "framebuffer"
            if b"IOMobileFramebufferLegacy" in name
            else "display glue"
            if name.startswith(b"_native_legacy_")
            else "other"
        )
        counts[group] += 1
    return {
        **compare(kernel, linked),
        "missing_groups": dict(counts),
        "non_family_imports": [
            label(s) for s in sorted(required) if b"IOMobileFramebufferLegacy" not in s
        ][:64],
        "unresolved_weak": [label(s) for s in sorted(remaining_weak)][:32],
        "checked_definitions": sorted(map(label, expected)),
    }


def run(command, directory):
    result = subprocess.run(
        command,
        check=False,
        cwd=directory,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        timeout=180,
    )
    if result.returncode:
        print(result.stdout[:2900], result.stdout[-1200:], flush=True)
        raise RuntimeError(f"Board object command failed: {Path(command[0]).name}")
    for line in result.stdout.splitlines():
        if "warning:" in line:
            print(line[:320], flush=True)


def inspect_board(tree, native, recipe):
    record = json.loads(recipe.read_text(encoding="utf8").strip().removesuffix(","))
    kernel = read_symbols(native.read_bytes(), 2)
    reference = read_symbols(recipe.with_suffix("").read_bytes(), 1)
    with TemporaryDirectory() as scratch:
        folder = Path(scratch).resolve()
        abi = display_abi.stage(folder)
        outputs = {}
        objects = {}
        reports = {}
        for name, source in samples(folder).items():
            dest = folder / (name + ".o")
            command = object_command(tree, record, source, dest)
            # Match the peer's public source warning policy. No replacement callback or mock service.
            command += [
                "-I",
                str(folder),
                "-I",
                str(display_abi.GOP),
                "-Wno-missing-designated-field-initializers",
                "-Wno-error",
            ]
            run(command, record["directory"])
            data = dest.read_bytes()
            obj = read_symbols(data, 1)
            require(reference.deployment and obj.deployment == reference.deployment, f"{name} target")
            outputs[name] = dest
            objects[name] = obj
            reports[name] = {
                "file_bytes": len(data),
                "sha256": sha256(data).hexdigest(),
                **compare(kernel, obj),
            }
            print("Board object", name, json.dumps(reports[name]), flush=True)
        edges = validate_edges(objects)
        dest = folder / "jinghu-display-touch.o"
        inputs = [outputs[name] for name in ("presenter", "o80", "refresh", "touch", "probe")]
        run(
            [
                "xcrun",
                "ld",
                "-r",
                "-arch",
                "arm64e",
                "-keep_private_externs",
                "-platform_version",
                "ios",
                "27.0",
                "27.0",
                "-o",
                dest,
                *inputs,
            ],
            folder,
        )
        data = dest.read_bytes()
        merged = read_symbols(data, 1)
        require(merged.deployment == reference.deployment, "Relocatable link target")
        parts = [objects[name] for name in ("presenter", "o80", "refresh", "touch")]
        original = frozenset.union(*(obj.needed for obj in parts)) - kernel.defined
        original -= frozenset.union(*(obj.defined for obj in parts))
        after = merged.needed - kernel.defined
        supplied = original & objects["probe"].defined - after
        require(OFFER in supplied, "Missing frame handoff")
        result = {
            "abi": abi,
            "objects": reports,
            "edges": edges,
            "probe_supplied": sorted(map(label, supplied)),
            "new_imports": sorted(map(label, after - original)),
            "group": {
                "file_bytes": len(data),
                "sha256": sha256(data).hexdigest(),
                **inspect_group(kernel, merged),
            },
            "linked_into_kernel": False,
            "executed": False,
        }
        print("Board comparison", json.dumps(result["group"]), flush=True)
        return result
