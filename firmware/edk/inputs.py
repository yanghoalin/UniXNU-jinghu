"""Prepare isolated inputs for the two ARM64 UEFI modules used by the jinghu menu."""

import argparse
import shutil
from pathlib import Path

from tools import sources
from tools.sources import CORE, REPOS, ROOT, git, verify
from tools.validation import require

# The older host fixture stays pinned independently until all board regressions are reviewed.
MENU_COMMIT = "f78cd0e96519a599ee89d1ab2446c45d2c2d318d"
MENU = REPOS / "Mu-XringO1-menu"
EDK = REPOS / "edk2-uefi"
DARWIN = "drivers/DarwinBoot"
SUBMODULES = [
    (CORE, DARWIN),
    (EDK, sources.FDT_MODULE),
    (EDK, "MdePkg/Library/MipiSysTLib/mipisyst"),
    (EDK, "BaseTools/Source/C/BrotliCompress/brotli"),
]
APP_INF = "UniXNUPkg/Application/UniXNU/UniXNU.inf"
DRIVER_INF = "DarwinBootPkg/Driver/DarwinBoot.inf"


def module(parent, path, fetch=False):
    mode, kind, revision, _ = git(parent, "ls-tree", "HEAD", "--", path).split()
    require((mode, kind) == ("160000", "commit"), f"Invalid gitlink: {path}")
    dest = parent / path
    if fetch and (not dest.exists() or not any(dest.iterdir())):
        git(parent, "submodule", "update", "--init", "--checkout", "--depth=1", "--", path)
    verify(dest, revision)
    return revision


def inputs(fetch=False):
    pins = sources.pins()
    sources.check_locks(pins)
    required = {
        CORE: pins[CORE.name],
        EDK: pins["edk2"],
        MENU: dict(pins["Mu-XringO1"], commit=MENU_COMMIT),
    }
    if fetch:
        REPOS.mkdir(parents=True, exist_ok=True)
    for folder, spec in required.items():
        if fetch:
            sources.fetch_source(folder.name, spec)
        verify(folder, spec["commit"])
    return {path: module(parent, path, fetch) for parent, path in SUBMODULES}


def stage(directory):
    # Staging is in a new build folder. The original DSC and both upstream checkouts stay intact.
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    src = CORE / "package"
    shutil.copy2(src / "build.sh", directory)
    shutil.copytree(src / "UniXNUPkg", directory / "UniXNUPkg")
    shutil.copytree(CORE / DARWIN / "DarwinBootPkg", directory / "DarwinBootPkg")
    dsc = directory / "UniXNUPkg/UniXNUPkg.dsc"
    text = dsc.read_text(encoding="utf8")
    require(text.count("[Components]") == 1 and DRIVER_INF not in text, "Unexpected package layout")
    # Keep the upstream stand-alone test modules, as build.sh collects them as well.
    dsc.write_text(text.replace("[Components]", "[Components]\n  " + DRIVER_INF), encoding="utf8")
    require((directory / DRIVER_INF).is_file() and (directory / APP_INF).is_file(), "Missing module")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Download missing sources")
    parser.add_argument("--stage", type=Path, help="Create a fresh staging folder below build/")
    args = parser.parse_args()
    print("Pinned submodules:", inputs(args.fetch))
    if args.stage:
        destination = args.stage.resolve()
        require(destination.is_relative_to((ROOT / "build").resolve()), "Stage below build/")
        stage(destination)
