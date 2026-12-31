"""Replay the reviewed Boot 140 full-frame reader through a memory bus only."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from . import boot140
from .host import ROOT, SANITIZERS, STRICT, build_run
from .validation import require


def replay(folder, flags=(), compare=False):
    gd = ROOT / "drivers/Goodix"
    sources = [gd / f"jh_{part}.c" for part in ("frame", "thp")]
    options = [*STRICT, "-std=c11", *flags]
    if compare:
        header = "JinghuGoodixCore.h"
        (folder / header).write_bytes(boot140.source("drivers/JinghuTouch/" + header, boot140.TOUCH_CORE))
        options += ["-DJH_BOOT140", "-Wno-unused-function"]
    result = build_run(folder, "thp-tlv", options, [ROOT / "tests/thp_tlv.c", *sources], [gd, folder])
    require(
        "PASS O80 TLV" in result and (not compare or "PASS Boot 140 THP" in result), "TLV comparison"
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    boot140.prepare(args.fetch)
    with TemporaryDirectory() as temp:
        print(replay(Path(temp), SANITIZERS if args.sanitize else (), True))


if __name__ == "__main__":
    main()
