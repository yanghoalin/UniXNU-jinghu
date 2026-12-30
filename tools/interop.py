"""Compare the O80 host port with pinned public tablet implementations."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import peer_inputs as peer
from . import peer_ram, peer_vectors, thp
from .host import STRICT, build_run
from .sources import ROOT
from .validation import require


def display(out, board, flags):
    gd = ROOT / "drivers/Display"
    blit = board / peer.O80
    message = build_run(
        out,
        "o80-peer-frame",
        [*STRICT, "-std=c11", *flags],
        [ROOT / "tests/peer_display.c", gd / "jh_stage.c", gd / "jh_damage.c", blit / "O80Blit.c"],
        [gd, blit],
    )
    require(message.count("PASS O80Blit") == 2, "Expected both O80 orientations")
    return message.splitlines()


def run(out, flags=()):
    board = peer.stage(out, peer.ULTRA)
    touch = peer.stage(out, peer.TOUCH)
    return {
        "revisions": {k: v["commit"] for k, v in peer.PINS.items()},
        "synthetic_only": True,
        "touch": thp.run(out, touch / peer.THP, flags),
        "memory": peer_ram.run(out, board, flags),
        "display": display(out, board, flags),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Fetch the two pinned peer repositories")
    parser.add_argument("--sanitize", action="store_true", help="Use host address and UB sanitizers")
    parser.add_argument("--out", type=Path, help="Write a new local JSON report")
    args = parser.parse_args()
    if args.fetch:
        peer.fetch(peer.PINS)
    flags = (
        [
            "-g",
            "-O1",
            "-fno-omit-frame-pointer",
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
        ]
        if args.sanitize
        else []
    )
    with TemporaryDirectory() as temp:
        result = run(Path(temp), flags)
    _, vectors = peer_vectors.inputs()
    require(result["memory"] == vectors, "Measured RAM comparisons differ from exported vectors")
    for line in [*result["display"], *result["touch"]["host"]]:
        print(line)
    for name, record in result["memory"].items():
        print(name, record["mu"], record["local_fixed_prefix"], record["peer"])
    print(f"PASS {len(result['memory'])} synthetic Mu / jinghu / O80Capacity comparisons")
    if args.out:
        with args.out.open("x", encoding="utf8") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")


if __name__ == "__main__":
    main()
