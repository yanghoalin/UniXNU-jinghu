"""Exercise the pinned UFS block request methods against a RAM-only host backend."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .host import build_run, pinned_text, region, run_replay
from .sources import CORE, ROOT, SOC
from .validation import require

BLOCK_SHA = "ef13fa0e52567104aeb1e10f54b90814005620874c4aa9b720b81999054b98bd"
PLATFORM_SHA = "9a87dab14cc7a028bc5f692ceb1368b2ebe584de902f383f16b201f76cec66ac"

# Keep tests separate so a bad transport response cannot mask a binding or
# lookup failure. Their upstream code is generated from one reviewed revision.
TESTS = (
    ("ufs_readonly", "PASS UFS policy, range, chunks and completion"),
    ("ufs_provider", "PASS UFS lookup:"),
    ("ufs_binding", "PASS UFS binding:"),
    ("ufs_start", "PASS UFS startup:"),
)


def extract(folder):
    nubs = region(
        pinned_text(CORE / "drivers/ArmDTPlatform/ArmDTPlatform.cpp", PLATFORM_SHA),
        "bool ArmDTPlatform::createDeviceNubs (",
        "static void platformStageReset (",
    )
    (folder / "armdt_nubs.inc").write_text(nubs, encoding="utf8")
    src = pinned_text(SOC / "drivers/XringUfs/XringUfsBlock.cpp", BLOCK_SHA)
    parts = {
        "protocol": region(src, "constexpr uint32_t kRegCap ", "inline void cleanToMemory(")
        + region(src, "inline uint16_t readBe16(", "bool lookupUfshcCtrlRegion("),
        "members": region(src, "    IOLock *ioLock_ =", "    uint32_t read32("),
        "transfers": region(src, "    uint8_t allocTag()", "  public:\n    bool start(IOService"),
        "protection": region(
            src, "    IOReturn reportWriteProtection(", "    IOReturn getWriteCacheState("
        ),
        "lifecycle": region(
            src, "bool XringUfsBlock::start(", "IOReturn XringUfsBlock::doAsyncReadWrite("
        ),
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


def run(out, flags=()):
    from .storage_tree import prepare

    cxx = "clang++" if sys.platform == "darwin" else "g++"
    compiler = [cxx, "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", *flags]
    with TemporaryDirectory(dir=out) as temp:
        folder = Path(temp)
        extract(folder)
        provider = prepare(folder)
        messages = []
        for name, expected in TESTS:
            line = build_run(
                folder, name, compiler, [ROOT / f"tests/{name}.cpp"], [folder, ROOT / "drivers/Storage"]
            )
            require(line.startswith(expected), f"Storage replay failed: {name}")
            messages.append(line)
    return {
        "host": "\n".join(messages),
        "platform_sha256": PLATFORM_SHA,
        "provider": provider,
        "host_lifecycle_replayed": True,
        "controller_simulated": True,
        "source_sha256": BLOCK_SHA,
        "real_io": False,
        "driver_started": False,
    }


if __name__ == "__main__":
    run_replay(__doc__, run)
