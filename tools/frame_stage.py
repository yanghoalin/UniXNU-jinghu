"""Exercise ordinary-memory frame staging. Does not access a display or start a driver."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .host import build_run, execute
from .sources import CORE, ROOT
from .validation import require


def run(out):
    src = ROOT / "drivers/Display"
    tables = CORE / "drivers/GopFramebuffer"
    cc, cxx = ("clang", "clang++") if sys.platform == "darwin" else ("gcc", "g++")
    flags = ["-O2", "-Wall", "-Wextra", "-Werror"]
    stage = out / "frame-stage.o"
    execute([cc, "-std=c11", *flags, "-c", src / "jh_stage.c", "-o", stage])
    message = build_run(
        out,
        "frame-stage",
        [cxx, "-std=c++17", "-pthread", *flags],
        [ROOT / "tests/stage_test.cpp", stage],
        [src, tables],
    )
    for label in (
        "3200x2136 stride=12800",
        "2136x3200 stride=8576",
        "65536 encoded channel values, 2 and 4 workers",
    ):
        require("PASS " + label in message, "Incomplete stage test")
    return {"host": message.splitlines(), "gop_presented": False, "refresh_measured": False}


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        print("\n".join(run(Path(temp))["host"]))
