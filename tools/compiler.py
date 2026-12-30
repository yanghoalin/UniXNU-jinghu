"""Zig 0.14.1 Clang front end with private build caches for the three ARM64 formats."""

import os
import subprocess
import tomllib

from .sources import CORE, ROOT
from .validation import require


def tool(zig, *args):
    subprocess.run(
        [zig, *args],
        cwd=ROOT,
        check=True,
        env={
            **os.environ,
            "ZIG_GLOBAL_CACHE_DIR": str(ROOT / "build/zig-global"),
            "ZIG_LOCAL_CACHE_DIR": str(ROOT / "build/zig-local"),
        },
    )


def kernel_target():
    profile = tomllib.loads((ROOT / "board.toml").read_text(encoding="utf8"))["board"]["os_profile"]
    spec = CORE / "profiles/os" / profile / "profile.toml"
    os_profile = tomllib.loads(spec.read_text(encoding="utf8"))["os"]
    require(os_profile["target"] == "macosx" and os_profile["arch"] == "arm64e", "Expected O80 kernel")
    # UniXNU uses macOS KPIs but an iOS-platform kernel deployment.
    version = os_profile["ios_version"]
    major, minor = map(int, version.split("."))
    require(0 < major <= 65535 and 0 <= minor < 256, "Kernel deployment version")
    return f"arm64e-apple-ios{version}", (2, major << 16 | minor << 8)


def compile_obj(zig, src, target, out, options):
    triple = {
        "elf": "aarch64-unknown-none",
        "coff": "aarch64-unknown-windows-msvc",
    }.get(target, target)
    tool(
        zig,
        "clang",
        "-cc1",
        "-triple",
        triple,
        "-emit-obj",
        "-ffreestanding",
        "-internal-isystem",
        zig.parent / "lib/include",
        "-Oz",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-target-feature",
        "-neon",
        "-target-feature",
        "-fp-armv8",
        *options,
        src,
        "-o",
        out,
    )
