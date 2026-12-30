"""Run Mu's unmodified O1 memory parser on synthetic trees and, optionally, the O80 OTA tree."""

from __future__ import annotations

import json
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path

from .host import STRICT, execute
from .sources import REPOS, ROOT, pins, verify
from .validation import require

MU = REPOS / "Mu-XringO1"
INCLUDE = MU / "Silicon/Xring/O1Pkg/Include"
HEADER = "46ec3d2471bb413e69e8efb176585ae523a9cb552d597b4b6dc1009f1c75f319"
GIB = 1 << 30


def pinned_header():
    verify(MU, pins()[MU.name]["commit"])
    raw = (INCLUDE / "O1DynamicRam.h").read_bytes()
    require(sha256(raw).hexdigest() == HEADER, "Unexpected O1 parser header or line endings")
    return raw.decode("utf8")


def compile_adapter(out):
    pinned_header()
    exe = out / "ram_adapter.exe"
    execute([*STRICT, "-std=c11", "-I", INCLUDE, ROOT / "tests/ram_adapter.c", "-o", exe])
    return exe


def model(bank_gib, reserved, header="", *, high_gib=1):
    # Keep the low 3 GiB fixed. Test the high bank separately from the main bank.
    size = bank_gib * GIB
    high = high_gib * GIB
    return f"""/dts-v1/;
{header}
/ {{
    compatible = "XiaoMi,Xring_o1-o80-pad";
    #address-cells = <2>;
    #size-cells = <2>;
    memory@0 {{
        device_type = "memory";
        reg = <0 0 0 0xc0000000>, <1 0 {size >> 32} {size & 0xffffffff}>, <8 0 {high >> 32} {high & 0xffffffff}>;
    }};
    reserved-memory {{
        #address-cells = <2>;
        #size-cells = <2>;
        ranges;
        {reserved}
    }};
}};
"""


def cases():
    # Expected values are independent of the C code under test. None means rejection.
    yield "8-gib", 4, 0x1FFFFE000, ""
    yield "12-gib", 8, 0x2FFFFE000, ""
    yield "16-gib", 12, 0x3FFFFE000, ""
    yield "single-guard", 8, 0x2FFFFE000, "border@2ffffe000 { reg = <2 0xffffe000 0 0x2000>; };"
    yield "first-active", 8, 0x2D0000000, """
        later@2f0000000 { reg = <2 0xf0000000 0 0x400000>; };
        earlier@2d0000000 { reg = <2 0xd0000000 0 0x200000>; };
    """
    yield "disabled", 8, 0x2FFFFE000, """
        inactive@200000000 { reg = <2 0 0 0x200000>; status = "disabled"; };
    """
    yield "outside", 12, 0x3FFFFE000, """
        logo@24200000 { reg = <0 0x24200000 0 0x10000000>; };
        high@805648000 { reg = <8 0x05648000 0 0x1000>; };
    """
    yield "cuts-test-window", 8, 0x1E8000000, "cut@1e8000000 { reg = <1 0xe8000000 0 0x200000>; };"
    yield "too-little-main", 8, None, "early@11c000000 { reg = <1 0x1c000000 0 0x200000>; };"
    yield "oversized-bank", 17, None, ""


def read(exe, dtb, bank_gib, end):
    proc = subprocess.run([exe, dtb], capture_output=True, text=True, timeout=10)
    if end is None:
        require(proc.returncode == 1 and not proc.stdout, f"{dtb.name}: expected parser rejection")
        return {"rejected": True}
    proc.check_returncode()
    actual = tuple(map(int, proc.stdout.split()))
    require(actual == ((bank_gib + 4) * GIB, bank_gib * GIB, end), f"{dtb.name}: {actual}")
    return {"total_gib": actual[0] // GIB, "bank1_gib": actual[1] // GIB, "end_exclusive": hex(actual[2])}


def run(out, stock=None):
    from .ram_publish import replay

    exe = compile_adapter(out)
    results = {}
    for name, bank, end, reserved in cases():
        dtb = out / f"{name}.dtb"
        subprocess.run(
            ["dtc", "-I", "dts", "-O", "dtb", "-o", dtb, "-"],
            input=model(bank, reserved).encode("ascii"), check=True, timeout=10,
        )
        results[name] = read(exe, dtb, bank, end)
    return {
        "live_map_verified": False,
        "parser_sha256": HEADER,
        "synthetic": results,
        "handoff_model": replay(out, INCLUDE, pinned_header()),
        "stock_o80": read(exe, stock, 4, 0x1FFFFE000) if stock is not None else None,
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        print(json.dumps(run(Path(temp)), indent=2))
