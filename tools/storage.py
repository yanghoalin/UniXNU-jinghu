"""Exercise the pinned UFS block request methods against a RAM-only host backend."""

import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .host import build_run
from .sources import CORE, ROOT, SOC
from .validation import require

BLOCK_SHA = "ef13fa0e52567104aeb1e10f54b90814005620874c4aa9b720b81999054b98bd"
PLATFORM_SHA = "9a87dab14cc7a028bc5f692ceb1368b2ebe584de902f383f16b201f76cec66ac"


def region(src, begin, end):
    require(src.count(begin) == 1 and src.count(end) == 1, f"Ambiguous UFS method: {begin}")
    start = src.index(begin)
    return src[start : src.index(end, start)]


def extract(folder):
    platform = (CORE / "drivers/ArmDTPlatform/ArmDTPlatform.cpp").read_bytes().replace(b"\r\n", b"\n")
    require(sha256(platform).hexdigest() == PLATFORM_SHA, "Unreviewed ArmDTPlatform version")
    nubs = region(
        platform.decode("utf8"),
        "bool ArmDTPlatform::createDeviceNubs (",
        "static void platformStageReset (",
    )
    (folder / "armdt_nubs.inc").write_text(nubs, encoding="utf8")
    raw = (SOC / "drivers/XringUfs/XringUfsBlock.cpp").read_bytes().replace(b"\r\n", b"\n")
    require(sha256(raw).hexdigest() == BLOCK_SHA, "Unreviewed XringUfsBlock.cpp version")
    src = raw.decode("utf8")
    parts = {
        "lookup": "namespace {\n"
        + region(src, "bool lookupUfshcCtrlRegion(", "class XringUfsBlock final :"),
        "chunks": region(src, "constexpr uint32_t kMaxChunkBlocks", "constexpr size_t   kDataBufBytes"),
        "policy": region(src, "    IOReturn doFormatMedia(", "    UInt32 doGetFormatCapacities(")
        + region(src, "    IOReturn reportWriteProtection(", "    IOReturn doAsyncReadWrite("),
        "request": region(
            src,
            "IOReturn XringUfsBlock::doAsyncReadWrite(",
            'extern "C" IOService *xring_ufs_block_allocate(',
        ),
    }
    for key, part in parts.items():
        (folder / f"ufs_{key}.inc").write_text(part, encoding="utf8")


def run(out):
    from .storage_tree import prepare

    cxx = "clang++" if sys.platform == "darwin" else "g++"
    compiler = [cxx, "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror"]
    with TemporaryDirectory(dir=out) as temp:
        folder = Path(temp)
        extract(folder)
        provider = prepare(folder)
        lookup = build_run(folder, "ufs-provider", compiler, [ROOT / "tests/ufs_provider.cpp"], [folder])
        require(lookup.startswith("PASS UFS lookup:"), "Provider lookup replay failed")
        bind = build_run(
            folder,
            "ufs-binding",
            compiler,
            [ROOT / "tests/ufs_binding.cpp"],
            [folder, ROOT / "drivers/Storage"],
        )
        require(bind.startswith("PASS UFS binding:"), "Block binding replay failed")
        result = build_run(
            folder,
            "ufs-block",
            compiler,
            [ROOT / "tests/ufs_readonly.cpp"],
            [folder],
        )
    require(result.startswith("PASS UFS policy, range, chunks and completion"), "Block replay failed")
    return {
        "host": f"{result}\n{lookup}\n{bind}",
        "platform_sha256": PLATFORM_SHA,
        "provider": provider,
        "source_sha256": BLOCK_SHA,
        "real_io": False,
        "driver_started": False,
    }


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        print(run(Path(temp))["host"])
