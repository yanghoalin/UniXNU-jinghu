"""Derive the missing memory-map delta from two pinned sources in an isolated Git index."""

from hashlib import sha256

from . import boot140
from .index_tree import apply, temporary_index
from .sources import REPOS, pins
from .validation import require

PATH = "osfmk/arm/pmap/pmap.c"
CUMULATIVE = "patches/xnu/10-jinghu-pmap-dualbank-wc-flushpoc.patch"
SOURCE = "07e1eff1b84977885f539e5e564160e8d36c56438437d1999b7a29e5be06ef16"
CLEAN = "90312d444fae75ef692106aa0ce755bfcf046395fe39d0c8bda72077d2adb9f0"
SERIES = "d7934688ca1e94e4ae1412a14f9b5519a4fdac5569f78241928d19d38dd33e57"
TARGET = "ec4a3e966f59c45652cacae6b0801a19453d6a7314f355ed55b12d1be88ded7c"


def digest(data):
    return sha256(data).hexdigest()


def derived(git, base, target):
    """Compare file contents, not a shared patch name or a successful fuzzy application."""
    require(digest(git("show", ":" + PATH)) == SERIES, "Unexpected pmap after the selected patch series")
    require(digest(git("show", target + ":" + PATH)) == TARGET, "Unexpected Boot 140 pmap")
    delta = git(
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--full-index",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        "--diff-algorithm=myers",
        "-U3",
        base,
        target,
        "--",
        PATH,
    )
    require(
        delta.count(b"\ndiff --git ") == 0
        and delta.startswith(f"diff --git a/{PATH} b/{PATH}\n".encode()),
        "Expected one pmap diff",
    )
    apply(git, delta)
    require(digest(git("show", ":" + PATH)) == TARGET, "Result does not reproduce the complete target")
    require(
        git("diff", "--cached", "--name-only", base).decode().splitlines() == [PATH],
        "Unexpected changed path",
    )
    return delta


def target_tree(git, revision):
    git("read-tree", revision)
    require(digest(git("show", ":" + PATH)) == CLEAN, "XNU pmap base")
    apply(git, boot140.source(CUMULATIVE, SOURCE))
    require(
        git("diff", "--cached", "--name-only", revision).decode().splitlines() == [PATH],
        "Cumulative paths",
    )
    return git("write-tree").decode().strip()


def generate(patches):
    boot140.prepare()
    revision = pins()["xnu"]["commit"]
    with temporary_index(REPOS / "xnu", revision) as git:
        target = target_tree(git, revision)
        git("read-tree", revision)
        contributing = 0
        for path in patches:
            raw = path.read_bytes().replace(b"\r\n", b"\n")
            if PATH.encode() in raw:
                git("apply", "--cached", "--whitespace=nowarn", "--include=" + PATH, "-", content=raw)
                contributing += 1
        base = git("write-tree").decode().strip()
        delta = derived(git, base, target)
    return delta, {
        "file": PATH,
        "source_revision": boot140.REVISION,
        "contributing_patches": contributing,
        "before_sha256": SERIES,
        "after_sha256": TARGET,
        "delta_sha256": digest(delta),
        "hunks": delta.count(b"\n@@ "),
        "hardware_tested": False,
        "memory_window_changed": False,
    }


def add_to_plan(ctx, modules, planner, out):
    original = planner(ctx, modules)
    delta, report = generate(original)
    folder = out / "o80-pmap"
    folder.mkdir(parents=True, exist_ok=True)
    patch = folder / "dual-bank-delta.patch"
    patch.write_bytes(delta)
    (folder / "series").write_text(patch.name + "\n", encoding="ascii", newline="\n")
    ctx.board["kernel"]["patch_series"].append("device:build/o80-pmap/series")
    require(planner(ctx, modules) == [*original, patch.resolve()], "Memory patch must be last")
    return report


def verify_build(tree):
    data = (tree / ".cache/xnu-work" / PATH).read_bytes()
    require(digest(data) == TARGET, "Native work tree differs from Boot 140 pmap")
    return digest(data)
