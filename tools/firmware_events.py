"""Replay Mu priority, event queue and timer code with the O1 GOP callbacks."""

import platform
import re
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import display, sources
from .host import EDK, STRICT, build_run
from .validation import require

EDK_ROOT = EDK.parent.parent
EVENT = "MdeModulePkg/Core/Dxe/Event/"
TPL_SHA = "88c02ea9fe360ccefb16ba9d24c6a54dfa7018a361e8b97cffb5c48415da56fa"


def function(text, name):
    """Select a whole top-level definition from the pinned EDK II source."""
    matches = re.findall(
        rf"^(?:EFI_STATUS|VOID|UINT64|EFI_TPL)\n(?:EFIAPI\n)?{name} \(\n.*?^}}$",
        text,
        re.MULTILINE | re.DOTALL,
    )
    require(len(matches) == 1, f"Mu signature changed: {name}")
    return matches[0]


def core_code(out):
    revision = sources.pins()["edk2"]["commit"]
    sources.verify(EDK_ROOT, revision)

    def load(path):
        data = subprocess.check_output(["git", "-C", EDK_ROOT, "cat-file", "blob", f"{revision}:{path}"])
        if path == EVENT + "Tpl.c":
            require(sha256(data).hexdigest() == TPL_SHA, "Different Mu priority implementation")
        return data.decode("utf-8-sig").replace("\r\n", "\n")

    tpl = load(EVENT + "Tpl.c")
    event = load(EVENT + "Event.c")
    timer = load(EVENT + "Timer.c")
    header = load(EVENT + "Event.h")
    library = load("MdeModulePkg/Core/Dxe/Library/Library.c")
    exit_service = function(load("MdeModulePkg/Core/Dxe/DxeMain/DxeMain.c"), "CoreExitBootServices")
    last_signal = "CoreNotifySignalList (&gEfiEventExitBootServicesGuid);"
    require(exit_service.count(last_signal) == 1, "Exit event dispatch changed")
    prefix = exit_service[: exit_service.index(last_signal) + len(last_signal)]
    (out / "mu_exit_prefix.h").write_text(prefix + "\n  return EFI_SUCCESS;\n}\n", encoding="utf8")
    event_types = header[
        header.index("#define VALID_TPL") : header.index("} IEVENT;") + len("} IEVENT;")
    ]
    event_vars = event[event.index("EFI_TPL  gEfiCurrentTpl") : event.index("UINT32  mEventTable")]
    timer_vars = timer[
        timer.index("LIST_ENTRY  mEfiTimerList") : timer.index("UINT64    mEfiSystemTime")
    ]
    require("TPL_HIGH_LEVEL - 1" in function(timer, "CoreInitializeTimer"), "Timer check priority")
    groups = [
        (tpl, ("CoreRaiseTpl", "CoreRestoreTpl")),
        (library, ("CoreAcquireLock", "CoreReleaseLock")),
        (
            event,
            (
                "CoreAcquireEventLock",
                "CoreReleaseEventLock",
                "CoreNotifyEvent",
                "CoreNotifySignalList",
                "CoreSignalEvent",
                "CoreDispatchEventNotifies",
            ),
        ),
        (
            timer,
            (
                "CoreInsertEventTimer",
                "CoreCurrentSystemTime",
                "CoreCheckTimers",
                "CoreTimerTick",
                "CoreSetTimer",
            ),
        ),
    ]
    definitions = [function(src, name) for src, names in groups for name in names]
    return "\n".join([event_types, event_vars, timer_vars, "UINT64 mEfiSystemTime = 0;", *definitions])


def retry_loop():
    """Preserve the pinned retry control flow. Stop at the entry branch, never jump."""
    core = sources.CORE
    sources.verify(core, sources.pins()[core.name]["commit"])
    sub = "drivers/DarwinBoot"
    mode, kind, revision, _ = sources.git(core, "ls-tree", "HEAD", "--", sub).split()
    require((mode, kind) == ("160000", "commit"), "DarwinBoot pin")
    sources.verify(core / sub, revision)
    code = (core / sub / "DarwinBootPkg/Driver/DarwinBoot.c").read_text(encoding="utf8")
    start = "  for (Attempt = 0; Attempt < 3; Attempt++) {"
    require(code.count(start) == 1, "Unexpected DarwinBoot retry loop")
    body = code[code.index(start) :]
    body = body[: body.index("  return EFI_ABORTED;")]
    first = body.index("    if (InputsOffset != MAX_UINTN)")
    call = body.index("    Status = gBS->ExitBootServices (mImage, Key);", first)
    entry = body.index("    if (!EFI_ERROR (Status)) {", call)
    retry = body.index("    if (Status != EFI_INVALID_PARAMETER)", entry)
    require(
        "gBS->" not in body[first:call] and "DarwinEnter (" in body[entry:retry],
        "Check memory table operations and handoff boundary",
    )
    return (
        body[:first]
        + body[call:entry]
        + "    if (!EFI_ERROR (Status)) return WOULD_ENTER;\n"
        + body[retry:]
    )


def run(out):
    sources.verify(display.MU, sources.pins()[display.MU.name]["commit"])
    ticks = display.stage_callbacks(out)
    module = display.GOP.read_text(encoding="utf8")
    require("EVT_TIMER | EVT_NOTIFY_SIGNAL, TPL_CALLBACK, O1GopRefresh" in module, "GOP timer priority")
    require(re.search(r"TPL_NOTIFY,\s+O1GopOnExitBootServices,", module), "GOP exit priority")
    (out / "mu_events.h").write_text(core_code(out), encoding="utf8")
    (out / "darwin_retry.h").write_text(retry_loop(), encoding="utf8")
    arch = "AArch64" if platform.machine().lower() in ("aarch64", "arm64") else "X64"
    result = build_run(
        out,
        "mu-events",
        [
            *STRICT,
            "-std=gnu11",
            "-fshort-wchar",
            "-Wno-unused-parameter",
            "-Wno-unused-variable",
            f"-DJH_PERIOD={ticks}",
        ],
        [sources.ROOT / "tests/event_gop.c"],
        [out, EDK, EDK / arch],
    )
    require(
        "PASS Mu event queue" in result and "PASS DarwinBoot retries" in result,
        "Event replay incomplete",
    )
    return {
        "host": result.splitlines(),
        "tpl_sha256": TPL_SHA,
        "period_100ns": ticks,
        "interrupts_simulated": True,
        "firmware_booted": False,
    }


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        print("\n".join(run(Path(temp))["host"]))
