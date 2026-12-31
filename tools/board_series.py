"""Replay the declared Boot 140 patch order without executing the peer's build or packaging scripts."""

import json
import posixpath
import subprocess
import tomllib

from . import boot140, o80_pmap
from .index_tree import apply, staged_files, temporary_index
from .sources import CORE, REPOS, pins
from .validation import require

PROFILE = "macos-27.3-26C5035r"
ROOTS = {"arch": "profiles/arch/arm64e", "os": "profiles/os/" + PROFILE, "device": ""}
HOST = "patches/upstream/UniXNU-host-jinghu.patch"
DUAL = o80_pmap.CUMULATIVE


def resolve(entry, series=None):
    key, colon, rel = entry.partition(":")
    if colon:
        require(key in ROOTS and rel, "Unknown patch reference")
        base = ROOTS[key]
    else:
        require(series is not None, "Unqualified series")
        key, source = series
        base = posixpath.dirname(source)
        rel = entry
    path = posixpath.normpath(posixpath.join(base, rel))
    require(
        path not in (".", "..")
        and not path.startswith(("/", "../"))
        and "\\" not in path
        and ":" not in path,
        "Patch path",
    )
    return ("device" if key == "device" else "core", path)


def ordered_sources(host, device, config):
    entries = []
    sizes = []
    for series in config["kernel"]["patch_series"]:
        target = resolve(series)
        git = device if target[0] == "device" else host
        listing = git("show", ":" + target[1]).decode().splitlines()
        group = [
            resolve(line.strip(), target)
            for line in listing
            if line.strip() and not line.strip().startswith("#")
        ]
        entries.extend(group)
        sizes.append(len(group))
    require(len(entries) == len(set(entries)), "Duplicate patch")
    bodies = {}
    for layer, git in (("device", device), ("core", host)):
        items = staged_files(git, [p for k, p in entries if k == layer])
        bodies.update({(layer, name): value for name, value in items.items()})
    return sizes, [(path, bodies[(key, path)]) for key, path in entries]


def reason(exc):
    return exc.stderr.decode("utf8", "replace").splitlines()[:3]


def trial(core_revision, patched=True):
    config = tomllib.loads(boot140.source("board.toml").decode())
    require(config["board"]["os_profile"] == PROFILE, "Profile")
    revision = pins()["xnu"]["commit"]
    result = {"core": core_revision, "device": boot140.REVISION, "xnu": revision, "host_patch": patched}
    with (
        temporary_index(CORE, core_revision) as host,
        temporary_index(boot140.PEER, boot140.REVISION) as dev,
    ):
        if patched:
            try:
                apply(host, boot140.source(HOST))
            except subprocess.CalledProcessError as exc:
                return {**result, "failed": HOST, "reason": reason(exc)}
        sizes, stack = ordered_sources(host, dev, config)
        tracked = {name for name, _ in stack}
        available = dev("ls-files", "patches/xnu/*.patch").decode().splitlines()
        result.update(layers=sizes, ordered=len(stack), unlisted=sorted(set(available) - tracked))
    with temporary_index(REPOS / "xnu", revision) as git:
        for i, (name, data) in enumerate(stack, 1):
            try:
                apply(git, data)
            except subprocess.CalledProcessError as exc:
                return {**result, "applied": i - 1, "failed": name, "reason": reason(exc)}
        result.update(applied=len(stack), tree=git("write-tree").decode().strip())
        if DUAL not in tracked:
            try:
                apply(git, boot140.source(DUAL), check=True)
                result["separate_dual_bank_check"] = True
            except subprocess.CalledProcessError as exc:
                result.update(separate_dual_bank_check=False, dual_bank_reason=reason(exc))
            before = result["tree"]
            full = o80_pmap.target_tree(git, revision)
            git("read-tree", before)
            delta = o80_pmap.derived(git, before, full)
            result["incremental"] = {
                "hunks": delta.count(b"\n@@ "),
                "sha256": o80_pmap.digest(delta),
                "tree": git("write-tree").decode().strip(),
                "file_sha256": o80_pmap.digest(git("show", ":" + o80_pmap.PATH)),
            }
        return result


if __name__ == "__main__":
    boot140.prepare()
    report = trial(pins()[CORE.name]["commit"])
    print(json.dumps(report, indent=2))
    require(report.get("layers") == [98, 1, 77, 9] and report.get("applied") == 185, "O80 patch replay")
    require(report["tree"] == "4c44583efdb4a86a658b81c1b25ca01c807813c8", "Unexpected peer tree")
    require(
        not report["separate_dual_bank_check"] and report["incremental"]["hunks"] == 3,
        "Review the delta",
    )
