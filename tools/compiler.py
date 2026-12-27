"""Zig 0.14.1 Clang front end with private build caches for the three ARM64 formats."""

import os
import subprocess

from .sources import ROOT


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


def compile_obj(zig, src, fmt, out, options):
    triple = {
        "macho": "arm64e-apple-macosx27.0.0",
        "elf": "aarch64-unknown-none",
        "coff": "aarch64-unknown-windows-msvc",
    }[fmt]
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
