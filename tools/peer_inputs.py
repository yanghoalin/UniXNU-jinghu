"""Only the reviewed source files at two specific public revisions enter peer tests."""

import argparse
import subprocess
from hashlib import sha256
from pathlib import Path

from .sources import REPOS, fetch_source, verify
from .validation import require

ULTRA = "pad7ultra2macos27.3"
TOUCH = "paeoniaos-xiaomi-jinghu-port"
O80 = Path("boards/jinghu/bringup")
THP = Path("early-bringup/touch-thp/src")
PINS = {
    ULTRA: {
        "git": "https://github.com/WHR6666-creater/pad7ultra2macos27.3.git",
        "commit": "805ef8ca22bd5f60da5438612a958757929d7eb0",
    },
    TOUCH: {
        "git": "https://github.com/wfqefwqf/paeoniaos-xiaomi-jinghu-port.git",
        "commit": "29aa8e332a3b753a55ea691ae45366e0c640d3fc",
    },
}
FILES = {
    ULTRA: {
        O80 / "O80Blit.c": "136f38a4b503788f8b4a26777c91b45c40f24a8d18dc0df51dd7b99e32f2cd9f",
        O80 / "O80Blit.h": "784c21956cfad9c8b07898ee3912add1ed962fa4477243e9b26abed196b084d4",
        O80 / "O80Capacity.c": "5600cb9c6d6c370ab79422bacc35b9a6df5c8b33edb7d203cb1c367fa7628f1e",
        O80 / "O80Capacity.h": "2542857d267b62a559c5e7db78db28fce77f1777a9f43e9e34e8c31e3bfaa29d",
        Path(
            "drivers/handoff/JinghuBoot.h"
        ): "1692394685beb79c006857bf18187a185a68585190642c5620afb4ec7205323f",
        Path(
            "drivers/display/JinghuGop.h"
        ): "fa10f15d4dbee63f7ad6f80c31566c82a2fc568508fc4566fdb0b7e1eed04841",
    },
    TOUCH: {
        THP / "jinghu_thp_decode.h": "39660df0c6cb300e1158ea98f75d690a8cd9c9554339425d5ff970db1ae3cd57"
    },
}


def fetch(names):
    REPOS.mkdir(parents=True, exist_ok=True)
    for name in names:
        fetch_source(name, PINS[name])


def stage(out, name):
    """Flatten no directories. In particular, keep relative includes inside the verified set."""
    repo = REPOS / name
    verify(repo, PINS[name]["commit"])
    target = out / name
    target.mkdir()
    for rel, digest in FILES[name].items():
        # Read the pinned Git blob, including any intentional CRLF in the original.
        blob = f"{PINS[name]['commit']}:{rel.as_posix()}"
        data = subprocess.check_output(["git", "-C", repo, "cat-file", "blob", blob], timeout=20)
        require(sha256(data).hexdigest() == digest, f"Peer source changed: {rel}")
        dst = target / rel
        dst.parent.mkdir(exist_ok=True, parents=True)
        dst.write_bytes(data)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ultra-only", action="store_true")
    args = parser.parse_args()
    fetch([ULTRA] if args.ultra_only else PINS)
