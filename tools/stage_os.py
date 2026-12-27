"""Rebase the two log calls with a sheng-only prerequisite out of the OS series."""

from hashlib import sha256
from pathlib import Path


def pinned(path: Path, digest: str) -> str:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Upstream changed: audit {path.name} before regeneration")
    return data.decode()


def stage(core: Path, target: Path):
    root = core / "profiles/os/macos-27.3-26C5035r"
    series = pinned(
        root / "patches/xnu/series", "47372e2d471b4a05de9bc248b59f354692a7f41795aba1b2ddf7d961c6496b0e"
    )
    boot = pinned(
        core / "patches/xnu-12377/zzz-boot-progress.patch",
        "2e765b4416bab549027a7024c4777b003ca833b80addcc29daafbbcf65241e28",
    )
    start = boot.index("@@ -778,7 +780,9 @@")
    end = boot.index("@@ -1017,7 +1021,9 @@", start)
    if "sheng_pmgr_run" not in boot[start:end] or boot[start:end].count("+\tboot_progress_stage") != 2:
        raise ValueError("Unexpected PMGR dependency")
    target.mkdir(parents=True, exist_ok=True)
    (target / "boot-progress.patch").write_text(
        boot[:start] + boot[end:], encoding="utf-8", newline="\n"
    )
    entries = []
    for raw in series.splitlines():
        row = raw.strip()
        if not row or row.startswith("#"):
            continue
        if row == "arch:../../../patches/xnu-12377/zzz-boot-progress.patch":
            entries.append("boot-progress.patch")
        elif row.startswith("arch:"):
            entries.append(row)
        else:
            path = (root / "patches/xnu" / row).resolve().relative_to(root.resolve())
            entries.append("os:" + path.as_posix())
    (target / "series").write_text("\n".join(entries) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    from .sources import CORE, ROOT

    stage(CORE, ROOT / "build/os")
