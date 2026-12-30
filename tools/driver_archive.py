"""Build a native O80 I/O archive using the kernel's own Clang records."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.driver_objects import compile_command
from tools.macho_symbols import read_symbols
from tools.sources import ROOT, SOC
from tools.validation import require

RECIPE = "device:tools/driver_archive.py"
ARCHIVE = "jinghu-io/libJinghuIO.a"
IO_SOURCES = (
    (SOC / "drivers/XringUfs/XringUfs.cpp", ("_xring_ufs_ro_selftest",)),
    (ROOT / "drivers/Goodix/jh_frame.c", ("_jh_decode", "_jh_changes", "_jh_pixel", "_jh_thp_length")),
    (ROOT / "drivers/Goodix/jh_spi.c", ("_jh_poll_coordinate", "_jh_read_into")),
    (ROOT / "drivers/Goodix/jh_info.c", ("_jh_info_read", "_jh_info_decode", "_jh_poll")),
    (ROOT / "drivers/Display/jh_stage.c", ("_jh_make_codes", "_jh_render_band", "_jh_stage_frame")),
)
ANCHORS = tuple(symbol for _, names in IO_SOURCES for symbol in names)
LINK_ENV = "XNU_EXTRA_LD_ARCHIVES"


@contextmanager
def link_options(tree, enabled):
    """Use the upstream extra link inputs for this process only."""
    if not enabled:
        yield
        return
    archive = tree / "build" / ARCHIVE
    require(LINK_ENV not in os.environ, "Conflicting extra archives")
    require(all(c.isalnum() or c in "._/-" for c in archive.as_posix()), "Use a simple build path")
    flags = [f"-Wl,-force_load,{archive}", *(f"-Wl,-u,{name}" for name in ANCHORS)]
    os.environ[LINK_ENV] = " ".join(flags)
    try:
        yield
    finally:
        del os.environ[LINK_ENV]


def record(path):
    return json.loads(path.read_text(encoding="utf8").strip().removesuffix(","))


def build(tree):
    """Invoked inside UniXNU's kernel tree after the first compiler pass."""
    obj = tree / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837"
    io = obj / "iokit/DEVELOPMENT/IOPlatformExpert.cpo"
    recipes = {
        ".cpp": record(io.with_suffix(".cpo.json")),
        ".c": record(obj / "osfmk/DEVELOPMENT/startup.o.json"),
    }
    reference = read_symbols(io.read_bytes(), 1)
    require(reference.deployment == (2, 27 << 16), "Unexpected O80 IOKit deployment")
    archive = tree / "build" / ARCHIVE
    archive.parent.mkdir(exist_ok=True, parents=True)
    members = {}
    with TemporaryDirectory(dir=archive.parent) as temp:
        folder = Path(temp)
        for source, names in IO_SOURCES:
            rec = recipes[source.suffix]
            dest = folder / (source.stem + ".o")
            command = compile_command(rec, source, dest, tree / ".cache/xnu-work/osfmk")
            subprocess.run(command, cwd=rec["directory"], check=True, timeout=180)
            raw = dest.read_bytes()
            parsed = read_symbols(raw, 1)
            require(parsed.deployment == reference.deployment, f"Deployment mismatch for {dest.name}")
            require(
                all(s.encode() in parsed.defined for s in names), f"Missing definition in {dest.name}"
            )
            members[dest.name] = {
                "object_bytes": len(raw),
                "source_sha256": sha256(source.read_bytes()).hexdigest(),
            }
        staged = folder / archive.name
        files = [folder / name for name in members]
        subprocess.run(["xcrun", "ar", "rcs", staged, *files], check=True, timeout=60)
        names = subprocess.check_output(["xcrun", "ar", "t", staged], text=True, timeout=60)
        require(
            [Path(n).name for n in names.splitlines() if n.endswith(".o")] == list(members),
            "Archive members",
        )
        staged.replace(archive)
    report = {"archive_sha256": sha256(archive.read_bytes()).hexdigest(), "members": members}
    archive.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print("Built O80 I/O archive:", json.dumps(report))


def verify_link(tree, data):
    archive = tree / "build" / ARCHIVE
    report = json.loads(archive.with_suffix(".json").read_text(encoding="utf8"))
    require(sha256(archive.read_bytes()).hexdigest() == report["archive_sha256"], "Archive changed")
    for source, _ in IO_SOURCES:
        member = report["members"][source.stem + ".o"]
        require(sha256(source.read_bytes()).hexdigest() == member["source_sha256"], "Source changed")
    linked = read_symbols(data, 2)
    missing = [s for s in ANCHORS if s.encode() not in linked.defined or s.encode() in linked.needed]
    require(not missing, f"Not defined by the kernel: {missing}")
    return {**report, "defined_by_kernel": list(ANCHORS), "registration_added": False, "executed": False}


if __name__ == "__main__":
    require(Path(os.environ["UNIXNU_DEVICE"]).resolve() == ROOT, "Unexpected board directory")
    build(Path.cwd())
