"""Cross-compile unmodified UEFI entry points; never link or install the package."""

from __future__ import annotations

import re
from struct import unpack_from

from .compiler import compile_obj, tool
from .host import DLOAD, EDK
from .sources import CORE
from .validation import require

PACKAGE = CORE / "package/UniXNUPkg"
LIB = PACKAGE / "Library/UniXNULib"


def pcd_header(path):
    # Supply only package defaults that EDK II AutoGen normally exposes to
    # the application library. No generated firmware build tree is assumed.
    text = (PACKAGE / "UniXNUPkg.dec").read_text(encoding="utf-8")

    def setting(key):
        match = re.search(r"gUniXNUPkgTokenSpaceGuid\." + key + r"\|([^|]+)\|", text)
        require(match, "Missing PCD " + key)
        return match.group(1)

    data = (
        "#include <PiDxe.h>\n"
        "#define _PCD_GET_MODE_PTR_PcdUniXNUConfigPath " + setting("PcdUniXNUConfigPath") + "\n"
        "#define _PCD_GET_MODE_32_PcdUniXNUDebugLevel " + setting("PcdUniXNUDebugLevel") + "\n"
    )
    path.write_text(data, encoding="utf-8")
    return path


def symbols(path):
    data = path.read_bytes()
    machine, sections, _, start, count, extension, _ = unpack_from("<HHIIIHH", data)
    strings = start + count * 18
    require(
        machine == 0xAA64 and sections and not extension and 0 < start < strings < len(data),
        "ARM64 COFF",
    )
    i = 0
    while i < count:
        name, _, section, _, storage, extra = unpack_from("<8sIhHBB", data, start + i * 18)
        i += 1 + extra
        if storage != 2:
            continue
        if not any(name[:4]):
            offset = strings + int.from_bytes(name[4:], "little")
            name = data[offset : data.index(b"\0", offset)]
        yield name.rstrip(b"\0").decode("ascii"), section > 0


def verify(zig, out):
    output = out / "efi-objects"
    output.mkdir(exist_ok=True)
    header = pcd_header(output / "package_defaults.h")
    include = ["-I", EDK, "-I", EDK / "AArch64"]
    flags = [
        *include,
        "-I",
        PACKAGE / "Include",
        "-include",
        header,
        "-fms-extensions",
        "-fms-compatibility",
        "-Wno-unused-parameter",
    ]
    units = [
        DLOAD / "DarwinBoot.c",
        PACKAGE / "Application/UniXNU/UniXNU.c",
        PACKAGE / "Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.c",
    ]
    inf = (LIB / "UniXNULib.inf").read_text(encoding="utf-8")
    units.extend(LIB / name for name in re.findall(r"^\s+([a-zA-Z0-9]+\.c)\s*$", inf, re.MULTILINE))
    require(len(units) == 17, "Unexpected UEFI source set")
    objs = []
    for source in units:
        obj = output / (source.stem + ".obj")
        compile_obj(zig, source, "coff", obj, flags)
        objs.append(obj)
    entry = output / "Entry.obj"
    tool(
        zig,
        "clang",
        "--target=aarch64-windows-msvc",
        "-c",
        "-x",
        "assembler-with-cpp",
        "-imacros",
        "Base.h",
        *include,
        DLOAD / "Entry.S",
        "-o",
        entry,
    )
    objs.append(entry)
    defined = set()
    required = set()
    for obj in objs:
        for sym, available in symbols(obj):
            (defined if available else required).add(sym)
    entry_points = {
        "DarwinBootEntry",
        "DarwinEnter",
        "DarwinCurrentEl",
        "DarwinFlush",
        "UniXNUApplicationEntry",
        "UniXNURamDiskDxeEntry",
    }
    require(entry_points <= defined, "Missing EFI entry points")
    require(
        not any(s.startswith(("UniXNU", "Darwin")) for s in required - defined),
        "Unresolved package symbols",
    )
    return {
        "arm64_coff_objects": len(objs),
        "c_sources": len(units),
        "assembly_sources": 1,
        "entry_points": sorted(entry_points),
        "external_symbols": sorted(required - defined),
        "pcd": "2 defaults from UniXNUPkg.dec",
        "linked": False,
        "hardware_integration_verified": False,
    }
