"""Check the XNU patch order in an isolated Git index and object database."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from . import kernel_logic
from .sources import REPOS, SOC
from .stage_os import OS_PATCHES, TOTAL_PATCHES
from .validation import require

EXPECTED_TREE = "9aacf61a3ebfb9065960254b537b1e8ccb68ca93"


def candidates(git, folder):
    """Assess each O1 patch on top of architecture alone. No edits to the stack."""
    result = {}
    for name in (folder / "series").read_text(encoding="utf-8").splitlines():
        if not name or name.startswith("#"):
            continue
        try:
            git("apply", "--cached", "--check", "--whitespace=nowarn", folder / name)
            result[name] = "clean"
        except subprocess.CalledProcessError as exc:
            if "patch failed:" not in exc.stderr and "does not apply" not in exc.stderr:
                raise
            result[name] = "context conflict"
    require(len(result) == 10, "O1 patch list drift")
    return result


def verify_patch_stack(status, out):
    repo = REPOS / "xnu"
    revision = status["board"]["os"]["xnu_revision"]
    series = [Path(p) for p in status["patch_order"]]
    require(len(series) == len(set(series)) == TOTAL_PATCHES, "Incomplete, changed or duplicate patch stack")
    folder = SOC / "patches/xnu"
    soc_patches = [p for p in series if p.parent == folder]
    require(len(soc_patches) == 1 and soc_patches[0].name.startswith("05-"), "O1 patch selection")
    with tempfile.TemporaryDirectory(dir=out) as td:
        temp = Path(td).resolve()
        objects = temp / "objects"
        objects.mkdir()
        base = subprocess.check_output(
            ["git", "-C", repo, "rev-parse", "--absolute-git-dir"], text=True
        ).strip()
        env = dict(
            os.environ,
            GIT_INDEX_FILE=str(temp / "index"),
            GIT_OBJECT_DIRECTORY=str(objects),
            GIT_ALTERNATE_OBJECT_DIRECTORIES=str(Path(base) / "objects"),
            LC_ALL="C",
        )

        def git(*args):
            cmd = ["git", "-C", repo, "-c", "core.autocrlf=false", *args]
            return subprocess.run(
                cmd,
                capture_output=True,
                env=env,
                check=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            ).stdout.strip()

        require(git("rev-parse", "HEAD") == revision, "XNU base does not match this OS")
        git("read-tree", revision)
        for ix, patch in enumerate(series, 1):
            if patch == soc_patches[0]:
                review = candidates(git, folder)
            try:
                git("apply", "--cached", "--whitespace=nowarn", str(patch))
            except subprocess.CalledProcessError as exc:
                raise ValueError(f"Patch {ix}/{len(series)} {patch.name}: {exc.stderr}") from exc
        changed = git("diff", "--cached", "--name-only", revision)
        tree = git("write-tree")
        require(tree == EXPECTED_TREE, f"Patched XNU tree changed: {tree}, files: {len(changed.splitlines())}")

        def read(path):
            return git("show", ":" + path)

        cpu = kernel_logic.run(out, read, status["board"])
        split = series.index(soc_patches[0])
        groups = {"architecture": split, "soc": 1, "os": len(series) - split - 1}
        require(groups == {"architecture": 98, "soc": 1, "os": OS_PATCHES}, "Layer ordering changed")
        return {
            "base": revision,
            "applied": len(series),
            "layers": groups,
            "changed": len(changed.splitlines()),
            "tree": tree,
            "o1_on_arch_only": review,
            "o1_selected": soc_patches[0].name,
            "kernel_logic": cpu,
        }
