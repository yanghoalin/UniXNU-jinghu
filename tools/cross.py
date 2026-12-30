"""Build independent ARM64e objects and the diagnostic application, not a boot image."""

import struct

from . import firmware_objects
from .compiler import compile_obj, kernel_target, tool
from .macho_symbols import read_symbols
from .sources import REPOS, ROOT
from .validation import require


def check_code(code):
    import re

    from capstone import CS_ARCH_ARM64, CS_MODE_ARM, Cs

    engine = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    ops = list(engine.disasm(code, 0))
    require(len(ops) * 4 == len(code), "Incomplete AArch64 disassembly")
    for op in ops:
        require(not re.search(r"\b[vqsdhzbp][0-9]+\b", op.op_str), f"Non-integer register: {op.op_str}")
        require(not (op.mnemonic == "dc" and op.op_str.startswith("ivac")), "Forbidden cache operation")
    return len(ops)


def touch(zig, out):
    import lief
    from elftools.elf.elffile import ELFFile

    symbols = set()
    imports = set()
    report = {}
    target, deployment = kernel_target()
    for name in ["jh_frame", "jh_spi", "jh_info"]:
        src = ROOT / f"drivers/Goodix/{name}.c"
        obj = out / (name + ".arm64e.o")
        compile_obj(zig, src, target, obj, [])
        names = read_symbols(obj.read_bytes(), 1)
        require(names.deployment == deployment, f"{name} deployment differs from {target}")
        require(
            struct.unpack_from("<4I", obj.read_bytes()) == (0xFEEDFACF, 0x100000C, 2, 1),
            "Mach-O arm64e",
        )
        binary = lief.parse(str(obj))
        for item in binary.symbols:
            if str(item.type).endswith(".UNDEFINED"):
                imports.add(item.name)
            elif str(item.type).endswith(".SECTION"):
                symbols.add(item.name)
        n = check_code(bytes(binary.get_section("__text").content))
        elf = out / (name + ".elf.o")
        stack = out / (name + ".su")
        compile_obj(zig, src, "elf", elf, ["-stack-usage-file", stack])
        with elf.open("rb") as src_file:
            code = ELFFile(src_file).get_section_by_name(".text").data()
            check_code(code)
        rows = [s.split("\t") for s in stack.read_text().splitlines()]
        require(rows and all(row[2] == "static" and int(row[1]) < 2048 for row in rows), "Stack bound")
        report[name] = {
            "target": target,
            "deployment": list(names.deployment),
            "arm64e_instructions": n,
            "max_function_stack_elf": max(int(row[1]) for row in rows),
        }
    require(not (imports - symbols), f"Unresolved symbols: {imports - symbols}")
    require(
        {
            "_jh_decode",
            "_jh_poll_coordinate",
            "_jh_changes",
            "_jh_pixel",
            "_jh_thp_length",
            "_jh_poll",
            "_jh_info_read",
            "_jh_info_decode",
        }
        <= symbols,
        "Missing exported functions",
    )
    tool(zig, "ar", "rcs", out / "libJinghuTouch.a", *(out / (name + ".arm64e.o") for name in report))
    return report


def probe(zig, out):
    import lief

    from .host import FDT_UNITS
    from .sources import FDT_DIR

    include = REPOS / "edk2/MdePkg/Include"
    objs = []
    fw = ROOT / "firmware"
    for src in [
        fw / "window.c",
        fw / "probe.c",
        fw / "topology.c",
        fw / "freestanding/strings.c",
        *FDT_UNITS,
    ]:
        obj = out / (src.stem + ".obj")
        boot = REPOS / "UniXNU/drivers/DarwinBoot/DarwinBootPkg/Driver"
        flags = [
            "-I",
            include,
            "-I",
            include / "AArch64",
            "-I",
            boot,
            "-I",
            FDT_DIR,
            "-I",
            fw / "freestanding",
        ]
        if src in FDT_UNITS:
            flags.extend(["-Wno-sign-compare", "-Wno-unused-parameter"])
        compile_obj(zig, src, "coff", obj, flags)
        objs.append(obj)
    img = out / "jinghu-probe.efi"
    tool(
        zig,
        "lld-link",
        "/subsystem:efi_application",
        "/entry:JHProbe",
        "/machine:arm64",
        "/nodefaultlib",
        "/timestamp:0",
        f"/out:{img}",
        *objs,
    )
    pe = lief.parse(str(img))
    require(
        int(pe.header.machine) == 0xAA64 and int(pe.optional_header.subsystem) == 10,
        "UEFI ARM64 header",
    )
    require(pe.has_relocations and not pe.has_imports, "PE imports/relocations")
    require(pe.optional_header.addressof_entrypoint > 0, "EFI entry")
    return {
        "target": "ARM64 EFI application",
        "imports": 0,
        "relocations": True,
        "bytes": img.stat().st_size,
    }


def run(zig, out):

    zig = zig.resolve()
    return {
        "objects": touch(zig, out),
        "probe": probe(zig, out),
        "upstream_efi": firmware_objects.verify(zig, out),
    }
