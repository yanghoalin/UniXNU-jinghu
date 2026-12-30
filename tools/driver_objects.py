"""Compile independent O1 I/O objects with the kernel's own IOKit recipe."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .macho_symbols import compare, read_symbols
from .sources import CORE, REPOS, ROOT, SOC
from .validation import require

UFS_SOURCE = SOC / "drivers/XringUfs/XringUfs.cpp"
BLOCK_SOURCE = SOC / "drivers/XringUfs/XringUfsBlock.cpp"
BASE_SOURCE = REPOS / "IOStorageFamily/IOBlockStorageDevice.cpp"
BIND_SOURCE = ROOT / "drivers/Storage/jh_binding.cpp"

SAMPLES = (
    (UFS_SOURCE, b"_xring_ufs_ro_selftest"),
    (CORE / "drivers/GopFramebuffer/NativeGOPPresenter.cpp", b"_native_gop_handoff_call"),
    (BLOCK_SOURCE, b"_xring_ufs_block_allocate"),
    (BASE_SOURCE, b"__ZTV20IOBlockStorageDevice"),
    (BIND_SOURCE, b"_jh_ufs_bind"),
)


def storage_pair(kernel, block, base):
    """Compare both directions and both sets of imports. Do not link or register classes."""
    outside = (block.needed | base.needed) - (kernel.defined | block.defined | base.defined)
    return {
        "block_imports_supplied_by_base_only": len((block.needed - kernel.defined) & base.defined),
        "base_imports_supplied_by_block_only": len((base.needed - kernel.defined) & block.defined),
        "overlapping_definitions": len(block.defined & base.defined),
        "missing_count": len(outside),
        "missing_sample": [s[:125].decode("ascii", "backslashreplace") for s in sorted(outside)[:16]],
    }


def compile_command(record, source, destination, osfmk):
    """Replay the pinned build recipe without modifying the reference object or dependencies."""
    args = record["arguments"]
    original = record["file"]
    require(
        args.count(original) == 1 and args.count("-o") == 1 and "-c" in args,
        "Expected one IOKit translation unit",
    )
    is_c = Path(source).suffix == ".c"
    expected = "startup.c" if is_c else "IOPlatformExpert.cpp"
    require(Path(original).name == expected, "Unexpected kernel compile record")
    result = []
    i = 0
    while i < len(args):
        token = args[i]
        following = args[i + 1] if i + 1 < len(args) else None
        i += 1
        if token == original:
            result.append(str(source))
        elif token in ("-o", "-MF", "-MT", "-MQ", "-MJ", "-serialize-diagnostics"):
            require(following is not None, "Missing output operand")
            i += 1
            if token == "-o":
                result.extend(["-o", str(destination)])
        elif token == "-Xclang" and following and following.startswith("-W"):
            i += 1
        elif token not in ("-MD", "-MMD", "-MP") and not token.startswith("-W"):
            result.append(token)
    require(result.count(str(destination)) == result.count(str(source)) == 1, "Recipe substitution")
    result.extend(["-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter"])
    if is_c:
        return result + ["-mgeneral-regs-only"]
    return result + [
        "-Wno-c99-designator",
        "-Wno-reorder-init-list",
        "-Wno-deprecated-enum-enum-conversion",
        "-Wno-unnecessary-virtual-specifier",
        "-I",
        str(osfmk),
    ]


def object_command(tree, record, source, dest):
    """The comparison and the archive must see the same definitions and ABI."""
    command = compile_command(record, source, dest, tree / ".cache/xnu-work/osfmk")
    if source in (BLOCK_SOURCE, BASE_SOURCE, BIND_SOURCE):
        headers = tree / "build/storage-abi/include"
        require((headers / "IOKit/storage/IOBlockStorageDevice.h").is_file(), "Storage headers")
        command += [
            "-I",
            str(headers),
            "-Wno-deprecated-declarations",
            "-Wno-missing-designated-field-initializers",
        ]
        if source == BIND_SOURCE:
            command += ["-I", str(BLOCK_SOURCE.parent)]
        if source == BASE_SOURCE:
            # This unmodified public source has its own warning policy.
            command += ["-Wno-error"]
    return command


def audit(tree, native, record_path, out):
    record = json.loads(record_path.read_text(encoding="utf8").strip().removesuffix(","))
    directory = Path(record["directory"])
    reference = record_path.with_suffix("")
    require(
        reference.name == "IOPlatformExpert.cpo" and reference.resolve().is_relative_to(tree.resolve()),
        "Unexpected reference output",
    )
    ref_data = reference.read_bytes()
    ref = read_symbols(ref_data, 1)
    require(ref.deployment, "Missing reference deployment")
    kernel = read_symbols(native.read_bytes(), 2)
    require(kernel.defined, "No external definitions in kernel")
    results = {}
    objects = {}
    with TemporaryDirectory(dir=out) as temp:
        for source, anchor in SAMPLES:
            name = source.stem
            dest = Path(temp) / (name + ".o")
            command = object_command(tree, record, source, dest)
            run = subprocess.run(
                command,
                check=False,
                cwd=directory,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=180,
            )
            if run.returncode:
                print(f"{name}: compilation failed\n{run.stdout[-2200:]}", flush=True)
                results[name] = {"compiled": False}
                continue
            raw = dest.read_bytes()
            obj = read_symbols(raw, 1)
            objects[name] = obj
            require(obj.deployment == ref.deployment, f"{name} deployment mismatch")
            require(anchor in obj.defined and obj.needed, f"{name} missing symbols")
            results[name] = {
                "compiled": True,
                "file_bytes": len(raw),
                "sha256": sha256(raw).hexdigest(),
                "source_sha256": sha256(source.read_bytes()).hexdigest(),
                "entry_name_in_kernel": anchor in kernel.defined,
                **compare(kernel, obj),
            }
            print(name, json.dumps(results[name], sort_keys=True), flush=True)
    require(reference.read_bytes() == ref_data, "Reference object changed")
    block = objects.get("XringUfsBlock")
    base = objects.get("IOBlockStorageDevice")
    return {
        "objects": results,
        "storage_pair": storage_pair(kernel, block, base) if block and base else None,
        "reference_deployment": list(ref.deployment),
        "kernel_external_definitions": len(kernel.defined),
        "kernel_sha256": sha256(native.read_bytes()).hexdigest(),
        "compiled": all(item["compiled"] for item in results.values()),
        "audit_objects_linked": False,
        "drivers_executed": False,
    }
