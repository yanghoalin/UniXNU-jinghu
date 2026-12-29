"""Select the early-boot macOS series for a board without a GPU addon or an owner root volume."""

from hashlib import sha256
from pathlib import Path

OS_PATCHES = 75
TOTAL_PATCHES = 98 + 1 + OS_PATCHES
UNAVAILABLE = {
    "macos-owner-root-authenticated-open.patch": "957d750a135537a82efbce283f5e6c6ef08105b3e4e371ce8663283820a56b5b",
    "macos-gpu-bundles-sandbox-map.patch": "2e99b4f4d0eeffcd24b676d8e0019cc6958eb72e0662230a3826a2e345949d05",
}
PARITY = "macos-droidvm-k27-parity.patch"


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
    omitted = set()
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
            if path.name in UNAVAILABLE:
                # Leave XNU's ordinary authenticated opens and sandbox checks in place.
                pinned(root / path, UNAVAILABLE[path.name])
                omitted.add(path.name)
            elif path.name == PARITY:
                data = pinned(
                    root / path, "6f1cd7711aefa6afec92650c3e84199df1f1018ac5ea5c6c1dd8549812fc528c"
                )
                first = data.index("diff --git a/bsd/kern/kern_exit.c ")
                last = data.index("diff --git ", first + 1)
                if "native_exit_trace" not in data[first:last]:
                    raise ValueError("Expected optional board exit trace")
                name = "macos-without-exit-trace.patch"
                (target / name).write_text(data[:first] + data[last:], encoding="utf-8", newline="\n")
                entries.append(name)
            else:
                entries.append("os:" + path.as_posix())
    if omitted != set(UNAVAILABLE) or len(entries) != OS_PATCHES:
        raise ValueError("Unexpected early boot exclusions")
    (target / "series").write_text("\n".join(entries) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    from .sources import CORE, ROOT

    stage(CORE, ROOT / "build/os")
