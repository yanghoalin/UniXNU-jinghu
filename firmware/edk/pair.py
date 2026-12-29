"""Check jinghu's optional menu wiring, and two independently linked UEFI modules."""

import argparse
import json
import re
import struct
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from tools.sources import CORE
from tools.validation import require

from .inputs import APP_INF, DARWIN, DRIVER_INF, MENU, MENU_COMMIT, inputs
from .volume import verify_volume


def read(path):
    return path.read_text(encoding="utf-8")


def guid(text, name):
    (line,) = re.findall(r"^\s*" + re.escape(name) + r"\s*=\s*(\{[^\n]+\})", text, re.M)
    words = [int(value, 16) for value in re.findall("0x[0-9a-fA-F]+", line)]
    return UUID(bytes_le=struct.pack("<IHH8B", *words))


def macos_modules(text):
    bodies = re.findall(
        r"^!if\s+\$\(ENABLE_MACOS\)\s*==\s*1\s*$(.*?)^!(?:else|endif)", text, re.M | re.S
    )
    return set(re.findall(r"^\s*(?:INF\s+)?(\S+\.inf)\s*$", "\n".join(bodies), re.M))


def menu_info():
    board = MENU / "Platforms/Xiaomi/jinghuPkg"
    silicon = MENU / "Silicon/Xring/O1Pkg"
    dsc = read(board / "jinghu.dsc")
    fdf = read(board / "Include/Extra.inc")
    require(re.search(r"DEFINE ENABLE_MACOS\s*=\s*0\b", dsc), "Check the new menu default")
    require("!include Include/Extra.inc" in read(board / "jinghu.fdf"), "Missing menu volume include")
    for text in [dsc, fdf]:
        require({APP_INF, DRIVER_INF} <= macos_modules(text), "Both modules must be in the macOS branch")
    menu = read(silicon / "Library/O1MultiBootMenuLib/O1MultiBootMenuLib.c")
    require("LaunchFvApplication (&gUniXNUAppFileGuid)" in menu, "Missing application launch")
    app = guid(read(silicon / "O1Pkg.dec"), "gUniXNUAppFileGuid")
    (file_id,) = re.findall(r"FILE_GUID\s*=\s*([0-9A-Fa-f-]+)", read(CORE / "package" / APP_INF))
    require(app == UUID(file_id), "Menu and application file GUIDs differ")
    protocol = "gUniXNULoaderProtocolGuid"
    require(protocol in read(CORE / DARWIN / DRIVER_INF), "Driver does not declare the loader protocol")
    require(
        protocol in read(CORE / "package/UniXNUPkg/Library/UniXNULib/UniXNULib.inf"),
        "Application library does not declare the loader protocol",
    )
    return app, guid(read(CORE / "package/UniXNUPkg/UniXNUPkg.dec"), protocol)


def pe_info(data, subsystem, protocol):
    require(protocol.int != 0, "Empty loader protocol")
    require(len(data) >= 64 and data[:2] == b"MZ", "Missing DOS header")
    offset = struct.unpack_from("<I", data, 60)[0]
    require(offset >= 64 and offset + 24 <= len(data), "PE header offset")
    magic, cpu, count, _, _, _, n, _ = struct.unpack_from("<4sHHIIIHH", data, offset)
    require(magic == b"PE\0\0" and cpu == 0xAA64, "Not an ARM64 PE file")
    opt = offset + 24
    require(n >= 112 and opt + n + count * 40 <= len(data), "Short PE headers")
    require(struct.unpack_from("<H", data, opt)[0] == 0x20B, "Expected PE32+")
    require(struct.unpack_from("<H", data, opt + 68)[0] == subsystem, "Wrong UEFI subsystem")
    entry = struct.unpack_from("<I", data, opt + 16)[0]
    code, identifier = False, False
    for i in range(count):
        section = opt + n + 40 * i
        size, base, length, pos = struct.unpack_from("<4I", data, section + 8)
        flags = struct.unpack_from("<I", data, section + 36)[0]
        require(pos + length <= len(data), "Truncated section")
        if flags & 0x20000000 and base <= entry < base + min(size, length):
            code = True
        if protocol.bytes_le in data[pos : pos + min(size, length)]:
            identifier = True
    require(code and entry and entry % 4 == 0, "Entry outside executable code")
    require(identifier, "Loader protocol absent from mapped bytes")
    return {
        "arch": "aarch64",
        "subsystem": subsystem,
        "entry_rva": hex(entry),
        "bytes": len(data),
        "sha256": sha256(data).hexdigest(),
    }


def report(directory=None, volume=None):
    require(directory or not volume, "Volume verification needs the individual executables")
    inputs()
    app, protocol = menu_info()
    result = {
        "overlay": MENU_COMMIT,
        "application_guid": str(app),
        "protocol": str(protocol),
        "menu_enabled_by_default": False,
        "test_volume_verified": False,
        "board_firmware_built": False,
        "device_booted": False,
    }
    if directory:
        application = (directory / "UniXNU.efi").read_bytes()
        driver = (directory / "DarwinBoot.efi").read_bytes()
        result["modules"] = {
            "UniXNU.efi": pe_info(application, 10, protocol),
            "DarwinBoot.efi": pe_info(driver, 11, protocol),
        }
        if volume:
            (file_id,) = re.findall(r"FILE_GUID\s*=\s*([0-9A-Fa-f-]+)", read(CORE / DARWIN / DRIVER_INF))
            result["test_volume"] = verify_volume(
                volume.read_bytes(), {app: (9, application), UUID(file_id): (7, driver)}
            )
            result["test_volume_verified"] = True
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--volume", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.directory, args.volume), indent=2))
