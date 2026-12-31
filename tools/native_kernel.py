"""Compile the native jinghu XNU executable only. No IPSW, prelinked extensions or images."""

from __future__ import annotations

import argparse
import json
import os
import platform
import struct
import subprocess
import sys
from hashlib import sha256
from itertools import pairwise

from . import sources, stage_cpu
from .sources import BOARD_REPOS, ROOT, SOC
from .stage_os import TOTAL_PATCHES
from .storage_init import initializer_tables, inspect_order
from .validation import require

OUT = ROOT / "build"
ARCHIVES = (
    "corecrypto-2023/libcorecrypto_kernel_noasm.a",
    "corecrypto-2023/libcorecrypto_kernel_noasm-namespaced.a",
    "armdt-platform/libArmDTPlatform.a",
    "armcpu/libArmCpu.a",
    "libpthread-kernel/libpthread_kernel.a",
)


def executable_info(data):
    """Check the linked ARM64e Mach-O, rejecting objects, empty headers and out-of-file segments."""
    require(len(data) >= 32, "Short Mach-O")
    magic, cpu, subtype, kind, count, size, _, _ = struct.unpack_from("<8I", data)
    require(
        (magic, cpu, subtype & 0xFFFFFF, kind) == (0xFEEDFACF, 0x100000C, 2, 2),
        "Expected an arm64e MH_EXECUTE kernel",
    )
    pos, end = 32, 32 + size
    require(end <= len(data) and count <= size // 8, "Mach-O load command table")
    regions = []
    segments = []
    initializers = []
    extents = []
    entry = None
    for _ in range(count):
        require(pos + 8 <= end, "Truncated load command")
        cmd, length = struct.unpack_from("<II", data, pos)
        require(length >= 8 and length % 8 == 0 and pos + length <= end, "Load command size")
        if cmd == 0x19:  # LC_SEGMENT_64
            require(length >= 72, "Short segment")
            name, address, vsize, start, nbytes, _, prot, sections, _ = struct.unpack_from(
                "<16s4Q4I", data, pos + 8
            )
            require(
                nbytes <= vsize and start + nbytes <= len(data) and length == 72 + sections * 80,
                "Segment range",
            )
            if vsize:
                require(address + vsize < 1 << 64, "Overflowing virtual segment")
                initializers.extend(initializer_tables(data, pos, sections))
                extents.append((address, address + vsize))
                segments.append(
                    {
                        "name": name.rstrip(b"\0").decode("ascii"),
                        "address": hex(address),
                        "span": vsize,
                        "offset": start,
                        "file_bytes": nbytes,
                        "sha256": sha256(memoryview(data)[start : start + nbytes]).hexdigest(),
                    }
                )
            if prot & 4 and nbytes:
                regions.append((address, nbytes, start, name.rstrip(b"\0").decode("ascii")))
        elif cmd == 5:  # LC_UNIXTHREAD / ARM_THREAD_STATE64
            require(entry is None and length == 288, "Invalid thread command")
            require(struct.unpack_from("<II", data, pos + 8) == (6, 68), "Unexpected thread state")
            entry = struct.unpack_from("<Q", data, pos + 272)[0]
        pos += length
    require(pos == end and regions, "No code segment or incomplete table")
    extents.sort()
    require(all(a[1] <= b[0] for a, b in pairwise(extents)), "Overlapping segments")
    base, limit = extents[0][0], extents[-1][1]
    require(base % 4096 == 0 and limit - base <= 254 * 1024**2, "DarwinBoot segment span")
    require(entry is not None and entry % 4 == 0, "Missing or unaligned thread PC")
    mapped = [
        (name, offset + entry - base)
        for base, size, offset, name in regions
        if base <= entry and entry + 4 <= base + size
    ]
    require(len(mapped) == 1, "Entry must map to one file-backed code segment")
    ((segment, entry_file_offset),) = mapped
    return {
        "format": "MH_EXECUTE",
        "arch": "arm64e",
        "segments": segments,
        "initializer_tables": initializers,
        "executable_segments": [region[-1] for region in regions],
        "entry_segment": segment,
        "virtual_base": hex(base),
        "span_bytes": limit - base,
        "entry_pc": hex(entry),
        "entry_file_offset": entry_file_offset,
        "bytes": len(data),
        "sha256": sha256(data).hexdigest(),
    }


def prepare(jobs, profile=None):
    # Check each pinned input before importing or executing its Python modules.
    checked = sources.check("kernel")
    from .driver_archive import INTEROP, peer_revision

    if profile == INTEROP:
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from . import peer_inputs

        with TemporaryDirectory() as temp:
            peer_inputs.stage(Path(temp), peer_inputs.ULTRA)
    from .integration import context_factory
    from .upstream import cli, config, kernel

    references = checked["revisions"].keys() - BOARD_REPOS
    require(references == set(cli.REFERENCES["kernel"]), "Upstream kernel inputs changed")
    context = context_factory(OUT, references)
    ctx = context("build", "kernel", "--skip-prelink", "-j", str(jobs))
    modules = cli.feeds.resolve(ctx)
    require(ctx.example and ctx.name == "jinghu" and ctx.args.skip_prelink, "Expected guarded profile")
    require(config.active_page_size(ctx) == 16384, "Unexpected page size")
    require(
        modules["driver", "ArmCpu"].path.resolve() == (SOC / "drivers/ArmCpu").resolve(),
        "Expected XRING ArmCpu",
    )
    upstream, _ = cli.feeds.read_sources(ctx)
    for name in references:
        module = modules["refer", name]
        require(
            module.path.resolve() == (sources.REPOS / name).resolve(), f"Unexpected reference: {name}"
        )
        # A local override resolves the path but drops version metadata needed by archive recipes.
        entry = upstream["refer", name]
        require(entry["commit"] == checked["revisions"][name], f"Upstream source drift: {name}")
        module.source = entry
        module.commit = entry["commit"]
    version = kernel.version_env(modules, ctx)
    require(
        version["UNIXNU_LIBPTHREAD_COMMIT"] == checked["revisions"]["libpthread"],
        "Lost the OS-specific pthread revision",
    )
    require(
        version["UNIXNU_XNU_TARGET"] == "macosx" and version["UNIXNU_XNU_ARCH"] == "arm64e",
        "Wrong OS target",
    )
    require(ctx.need_config()["XNU_BUILD_ARCHIVES"], "Archives disabled")
    patches = cli.patches.plan(ctx, modules)
    require(
        len(patches) == TOTAL_PATCHES and len(kernel.archive_plan(ctx)) == len(ARCHIVES),
        "Unexpected build plan",
    )
    cpu = modules["driver", "ArmCpu"]
    staged = ctx.work / "staged/ArmCpu"
    cpu_digest = stage_cpu.stage(ctx.board, cpu.path, staged)
    cpu.path = staged
    if profile:
        ctx.board["kernel"]["archives"].append(profile.recipe)
        require(
            kernel.archive_plan(ctx)[-1] == ("script", profile.recipe), "I/O archive missing from plan"
        )
    plan = {
        "io_archive_requested": bool(profile),
        "board_archive": profile.path if profile else None,
        "peer_revision": peer_revision(profile),
        "profile": ctx.board["board"]["os_profile"],
        "source": checked["revisions"]["xnu"],
        "version": version["UNIXNU_XNU_VERSION"],
        "target": version["UNIXNU_XNU_TARGET"],
        "patches": len(patches),
        "page_bytes": config.active_page_size(ctx),
        "arm_cpu": "UniXNU-xring-o1-common/drivers/ArmCpu",
        "cpu_staged_sha256": cpu_digest,
        "platform_sleep": False,
    }
    return ctx, modules, plan


def target_flag(record):
    """Read Clang -MJ fragments, where -D and the name may be separate arguments."""
    args = json.loads(record.strip().removesuffix(","))["arguments"]
    require(isinstance(args, list) and all(isinstance(x, str) for x in args), "Compiler arguments")
    flags = []
    it = iter(args)
    for token in it:
        if token in ("-D", "-U"):
            token += next(it, "")
        if token.startswith(("-DXNU_TARGET_OS_", "-UXNU_TARGET_OS_")):
            flags.append(token)
    require(
        flags and set(flags) <= {"-DXNU_TARGET_OS_OSX", "-DXNU_TARGET_OS_OSX=1"},
        f"Expected only the macOS target define, got {flags!r}",
    )
    return flags[-1]


def verify_reader(native):
    """Run the pinned firmware parser over this same file as well as its own negative cases."""
    script = sources.CORE / "drivers/DarwinBoot/Test/test-kernel-parser.py"
    require(native.stat().st_size <= 256 * 1024**2, "DarwinBoot file limit")
    # -I ignores PYTHONOPTIMIZE, keeping all checks in the upstream harness active.
    subprocess.run([sys.executable, "-I", "-B", str(script), str(native)], check=True, timeout=120)


def link(ctx, modules, profile=None):
    from .driver_archive import link_options, verify_link
    from .linked_layout import replay
    from .upstream import cli, kernel

    require(
        platform.system() in {"Darwin", "Linux"}, "Linking needs Xcode or the UniXNU Linux toolchain"
    )
    # Use only the native build functions. Image and release commands stay locked on this example board.
    cli.tree.assemble(ctx, modules)
    kernel.preflight(ctx)
    with cli.toolchain.environment(ctx), link_options(ctx.tree, profile):
        kernel.build(ctx, modules)
    native = ctx.tree / ctx.board["kernel"]["prelink"]["kernel"]
    data = native.read_bytes()
    result = executable_info(data)
    sizes = {}
    for name in (*ARCHIVES, profile.path) if profile else ARCHIVES:
        archive = ctx.tree / "build" / name
        with archive.open("rb") as handle:
            require(handle.read(8) == b"!<arch>\n", f"Archive format: {name}")
        sizes[archive.name] = archive.stat().st_size
    record = native.parent / "iokit/DEVELOPMENT/IOPlatformExpert.cpo.json"
    print("Linked XNU:", result["arch"], result["bytes"], result["sha256"], flush=True)
    verify_reader(native)
    target = target_flag(record.read_text(encoding="utf8"))
    print("Verified IOKit target:", target, flush=True)
    layout, copied = replay(ctx, result, data, OUT)
    io = verify_link(ctx.tree, data, profile) if profile else None
    if profile and profile.storage:
        from .init_map import inspect_map

        io["static_initializers"] = inspect_order(data, result["initializer_tables"])
        io["initializer_owners"] = inspect_map(
            ctx.tree / "build" / profile.path, result["initializer_tables"]
        )
    return {
        "linked_io": io,
        "kernel": result,
        "archives": sizes,
        "darwinboot_parser_accepted": True,
        "offline_layout": layout,
        "offline_copy": copied,
        "iokit_target": target,
    }


def main():
    from .driver_archive import INTEROP, IO, STORAGE

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--link", action="store_true", help="Run the native XNU build")
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument(
        "--link-io",
        dest="profile",
        action="store_const",
        const=IO,
        help="Include UFS, Goodix and frame staging",
    )
    profiles.add_argument(
        "--link-storage",
        dest="profile",
        action="store_const",
        const=STORAGE,
        help="Diagnostic I/O link including both block storage classes. Never boot it",
    )
    profiles.add_argument(
        "--link-interop",
        dest="profile",
        action="store_const",
        const=INTEROP,
        help="Diagnostic storage link plus the pinned O80Blit implementation and display adapter",
    )
    parser.add_argument(
        "--driver-objects",
        action="store_true",
        help="Also compile isolated I/O objects and compare imports",
    )
    parser.add_argument(
        "--board-link", action="store_true", help="Relocatable O80 display and touch comparison"
    )
    parser.add_argument(
        "--boot140-pmap",
        action="store_true",
        help="Compare the exact Boot 140 memory-map source without enlarging the RAM window",
    )
    parser.add_argument("-j", "--jobs", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("jobs must be positive")
    if args.driver_objects and not args.link:
        parser.error("--driver-objects requires --link")
    if args.board_link and not args.driver_objects:
        parser.error("--board-link requires --driver-objects")
    OUT.mkdir(exist_ok=True)
    mode = "link" if args.link else "plan"
    report = OUT / f"kernel-{mode}.json"
    base = {
        "mode": mode,
        "status": "incomplete",
        "xnu_linked": False,
        "extensions_prelinked": False,
        "flashable": False,
        "device_booted": False,
    }
    report.write_text(json.dumps(base) + "\n", encoding="utf8")
    io_report = OUT / "driver-objects.json"
    if args.driver_objects:
        io_report.write_text('{"compiled": false}\n', encoding="utf8")
    ctx, modules, plan = prepare(args.jobs, args.profile)
    if args.boot140_pmap:
        from . import o80_pmap
        from .upstream import cli

        plan["boot140_pmap"] = o80_pmap.add_to_plan(ctx, modules, cli.patches.plan, OUT)
        plan["patches"] += 1
    print("Native kernel plan:", json.dumps(plan, sort_keys=True), flush=True)
    extra = link(ctx, modules, args.profile) if args.link else {}
    if args.link and args.boot140_pmap:
        extra["built_pmap_sha256"] = o80_pmap.verify_build(ctx.tree)
    result = {**base, **plan, **extra, "status": "passed", "xnu_linked": args.link}
    encoded = json.dumps(result, indent=2, sort_keys=True)
    temp = report.with_suffix(".tmp")
    temp.write_text(encoded + "\n", encoding="utf8")
    temp.replace(report)
    print(encoded, flush=True)
    if args.driver_objects:
        from .driver_objects import audit
        from .upstream import cli

        native = ctx.tree / ctx.board["kernel"]["prelink"]["kernel"]
        record = native.parent / "iokit/DEVELOPMENT/IOPlatformExpert.cpo.json"
        with cli.toolchain.environment(ctx):
            inspection = audit(ctx.tree, native, record, OUT)
            if args.board_link:
                from .board_link import inspect_board

                inspection["board_link"] = inspect_board(ctx.tree, native, record)
        require(inspection["kernel_sha256"] == result["kernel"]["sha256"], "Kernel changed during audit")
        io_report.write_text(json.dumps(inspection, indent=2) + "\n", encoding="utf8")
        print("Independent I/O objects:", json.dumps(inspection), flush=True)
        require(inspection["compiled"], "Driver object build failed")
        if args.profile and args.profile.storage:
            names = ["IOBlockStorageDevice", "XringUfsBlock"]
            if args.profile == INTEROP:
                names.append("jh_binding")
            for name in names:
                sample = inspection["objects"][name]
                require(
                    sample["entry_name_in_kernel"] and not sample["missing_count"],
                    f"Storage linkage mismatch: {name}",
                )


if __name__ == "__main__":
    main()
