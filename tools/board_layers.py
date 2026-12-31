"""Check the five published O80 dependency patches without running patched sources."""

import argparse
import json
import tomllib

from . import boot140
from .index_tree import apply, temporary_index
from .sources import CORE, REPOS, ROOT, SOC, fetch_source, pins, verify
from .validation import require

MALI = "NativeMaliMetal"
KEYS = "AppleKeyStoreState"
GOP = "GopFramebuffer"
EXTRA = {
    MALI: {
        "git": "https://github.com/liang1228/NativeMaliMetal.git",
        "commit": "a353fdb9656be66bffd669381cb12099e7bcc1c0",
    },
    KEYS: {
        "git": "https://github.com/UniXNU/AppleKeyStoreState.git",
        "commit": "f08daaacce161c5eb462c5fc29fc3aded248e1a9",
    },
}
TREES = {
    "UniXNU-host": "f3a4230906d6b995db10f576772d8ac7c1aec865",
    SOC.name: "706515b48423d3fece014c6ca3e9369a9f37f240",
    GOP: "c9f44b3df2f79e615ee16749cb0e60b983c6ce45",
    KEYS: "41d3324c61ac789456f5ae528fe7029d098cea2a",
    MALI: "e5238e1096c282249a182556f2db26eb426489cc",
}


def components():
    core = pins()
    feeds = tomllib.loads(boot140.source("feeds.toml").decode())["source"]
    by_name = {row["name"]: {"git": row["git"], "commit": row["commit"]} for row in feeds}
    require(by_name == {"xring-o1": core[SOC.name], MALI: EXTRA[MALI]}, "O80 input change")
    lock = tomllib.loads(boot140.source("unixnu.lock").decode())
    require(
        lock == tomllib.loads((ROOT / "unixnu.lock").read_text(encoding="utf8")),
        "Different source locks",
    )
    with temporary_index(CORE, core[CORE.name]["commit"]) as git:

        def submodule(name):
            entry = git("ls-tree", "HEAD", f"drivers/{name}").decode().split()
            require(entry[:2] == ["160000", "commit"], "Missing driver pin")
            return entry[2]

        require(submodule(KEYS) == EXTRA[KEYS]["commit"], "Different keystore version")
        display = submodule(GOP)
    return {
        "UniXNU-host": (CORE, core[CORE.name]["commit"]),
        SOC.name: (SOC, core[SOC.name]["commit"]),
        GOP: (CORE / "drivers" / GOP, display),
        **{name: (REPOS / name, spec["commit"]) for name, spec in EXTRA.items()},
    }


def check_layers(fetch):
    boot140.prepare(fetch)
    if fetch:
        for name, spec in EXTRA.items():
            fetch_source(name, spec)
    selected = components()
    result = {}
    for name, (repo, revision) in selected.items():
        verify(repo, revision)
        suffix = "-macos27" if name == MALI else ""
        patch = f"patches/upstream/{name}-jinghu{suffix}.patch"
        with temporary_index(repo, revision) as git:
            apply(git, boot140.source(patch))
            tree = git("write-tree").decode().strip()
            require(tree == TREES[name], f"Unexpected patch output: {name}")
            changed = git("diff", "--cached", "--name-only", "--ignore-submodules=all", revision)
            result[name] = {"source": revision, "tree": tree, "changed_files": len(changed.splitlines())}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    layers = check_layers(parser.parse_args().fetch)
    print(json.dumps(layers, indent=2))
    print(f"PASS {len(layers)} Boot 140 dependency patches in temporary indexes")
