"""Generate the public 26C5035r framebuffer header and stage two isolated compile inputs."""

import argparse
import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import boot140
from .sources import CORE, REPOS, fetch_source, pins, verify
from .validation import require

SHENG = REPOS / "UniXNU-sheng-v1"
GOP = CORE / "drivers/GopFramebuffer"
SCRIPT = "build-gop-legacy-display-27.py"
FIXTURE = "legacy-display-26C5035r.json"
HEADER = "OriginalLegacyFramebufferABI.h"
LEGACY = "NativeLegacyDisplay.cpp"
GENERATOR = "809fe8fe6b4830730f7a2f52955fbc1aa2ff7f3fe4bbb54eda12ffe1dea4746f"
DESCRIPTOR = "6801cf3757e086fe780626aa7ea1fdce457c314019baf01f0774f6cd06bfdb78"
TARGET = "f2351aebc029a69673ead76e1a0b49845fd940e285da82cd693a89084991c4bf"
BASE = "f9a94fb4c8d41c503b7f874be5dd53998fa72e7dd5e34e1a7d821945686969fa"
PATCH = "c060066122c9f5a68c66e3350618d35c90f436d519278ca690ebc563f0db876e"
GENERATED = "af421ffc55e2227f85c548d6e4bbe94c543925cb43144d90d50ec184c26a0d29"
PATCHED = "06517d8ff9dae2284d85dca05b63cd51e830fa2f23492372442c689a63afe99e"


def header_only(script):
    # Run the reviewed generator up to its header write, before the original driver build.
    boundary = b"(OUT / 'OriginalLegacyFramebufferABI.h').write_text(header)\n"
    require(script.count(boundary) == 1, "Missing or ambiguous generator boundary")
    prefix = script.partition(boundary)[0] + boundary
    require(b"build-arm-driver.py" not in prefix, "Unexpected nested compilation")
    return prefix


def generate(folder):
    scripts = folder / "scripts"
    scripts.mkdir()
    program = boot140.blob(SHENG, f"scripts/{SCRIPT}", GENERATOR)
    fixture = boot140.blob(SHENG, f"scripts/{FIXTURE}", DESCRIPTOR)
    target = boot140.blob(CORE, "scripts/kernel_target.py", TARGET)
    (scripts / SCRIPT).write_bytes(header_only(program))
    (scripts / FIXTURE).write_bytes(fixture)
    (scripts / "kernel_target.py").write_bytes(target)
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "TMP", "TEMP") if k in os.environ}
    env.update(
        UNIXNU_IPSW_BUILD="26C5035r",
        UNIXNU_XNU_TARGET="macosx",
        UNIXNU_XNU_ARCH="arm64e",
        UNIXNU_IOS_VERSION="27.0",
        UNIXNU_PAGE_SIZE="16384",
    )
    runner = (
        "import runpy,sys;sys.path.insert(0,sys.argv[1]);runpy.run_path(sys.argv[2],run_name='__main__')"
    )
    subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", runner, scripts, scripts / SCRIPT],
        cwd=folder,
        env=env,
        check=True,
        timeout=35,
    )
    header = (folder / "build/native-legacy-display" / HEADER).read_bytes().replace(b"\r\n", b"\n")
    info = json.loads(fixture)
    layout = (info["base_slots"], len(info["slots"]), int(info["instance_size"], 16))
    require(layout == (272, 483, 9120) and b"#define NATIVE_LEGACY_MACOS 1" in header, "Display layout")
    require(sha256(header).hexdigest() == GENERATED, "Unexpected generated header")
    (folder / HEADER).write_bytes(header)
    return {
        "base_slots": layout[0],
        "class_slots": layout[1],
        "instance_bytes": layout[2],
        "header_sha256": sha256(header).hexdigest(),
        "fixture_sha256": DESCRIPTOR,
    }


def variant(folder):
    original = boot140.blob(GOP, LEGACY, BASE)
    patch = boot140.source("patches/upstream/GopFramebuffer-jinghu.patch", PATCH)
    local = folder / LEGACY
    local.write_bytes(original)
    subprocess.run(
        ["git", "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn", "-"],
        input=patch,
        cwd=folder,
        env={**os.environ, "GIT_CEILING_DIRECTORIES": str(folder.parent)},
        timeout=30,
        check=True,
    )
    changed = local.read_bytes()
    require(sha256(changed).hexdigest() == PATCHED, "O80 display patch")
    return sha256(changed).hexdigest()


def stage(folder, fetch=False):
    boot140.prepare(fetch)
    spec = pins()[SHENG.name]
    if fetch:
        fetch_source(SHENG.name, spec)
    verify(SHENG, spec["commit"])
    return {
        **generate(folder),
        "upstream_sha256": BASE,
        "boot140_sha256": variant(folder),
        "boot140_revision": boot140.REVISION,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        print(json.dumps(stage(Path(tmp).resolve(), args.fetch), sort_keys=True))


if __name__ == "__main__":
    main()
