"""Verify a local O80 build all the way from its FD container to the two linked UEFI programs."""

import argparse
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
from struct import unpack_from
from uuid import UUID

from tools.validation import require

from .board_route import STORAGE, check_interfaces, early_order
from .board_source import PLATFORM, SILICON
from .inputs import APP_INF, DRIVER_INF
from .pair import pe_info, read
from .volume import executable, files, sections

FV_MAIN = UUID("B2C3D4E5-F607-4890-9123-456789ABCDFF")
FV_IMAGE = UUID("9E21FD93-9C72-4c15-8C4B-E77F1DB2D792")
LZMA_SECTION = UUID("EE4E5898-3914-4259-9D6E-DC7BD79403CF")
DRIVERS = ("O1FdtDxe", "O1GopDxe", "O1PmicKeyDxe", "O1UfsDxe", "O1AcpiDxe")


def single(payload, tag):
    parts = list(sections(payload))
    kinds = [(hex(kind), len(body)) for kind, body in parts[:6]]
    require(len(parts) == 1 and parts[0][0] == tag, f"Expected one {tag:#x} section, saw {kinds}")
    return parts[0][1]


def nested_volume(raw):
    # GenSec inserts one zero-filled RAW section before an aligned FV_IMAGE.
    # The two 4-byte section headers count towards the FV data offset.
    if raw[3:4] != b"\x19":
        return single(raw, 0x17)
    length = int.from_bytes(raw[:3], "little")
    offset = length + 4
    require(8 <= offset <= 65536 and offset & (offset - 1) == 0, "Invalid FV alignment")
    require(not any(raw[4:length]), "Nonzero RAW alignment bytes")
    fv = single(raw[length:], 0x17)
    require(len(fv) >= 48, "Truncated aligned FV")
    exponent = (unpack_from("<I", fv, 44)[0] >> 16) & 31
    require(offset == 1 << exponent, f"FV alignment {1 << exponent} at offset {offset}")
    return fv


def decompress(guided):
    require(len(guided) >= 20 and guided[:16] == LZMA_SECTION.bytes_le, "Expected LZMA guided section")
    skip, attributes = unpack_from("<HH", guided, 16)
    require(skip == 24 and attributes & 1, "Unexpected GUID section layout")
    stream = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=128 << 20)
    raw = stream.decompress(guided[skip - 4 :], max_length=32 << 20)
    require(stream.eof and not stream.unused_data, "Incomplete or concatenated data")
    return nested_volume(raw)


def main_volume(fd):
    require(len(fd) == 0x400000, "Expected the O80 4 MiB firmware device")
    length = unpack_from("<Q", fd, 32)[0]
    require(length <= len(fd) and all(b == 0xFF for b in fd[length:]), "Unexpected FD trailer")
    outer = list(files(fd[:length]))
    require(len(outer) == 2 and sum(t == 3 for _, t, _ in outer) == 1, "Expected one SEC module")
    (wrapper,) = [p for ident, t, p in outer if ident == FV_IMAGE and t == 0x0B]
    return decompress(single(wrapper, 2))


def identifier(path):
    (file_id,) = re.findall(r"^\s*FILE_GUID\s*=\s*([0-9A-Fa-f-]+)", read(path), re.M)
    return UUID(file_id)


def inspect(work, output, metadata):
    fd = (output / "FV/SILICIUM_UEFI.fd").read_bytes()
    main = main_volume(fd)
    require(main == (output / "FV/FVMAIN.Fv").read_bytes(), "Embedded FV differs from build output")
    index = {}
    for ident, kind, payload in files(main, FV_MAIN):
        require(ident not in index, "Repeated firmware GUID")
        index[ident] = kind, payload
    protocol = UUID(metadata["protocol"])
    linked = {}
    binaries = {}
    selected = {"UniXNU": APP_INF, "DarwinBoot": DRIVER_INF, **STORAGE}
    selected.update({name: f"{SILICON}/Drivers/{name}/{name}.inf" for name in DRIVERS})
    for name, path in selected.items():
        ident = identifier(work / path)
        if name == "UniXNU":
            require(ident == UUID(metadata["application_guid"]), "Menu GUID mismatch")
        require(ident in index, f"{name} is absent from FVMAIN")
        kind, payload = index[ident]
        require(kind == (9 if name == "UniXNU" else 7), f"File type of {name}")
        binary = executable(payload)
        binaries[name] = binary
        standalone = output / "AARCH64" / (name + ".efi")
        require(binary == standalone.read_bytes(), f"Embedded {name} differs from linked file")
        linked[name] = {"guid": str(ident), "bytes": len(binary), "sha256": sha256(binary).hexdigest()}
        if name in ("UniXNU", "DarwinBoot"):
            linked[name].update(pe_info(binary, 10 if kind == 9 else 11, protocol))
    return {
        "model": PLATFORM,
        "fd_bytes": len(fd),
        "fd_sha256": sha256(fd).hexdigest(),
        "main_bytes": len(main),
        "main_files": len(index),
        "verified_modules": linked,
        "dxe_apriori": early_order(
            index, UUID(linked["O1FdtDxe"]["guid"]), UUID(linked["O1GopDxe"]["guid"])
        ),
        "mapped_protocol_ids": check_interfaces(work, binaries),
        "volume_opened": False,
        "device_booted": False,
        "boot_image_created": False,
        "driver_dispatch_observed": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("metadata", type=Path)
    args = parser.parse_args()
    result = inspect(
        args.work, args.work / "Build/jinghuPkg/DEBUG_CLANGDWARF", json.loads(read(args.metadata))
    )
    print(json.dumps(result, indent=2))
