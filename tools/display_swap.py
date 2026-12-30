"""Run the pinned display handoff and callback methods with a simulated work loop."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .host import build_run, pinned_text, region, run_replay
from .sources import CORE, ROOT
from .validation import require

GOP = CORE / "drivers/GopFramebuffer"
PRESENTER = "6260912583decf8c4374085c5021cffa2f59898fd5c2873d75871196839dab66"
DISPLAY = "f9a94fb4c8d41c503b7f874be5dd53998fa72e7dd5e34e1a7d821945686969fa"
WIRE = "6e28d74dbf9c4a3df7fcf497e308830b45a7e7fa5d316be13e8af35324d3d3ec"


def extract(folder):
    p = pinned_text(GOP / "NativeGOPPresenter.cpp", PRESENTER)
    d = pinned_text(GOP / "NativeLegacyDisplay.cpp", DISPLAY)
    # Do not substitute a dummy callback. Both sides of the handoff come from
    # the same revision. Only the host seam for the OS and retired frames is local.
    exported = 'extern "C" void native_legacy_gpu_complete('
    require(
        d.count(exported) == 1 and d[d.index(exported) :].strip().count("\n") == 0, "Completion export"
    )
    fragments = {
        "NativeGOPWire.h": pinned_text(GOP / "NativeGOPWire.h", WIRE),
        "swap_fields.inc": region(p, "bool gpuMode=false", "public:\n    void setMemorySource"),
        "swap_presenter.inc": region(
            p, "bool NativeGOPPresenter::offer(", 'extern "C" void native_gop_presenter_set_source('
        )
        + region(p, "IOReturn NativeGOPPresenter::handoffCall(", "// The scanout as a writable"),
        "swap_display.inc": region(
            d,
            "const OriginalLegacySwapRequest *gpuRequest=nullptr;",
            "// How a half-float surface is encoded",
        )
        + region(d, "void gpuComplete(int status)", "void free() override")
        + region(d, "void finishGpuSwap(int status)", "// Hands the pending head"),
        "swap_callback.inc": d[d.index(exported) :],
    }
    for path, source in fragments.items():
        (folder / path).write_text(source + "\n", encoding="utf8")


def run(out, flags=()):
    cxx = "clang++" if sys.platform == "darwin" else "g++"
    with TemporaryDirectory(dir=out) as name:
        folder = Path(name)
        extract(folder)
        result = build_run(
            folder,
            "swap",
            [
                cxx,
                "-std=c++17",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wno-misleading-indentation",
                *flags,
            ],
            [ROOT / "tests/swap_test.cpp"],
            [folder],
        )
    require("PASS O80 swap" in result, "Display swap replay incomplete")
    return {
        "host": result.splitlines(),
        "presenter_sha256": PRESENTER,
        "display_sha256": DISPLAY,
        "wire_sha256": WIRE,
        "physical_scanout": False,
        "gpu_executed": False,
    }


if __name__ == "__main__":
    run_replay(__doc__, run)
