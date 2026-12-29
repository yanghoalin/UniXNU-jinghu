"""Compile the native jinghu XNU executable only. No IPSW, prelinked extensions or images."""

from __future__ import annotations

import argparse
import json
import os
import platform
import struct
from hashlib import sha256

from . import sources, stage_cpu
from .sources import BOARD_REPOS, ROOT, SOC
from .stage_os import TOTAL_PATCHES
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
    executable = []
    for _ in range(count):
        require(pos + 8 <= end, "Truncated load command")
        cmd, length = struct.unpack_from("<II", data, pos)
        require(length >= 8 and length % 8 == 0 and pos + length <= end, "Load command size")
        if cmd == 0x19:  # LC_SEGMENT_64
            require(length >= 72, "Short segment")
            name, _, _, start, nbytes, _, prot, sections, _ = struct.unpack_from(
                "<16s4Q4I", data, pos + 8
            )
            require(start + nbytes <= len(data) and length == 72 + sections * 80, "Segment range")
            if prot & 4 and nbytes:
                executable.append(name.rstrip(b"\0").decode("ascii"))
        pos += length
    require(pos == end and executable, "No code segment or incomplete table")
    return {
        "format": "MH_EXECUTE",
        "arch": "arm64e",
        "executable_segments": executable,
        "bytes": len(data),
        "sha256": sha256(data).hexdigest(),
    }


def prepare(jobs):
    # Check each pinned input before importing or executing its Python modules.
    checked = sources.check("kernel")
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
        len(patches) == TOTAL_PATCHES and len(kernel.archive_plan(ctx)) == len(ARCHIVES), "Unexpected build plan"
    )
    cpu = modules["driver", "ArmCpu"]
    staged = ctx.work / "staged/ArmCpu"
    cpu_digest = stage_cpu.stage(ctx.board, cpu.path, staged)
    cpu.path = staged
    plan = {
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


def link(ctx, modules):
    from .upstream import cli, kernel

    require(
        platform.system() in {"Darwin", "Linux"}, "Linking needs Xcode or the UniXNU Linux toolchain"
    )
    # Use only the native build functions. Image and release commands stay locked on this example board.
    cli.tree.assemble(ctx, modules)
    kernel.preflight(ctx)
    with cli.toolchain.environment(ctx):
        kernel.build(ctx, modules)
    native = ctx.tree / ctx.board["kernel"]["prelink"]["kernel"]
    result = executable_info(native.read_bytes())
    sizes = {}
    for name in ARCHIVES:
        archive = ctx.tree / "build" / name
        with archive.open("rb") as handle:
            require(handle.read(8) == b"!<arch>\n", f"Archive format: {name}")
        sizes[archive.name] = archive.stat().st_size
    record = native.parent / "iokit/DEVELOPMENT/IOPlatformExpert.cpo.json"
    require("-DXNU_TARGET_OS_OSX" in record.read_text(encoding="utf8"), "Missing macOS compile flag")
    return {"kernel": result, "archives": sizes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--link", action="store_true", help="Run the native XNU build")
    parser.add_argument("-j", "--jobs", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("jobs must be positive")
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
    ctx, modules, plan = prepare(args.jobs)
    print("Native kernel plan:", json.dumps(plan, sort_keys=True), flush=True)
    extra = link(ctx, modules) if args.link else {}
    result = {**base, **plan, **extra, "status": "passed", "xnu_linked": args.link}
    encoded = json.dumps(result, indent=2, sort_keys=True)
    temp = report.with_suffix(".tmp")
    temp.write_text(encoded + "\n", encoding="utf8")
    temp.replace(report)
    print(encoded)


if __name__ == "__main__":
    main()
