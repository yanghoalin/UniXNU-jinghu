"""Replay the public violin host-only same-frame comparison on both O80 geometries."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from .boot140 import blob
from .host import SANITIZERS, STRICT, build_run, execute
from .sources import REPOS, ROOT, fetch_source, verify
from .validation import require

NAME = "violin-macos-8gb"
SPEC = {
    "git": "https://github.com/a573364948/violin-macos-8gb.git",
    "commit": "12c1f9c350c2a9bacd199ac9f0bf0e3ae329a84a",
}
FILES = {
    "ci/blocks6i.hpp": "e4a22b0d1ba5caa7e855e49296ac0594f2a796e75f0db2946eba4e8ee8005660",
    "experiments/stage6b/NativeHalfCodes.h": "ebefe3c5345836d1337d93c3dde89440b33bffafca1e8e94e0d58d723744d870",
    "experiments/stage6b/ViolinHalfFb.h": "504add0f5f2ee09066248495e9158bbd69b8e7502d7d4db2bc80e90338da1c7b",
    "experiments/stage6b/ViolinFastFbCore.h": "620f9b531b9857525ba6c8eeb6d9d4a8832df4ec4449dcde0e8d9a4f131b3907",
}


def replay(folder, flags):
    verify(REPOS / NAME, SPEC["commit"])
    for name, digest in FILES.items():
        (folder / Path(name).name).write_bytes(blob(REPOS / NAME, name, digest, SPEC["commit"]))
    display = ROOT / "drivers/Display"
    obj = folder / "conversion.o"
    execute([*STRICT, "-std=c11", *flags, "-c", display / "jh_stage.c", "-o", obj])
    report = build_run(
        folder,
        "violin",
        ["g++", "-std=c++17", *STRICT[1:], *flags],
        [ROOT / "tests/violin_blocks.cpp", obj],
        [folder, display],
    )
    require("PASS 24 O80/violin" in report, "Comparison did not finish")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        REPOS.mkdir(parents=True, exist_ok=True)
        fetch_source(NAME, SPEC)
    with TemporaryDirectory() as tmp:
        print(replay(Path(tmp), SANITIZERS if args.sanitize else ()))


if __name__ == "__main__":
    main()
