"""Build a native O80 I/O archive using the kernel's own Clang records."""

import argparse
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import peer_inputs as peer
from tools.driver_objects import BASE_SOURCE, BIND_SOURCE, BLOCK_SOURCE, UFS_SOURCE, object_command
from tools.macho_symbols import read_symbols
from tools.sources import REPOS, ROOT
from tools.validation import require

RECIPE = "device:tools/driver_archive.py"
IO_SOURCES = (
    (UFS_SOURCE, ("_xring_ufs_ro_selftest",)),
    (ROOT / "drivers/Goodix/jh_frame.c", ("_jh_decode", "_jh_changes", "_jh_pixel", "_jh_thp_length")),
    (ROOT / "drivers/Goodix/jh_spi.c", ("_jh_poll_coordinate", "_jh_read_into")),
    (ROOT / "drivers/Goodix/jh_info.c", ("_jh_info_read", "_jh_info_decode", "_jh_poll")),
    (ROOT / "drivers/Goodix/jh_thp.c", ("_jh_thp_reset", "_jh_thp_feed", "_jh_thp_feed_tlv")),
    (
        ROOT / "drivers/Display/jh_stage.c",
        ("_jh_make_codes", "_jh_render_band", "_jh_prepare_frame", "_jh_stage_frame"),
    ),
)
LINK_ENV = "XNU_EXTRA_LD_ARCHIVES"


class Archive(NamedTuple):
    path: str
    recipe: str
    sources: tuple

    @property
    def anchors(self):
        return tuple(symbol for _, names in self.sources for symbol in names)

    @property
    def storage(self):
        return any(src == BLOCK_SOURCE for src, _ in self.sources)


IO = Archive("jinghu-io/libJinghuIO.a", RECIPE, IO_SOURCES)
# Include the unmodified parent first. This diagnostic link is never a boot payload.
STORAGE = Archive(
    "jinghu-storage/libJinghuStorage.a",
    RECIPE + " --storage",
    IO_SOURCES
    + (
        (BASE_SOURCE, ("__ZTV20IOBlockStorageDevice",)),
        (
            BLOCK_SOURCE,
            ("__ZTV13XringUfsBlock", "_xring_ufs_block_allocate", "_xring_ufs_block_test_write_reject"),
        ),
    ),
)


BLIT = REPOS / peer.ULTRA / peer.O80 / "O80Blit.c"
DAMAGE = ROOT / "drivers/Display/jh_damage.c"
INTEROP = Archive(
    "jinghu-interop/libJinghuInterop.a",
    RECIPE + " --interop",
    STORAGE.sources
    + (
        (BLIT, ("_o80_copy_frame",)),
        (DAMAGE, ("_jh_present_changes",)),
        (BIND_SOURCE, ("_jh_ufs_bind",)),
    ),
)


def peer_revision(profile):
    return peer.PINS[peer.ULTRA]["commit"] if profile == INTEROP else None


@contextmanager
def link_options(tree, profile):
    """Use the upstream extra link inputs for this process only."""
    if profile is None:
        yield
        return
    archive = tree / "build" / profile.path
    require(LINK_ENV not in os.environ, "Conflicting extra archives")
    require(all(c.isalnum() or c in "._/-" for c in archive.as_posix()), "Use a simple build path")
    flags = [f"-Wl,-force_load,{archive.as_posix()}", *(f"-Wl,-u,{name}" for name in profile.anchors)]
    if profile.storage:
        flags.append(f"-Wl,-map,{archive.with_suffix('.map').as_posix()}")
    os.environ[LINK_ENV] = " ".join(flags)
    try:
        yield
    finally:
        del os.environ[LINK_ENV]


def record(path):
    return json.loads(path.read_text(encoding="utf8").strip().removesuffix(","))


def build(tree, profile):
    """Invoked inside UniXNU's kernel tree after the first compiler pass."""
    obj = tree / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837"
    io = obj / "iokit/DEVELOPMENT/IOPlatformExpert.cpo"
    recipes = {
        ".cpp": record(io.with_suffix(".cpo.json")),
        ".c": record(obj / "osfmk/DEVELOPMENT/startup.o.json"),
    }
    reference = read_symbols(io.read_bytes(), 1)
    require(reference.deployment == (2, 27 << 16), "Unexpected O80 IOKit deployment")
    archive = tree / "build" / profile.path
    archive.parent.mkdir(exist_ok=True, parents=True)
    members = {}
    with TemporaryDirectory(dir=archive.parent) as temp:
        folder = Path(temp)
        if profile == INTEROP:
            includes = peer.stage(folder, peer.ULTRA) / peer.O80
        for source, names in profile.sources:
            rec = recipes[source.suffix]
            dest = folder / (source.stem + ".o")
            if source == BLIT:
                source = includes / source.name
            command = object_command(tree, rec, source, dest)
            if source == DAMAGE:
                command += ["-I", str(includes)]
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
                "object_sha256": sha256(raw).hexdigest(),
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
    report = {
        "archive_sha256": sha256(archive.read_bytes()).hexdigest(),
        "members": members,
        "peer_revision": peer_revision(profile),
    }
    archive.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print("Built O80 I/O archive:", json.dumps(report))


def verify_link(tree, data, profile):
    archive = tree / "build" / profile.path
    report = json.loads(archive.with_suffix(".json").read_text(encoding="utf8"))
    require(sha256(archive.read_bytes()).hexdigest() == report["archive_sha256"], "Archive changed")
    require(report["peer_revision"] == peer_revision(profile), "Wrong O80 peer revision")
    require(list(report["members"]) == [p.stem + ".o" for p, _ in profile.sources], "Wrong link profile")
    for source, _ in profile.sources:
        member = report["members"][source.stem + ".o"]
        require(sha256(source.read_bytes()).hexdigest() == member["source_sha256"], "Source changed")
    linked = read_symbols(data, 2)
    missing = [
        s for s in profile.anchors if s.encode() not in linked.defined or s.encode() in linked.needed
    ]
    require(not missing, f"Not defined by the kernel: {missing}")
    return {
        **report,
        "defined_by_kernel": list(profile.anchors),
        "storage_classes_linked": profile.storage,
        "class_registration_tested": False,
        "executed": False,
    }


if __name__ == "__main__":
    require(Path(os.environ["UNIXNU_DEVICE"]).resolve() == ROOT, "Unexpected board directory")
    parser = argparse.ArgumentParser()
    choices = parser.add_mutually_exclusive_group()
    choices.add_argument("--storage", action="store_const", dest="profile", const=STORAGE)
    choices.add_argument("--interop", action="store_const", dest="profile", const=INTEROP)
    build(Path.cwd(), parser.parse_args().profile or IO)
