"""Pinned checkouts. Network operations run only when this file is invoked directly."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT.parent / "jinghu-work"
ASSETS = Path(os.environ.get("JINGHU_ASSETS") or WORK).expanduser().resolve()
REPOS = WORK / "repos"
CORE = REPOS / "UniXNU"
SOC = REPOS / "UniXNU-xring-o1-common"
SUBMODULES = (
    "drivers/ArmDTPlatform",
    "drivers/DarwinBoot",
    "drivers/GopFramebuffer",
    "kits/XnuPrelink",
)
FDT_MODULE = "MdePkg/Library/BaseFdtLib/libfdt"
FDT_DIR = REPOS / "edk2" / FDT_MODULE / "libfdt"
DEPENDENCIES = [(CORE, path) for path in SUBMODULES] + [(REPOS / "edk2", FDT_MODULE)]
BOARD_REPOS = {"UniXNU", SOC.name, "Mu-XringO1", "UniXNU-violin", "uefi-violin", "UniXNU-sheng-v1"}


def pins():
    data = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    for name, spec in data.items():
        if (
            not re.fullmatch(r"[A-Za-z0-9_-]+", name)
            or not re.fullmatch(r"https://github\.com/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+\.git", spec["git"])
            or not re.fullmatch(r"[a-f0-9]{40}", spec["commit"])
        ):
            raise ValueError(f"Invalid source {name}")
    return data


def check_locks(repos):
    """Local module overrides must agree with the pins a regular UniXNU fetch sees."""
    def read(name):
        return tomllib.loads((ROOT / name).read_text(encoding="utf-8"))

    feed = read("feeds.toml")["source"]
    if feed != [{"kind": "soc", "name": "xring-o1", **repos[SOC.name]}]:
        raise ValueError("The O1 SoC feed and sources.json disagree")
    refs = {k: {"commit": v["commit"]} for k, v in repos.items() if k not in BOARD_REPOS}
    if read("unixnu.lock")["source"] != refs:
        raise ValueError("The UniXNU lock and sources.json disagree")
    reference = read("target.toml")["reference"]
    for name, key in [("Mu-XringO1", "uefi_revision"), ("UniXNU-violin", "violin_revision")]:
        if repos[name]["commit"][:7] != reference[key]:
            raise ValueError(f"{name}: stale board reference in target.toml")


def git(folder, *args):
    # Respect line-ending rules of existing Windows checkouts. New clones pin LF below.
    return subprocess.check_output(
        ["git", "-C", folder, "-c", "core.longpaths=true", *args], text=True, encoding="utf-8"
    ).strip()


def verify(folder, expected):
    if not (folder / ".git").exists():
        raise ValueError(f"Missing checkout: {folder.name}. Run python tools/sources.py to fetch it.")
    if git(folder, "rev-parse", "HEAD") != expected:
        raise ValueError(f"{folder.name}: unexpected revision, left unchanged")
    if git(folder, "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all"):
        raise ValueError(f"{folder.name}: tracked files differ from the pinned tree, left unchanged")


def selection(scope):
    repos = pins()
    check_locks(repos)
    if scope == "ram":
        return {"Mu-XringO1": repos["Mu-XringO1"]}, []
    if scope == "kernel":
        names = (repos.keys() - BOARD_REPOS - {"edk2"}) | {CORE.name, SOC.name}
        return ({n: repos[n] for n in sorted(names)}, [(CORE, path) for path in SUBMODULES])
    if scope != "full":
        raise ValueError(f"Unknown source selection: {scope}")
    return repos, DEPENDENCIES


def check(scope="full"):
    repos, dependencies = selection(scope)
    for name, spec in repos.items():
        verify(REPOS / name, spec["commit"])
    modules = {}
    for parent, path in dependencies:
        mode, kind, sha, _ = git(parent, "ls-tree", "HEAD", "--", path).split()
        if (mode, kind) != ("160000", "commit"):
            raise ValueError(f"Not a pinned submodule: {path}")
        verify(parent / path, sha)
        modules[parent.name + "/" + path] = sha
    return {"revisions": {n: s["commit"] for n, s in repos.items()}, "submodules": modules}


def fetch_source(name, spec):
    final = REPOS / name
    if final.exists():
        verify(final, spec["commit"])
        return
    # A failed download must not leave a broken checkout at the final path.
    with tempfile.TemporaryDirectory(dir=REPOS, prefix=".fetch-") as temp:
        destination = Path(temp) / name
        destination.mkdir()
        git(destination, "init", "--quiet")
        git(destination, "config", "core.autocrlf", "false")
        git(destination, "config", "core.longpaths", "true")
        git(destination, "remote", "add", "origin", spec["git"])
        git(destination, "fetch", "--no-tags", "--depth=1", "origin", spec["commit"])
        if name == "edk2":
            git(
                destination,
                "sparse-checkout",
                "set",
                "--cone",
                "MdePkg/Include",
                "MdePkg/Library/BaseFdtLib",
            )
        git(destination, "checkout", "--quiet", "--detach", spec["commit"])
        verify(destination, spec["commit"])
        destination.rename(final)


def fetch_missing(scope="full"):
    repos, dependencies = selection(scope)
    REPOS.mkdir(parents=True, exist_ok=True)
    for name, spec in repos.items():
        fetch_source(name, spec)
    for parent, path in dependencies:
        dest = parent / path
        if not dest.exists() or not any(dest.iterdir()):
            git(parent, "submodule", "update", "--init", "--checkout", "--depth=1", "--", path)
    check(scope)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    selection_args = parser.add_mutually_exclusive_group()
    selection_args.add_argument("--ram-only", dest="scope", action="store_const", const="ram")
    selection_args.add_argument("--kernel-only", dest="scope", action="store_const", const="kernel")
    parser.set_defaults(scope="full")
    args = parser.parse_args()
    fetch_missing(args.scope)
    print(f"Pinned inputs verified ({args.scope}).")
