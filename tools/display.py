"""Replay O1's command-mode refresh and firmware-exit callbacks against mocked services."""

import re

from . import display_swap, frame_stage
from .host import EDK, STRICT, build_run
from .sources import REPOS, ROOT
from .validation import require

MU = REPOS / "Mu-XringO1"
GOP = MU / "Silicon/Xring/O1Pkg/Drivers/O1GopDxe/O1GopDxe.c"


def stage_callbacks(out):
    module = GOP.read_text(encoding="utf-8")

    def section(start, end):
        a = module.index(start)
        return module[a : module.index(end, a)]

    definitions = section("#define DPU_SCENE0_CTL_OFF", "STATIC CONST UINT32  mRchOffsets")
    callbacks = section(
        "STATIC BOOLEAN                               mCommandMode;",
        "STATIC\nEFI_STATUS\nEFIAPI\nO1GopQueryMode",
    )
    marker = "*(volatile UINT64 *)(UINTN)0x100480010ULL"
    require(callbacks.count(marker) == 1, "O1 handoff reference changed")
    callbacks = callbacks.replace(marker, "mock_handoff")
    require("volatile" not in callbacks, "Unexpected direct register dereference")
    timer = re.search(r"SetTimer \(mRefreshEvent, TimerPeriodic, (\d+)\)", module)
    require(
        timer and "O1GopOnExitBootServices," in module and "&gEfiEventExitBootServicesGuid" in module,
        "Expected an exit callback",
    )
    (out / "o1_callbacks.h").write_text(definitions + "\n" + callbacks, encoding="utf-8")
    return int(timer.group(1))


def run(out):
    timer = stage_callbacks(out)
    message = build_run(
        out,
        "gop_test",
        [*STRICT, "-std=gnu11", "-fshort-wchar", "-Wno-unused-parameter", "-Wno-unused-variable"],
        [ROOT / "tests/gop_test.c"],
        [out, EDK, EDK / "X64"],
    )
    require(message.startswith("PASS "), "Display handoff replay")
    return {
        "staging": frame_stage.run(out),
        "swap": display_swap.run(out),
        "timer_100ns": timer,
        "test": message,
        "refresh_after_exit": "not provided by the tested firmware timer",
        "physical_refresh_verified": False,
    }
