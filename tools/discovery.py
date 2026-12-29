"""Test the ordinary UEFI file-system route without an initrd, UFS or physical media."""

from .board import descriptors, load
from .firmware_objects import LIB, PACKAGE, pcd_header
from .host import EDK, build_run
from .sources import REPOS, ROOT
from .validation import require


def entry_fixture():
    """Match the no-initrd firmware path in scripts/unixnu/payload.py, without building an image."""
    profile = load(ROOT / "board.toml")["payload"]
    require(profile.get("loader", "firmware") == "firmware", "Expected embedded driver")
    args = " ".join(profile["kernel_args"])
    require(args.isascii() and not set(args) & set('"\r\n\\'), "Unsupported fixture arguments")
    text = (
        'version = 1\n[boot]\ntimeout = 3\ndefault = "xnu"\n[kits]\nautoload = false\n'
        '[[entry]]\nid = "xnu"\ntitle = "jinghu test"\ntype = "xnu"\n'
        f'path = "Payloads/kernel.macho"\nargs = "{args}"\n'
    )
    return text, args


def test(out):
    package = REPOS / "Mu-XringO1/Platforms/Xiaomi/jinghuPkg"
    dxe = (package / "Include/DXE.inc").read_text(encoding="utf-8")
    declared = ["O1UfsDxe.inf", "DiskIoDxe.inf", "PartitionDxe.inf", "Fat.inf"]
    entries = [s.strip().split()[1] for s in dxe.splitlines() if s.strip().startswith("INF ")]
    require(
        all(any(path.endswith("/" + name) for path in entries) for name in declared),
        "Jinghu storage declarations changed",
    )
    header = pcd_header(out / "host_defaults.h")
    args = [
        "gcc",
        "-std=gnu11",
        "-O1",
        "-fshort-wchar",
        "-fno-strict-aliasing",
        "-DMDEPKG_NDEBUG",
        "-include",
        header,
    ]
    units = [LIB / name for name in ("Volume.c", "Config.c", "Toml.c", "Boot.c", "Kext.c")]
    tests = [ROOT / "tests" / name for name in ("efi_runtime.c", "volume_test.c", "entry_replay.c")]
    result = build_run(
        out,
        "discovery",
        args,
        [*units, *tests],
        [EDK, EDK / "AArch64", PACKAGE / "Include", LIB],
        arguments=entry_fixture(),
    )
    require(result.startswith("PASS 7 EFI configuration cases and 5 XNU dispatch"), "Dispatch failed")
    start, end = descriptors()["Boot Initrd"]
    sheng = load(REPOS / "UniXNU-sheng-v1/board.toml")["os_overrides"]["macos-27.3-26C5035r"]
    violin = load(REPOS / "UniXNU-violin/board.toml")
    return {
        "test": result,
        "jinghu_declared": declared,
        "initrd_static_mib": (end - start) // (1024**2),
        "logical_payload_mib": {
            "sheng_v1": sheng["payload"]["size_mib"],
            "violin": violin["payload"]["size_mib"],
        },
        "real_volume_accessed": False,
        "real_driver_invoked": False,
        "image_loaded": False,
    }
