"""Stage the published O80 platform and its package dependencies in a fresh workspace."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
import shutil

from tools import sources
from tools.sources import CORE, REPOS, ROOT, git, verify
from tools.validation import require

from .inputs import APP_INF, DARWIN, DRIVER_INF, MENU, MENU_COMMIT, module
from .pair import menu_info

PLATFORM = "Platforms/Xiaomi/jinghuPkg"
SILICON = "Silicon/Xring/O1Pkg"
SILICIUM = "e97f9b034687e383eb9404bf27517bfb4445e5ec"
UPSTREAM = "https://github.com/Project-Silicium/Mu-Silicium.git"
PROJECT_MODULES = (
    "Common/Mu_OEM_Sample",
    "Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl",
)
BASE_MODULES = (
    "BaseTools/Source/C/BrotliCompress/brotli",
    "MdeModulePkg/Library/BrotliCustomDecompressLib/brotli",
    "MdeModulePkg/Universal/RegularExpressionDxe/oniguruma",
    sources.FDT_MODULE,
    "MdePkg/Library/MipiSysTLib/mipisyst",
    "SecurityPkg/DeviceSecurity/SpdmLib/libspdm",
)


def platform_packages(work):
    """Match the loader's Mu base and the platform-state enum it provides."""
    pins = {
        "Mu_Basecore": sources.pins()["edk2"]["commit"],
        # Parent of e9bae89, whose only delta adds mode 8-10 color bars.
        "Common/Mu": "f136bcd13379f865cae45ab89a4f511aa979e1e3",
    }
    versions = {}
    for name, commit in pins.items():
        original = module(work, name, True)
        folder = work / name
        if original != commit:
            git(folder, "fetch", "--no-tags", "--depth=1", "origin", commit)
            git(folder, "checkout", "--quiet", "--detach", commit)
        verify(folder, commit)
        versions["silicium_original/" + name] = original
        versions[name] = commit
    return versions


def match_xhci(work):
    """Adapt the sole USB registration call to the selected Mu header."""
    header = work / "Mu_Basecore/MdeModulePkg/Include/Library/NonDiscoverableDeviceRegistrationLib.h"
    text = header.read_text(encoding="utf8")
    args = text.split("RegisterNonDiscoverableMmioDevice (")[-1].split("...")[0].split()
    require(args[:3] == ["IN", "NON_DISCOVERABLE_DEVICE_TYPE", "Type,"], "Review registration ABI")
    path = work / SILICON / "Drivers/O1AcpiDxe/O1AcpiDxe.c"
    require(
        sha256(path.read_bytes()).hexdigest()
        == "587a56ed25fb316442b47ed605abb051e39cd4e502f67da64306eec4cfe76002",
        "Review USB source",
    )
    src = path.read_text(encoding="utf8")
    prefix = "RegisterNonDiscoverableMmioDevice (\n"
    extra = "             0,\n"
    call = prefix + extra + "             NonDiscoverableDeviceTypeXhci,"
    require(src.count(call) == 1, "Unexpected USB registration")
    path.write_text(src.replace(call, call.replace(extra, "")), encoding="utf8", newline="\n")


def bind_platform(work):
    """Keep all authentication and verification code in the selected upstream packages."""
    platform = work / PLATFORM
    dsc = platform / "jinghu.dsc"
    dxe = platform / "Include/DXE.inc"
    for path, digest in (
        (dsc, "487f12c9d30adac550552d0717486479ef6e70339b3a29df873456218193daea"),
        (dxe, "ea9457bed0f94419a89a771985fe2a348b523ad83bf3a5d8d58b767035b9c73b"),
    ):
        require(sha256(path.read_bytes()).hexdigest() == digest, f"Review new board input: {path.name}")
    lines = []
    # Only pre-OS consumers read through the EFI table. RealTimeClockRuntimeDxe
    # still provides that table via the original VirtualRealTimeClockLib.
    rtc = platform / "Library/ReadOnlyTime"
    rtc.mkdir()
    for name in ("ReadOnlyTime.c", "ReadOnlyTime.inf"):
        shutil.copy2(Path(__file__).with_name("ReadOnlyTime") / name, rtc)
    for module_type in ("DXE_DRIVER", "UEFI_DRIVER", "UEFI_APPLICATION"):
        lines.append(f"[LibraryClasses.common.{module_type}]")
        lines.append("  RealTimeClockLib|jinghuPkg/Library/ReadOnlyTime/ReadOnlyTime.inf")
    lines.append("")
    dsc.write_text(
        dsc.read_text(encoding="utf8") + "\n" + "\n".join(lines), encoding="utf8", newline="\n"
    )


def copy_packages(work):
    """Use the board's current DSC and FDF as-is, without the old workstation-specific patcher."""
    for root, relative, dest in (
        (MENU, PLATFORM, PLATFORM),
        (MENU, SILICON, SILICON),
        (CORE, "package/UniXNUPkg", "UniXNUPkg"),
        (CORE / DARWIN, "DarwinBootPkg", "DarwinBootPkg"),
    ):
        source = root / relative
        require(not git(root, "ls-files", "--others", "--", relative), f"Untracked input in {relative}")
        require(not any(p.is_symlink() for p in source.rglob("*")), "Unexpected overlay symlink")
        shutil.copytree(source, work / dest)
    for path in (APP_INF, DRIVER_INF, PLATFORM + "/jinghu.dsc", PLATFORM + "/jinghu.fdf"):
        require((work / path).is_file(), f"Missing overlay file: {path}")


def overlay(fetch=False):
    pins = sources.pins()
    sources.check_locks(pins)
    if fetch:
        REPOS.mkdir(parents=True, exist_ok=True)
    for folder, spec in ((MENU, dict(pins["Mu-XringO1"], commit=MENU_COMMIT)), (CORE, pins[CORE.name])):
        if fetch:
            sources.fetch_source(folder.name, spec)
        verify(folder, spec["commit"])
    darwin = module(CORE, DARWIN, fetch)
    app, protocol = menu_info()
    return {
        "overlay": MENU_COMMIT,
        "core": pins[CORE.name]["commit"],
        "driver": darwin,
        "application_guid": str(app),
        "protocol": str(protocol),
    }


def stage(work):
    require(work.is_relative_to((ROOT / "build").resolve()), "Stage below build/")
    require(not work.exists(), "A new board workspace is required")
    versions = overlay(fetch=True)
    work.mkdir(parents=True, exist_ok=False)
    git(work, "init", "--quiet")
    git(work, "config", "core.autocrlf", "false")
    git(work, "remote", "add", "origin", UPSTREAM)
    git(work, "fetch", "--no-tags", "--depth=1", "--filter=blob:none", "origin", SILICIUM)
    git(work, "sparse-checkout", "set", "--cone", "Silicon/Silicium", "Common", "Mu_Basecore")
    git(work, "checkout", "--quiet", "--detach", SILICIUM)
    verify(work, SILICIUM)
    versions["silicium"] = SILICIUM
    versions.update(platform_packages(work))
    for name in PROJECT_MODULES:
        versions[name] = module(work, name, True)
    for name in BASE_MODULES:
        versions["Mu_Basecore/" + name] = module(work / "Mu_Basecore", name, True)
    copy_packages(work)
    match_xhci(work)
    bind_platform(work)
    return versions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, help="Fetch and assemble sources below build/ on Linux")
    args = parser.parse_args()
    print(json.dumps(stage(args.stage.resolve()) if args.stage else overlay(), indent=2))
