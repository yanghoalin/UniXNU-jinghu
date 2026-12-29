"""Prepare a board-local ArmCpu copy without the optional platform sleep registration."""

from hashlib import sha256
from shutil import copy2

from .stage_os import pinned
from .validation import require

CPU_SHA256 = "8db5a35b10253cb2b55cf11bd9a4992523b2a368a4742625f100e727603d563c"


def without_platform_sleep(source):
    # A weak import still needs a provider in a static kernel link. This board has no wake policy.
    start = source.index("    // Platform sleep: the hook goes in only")
    end = source.index(
        '\n  }\n  cpuName = OSSymbol::withCStringNoCopy ("ARM architectural boot CPU");', start
    )
    block = source[start:end]
    require(
        block.count("arm64_platform_sleep_hook") == 2 and "gSleepEnabled = true;" in block,
        "Unexpected ArmCpu registration block",
    )
    result = source[:start] + "    // jinghu has no platform sleep provider." + source[end:]
    declaration = "static void armcpuPlatformSleep (boolean_t bootCpu);"
    require(
        result.count(declaration) == 1 and "gSleepEnabled = true;" not in result,
        "Unexpected secondary sleep registration",
    )
    return result.replace(declaration, declaration[:-1] + " __attribute__((unused));")


def stage(board, origin, target):
    require(board["adt"]["defaults"]["u32"]["sleep-disabled"] == 1, "Sleep must stay disabled")
    require(
        not any(arg.startswith("platform-sleep") for arg in board["payload"]["kernel_args"]),
        "Remove the sleep option or implement a wake policy first",
    )
    require(origin.resolve() != target.resolve(), "Refusing in-place driver edits")
    text = without_platform_sleep(pinned(origin / "ArmCpu.cpp", CPU_SHA256))
    target.mkdir(parents=True, exist_ok=True)
    for name in ("LICENSE", "ArmCpuSleep.h", "Info.plist"):
        copy2(origin / name, target / name)
    (target / "ArmCpu.cpp").write_text(text, encoding="utf8", newline="\n")
    return sha256(text.encode("utf8")).hexdigest()
