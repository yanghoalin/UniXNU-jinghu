"""Exercise the synthetic GT7997F payload path with an optional external host oracle."""

from . import boot140_touch
from .host import STRICT, build_run
from .sources import ROOT
from .validation import require


def run(out, reference=None, flags=()):
    gd = ROOT / "drivers/Goodix"
    compare = ["-DJH_REFERENCE_THP"] if reference else []
    sources = [gd / f"jh_{name}.c" for name in ("frame", "spi", "info", "thp")]
    lines = build_run(
        out,
        "thp-peer" if reference else "thp",
        [*STRICT, "-std=c11", *flags, *compare],
        [ROOT / "tests/thp_test.c", *sources],
        [gd, reference] if reference else [gd],
    ).splitlines()
    require(lines[-1].startswith("PASS O80 THP"), "Missing THP replay")
    if reference:
        require(lines[0].startswith("PASS PaeoniaOS O80 differential"), "Missing differential test")
    lines.append(boot140_touch.replay(out, flags))
    return {"host": lines, "controller_access": False, "real_touch_samples": False}
