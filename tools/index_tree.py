"""Apply reviewed changes in a disposable index. Keep the source checkout and its objects unchanged."""

import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from .validation import require


@contextmanager
def temporary_index(repo, revision):
    with TemporaryDirectory() as scratch:
        out = Path(scratch).resolve()
        objects = out / "objects"
        objects.mkdir()
        cmd = ["git", "-C", repo, "-c", "core.autocrlf=false"]
        base = subprocess.check_output(
            [*cmd, "rev-parse", "--path-format=absolute", "--git-path", "objects"], text=True
        ).strip()
        env = dict(
            os.environ,
            GIT_INDEX_FILE=str(out / "index"),
            GIT_OBJECT_DIRECTORY=str(objects),
            GIT_ALTERNATE_OBJECT_DIRECTORIES=base,
            LC_ALL="C",
        )

        def git(*args, content=None):
            return subprocess.run(
                [*cmd, *args], env=env, check=True, input=content, capture_output=True, timeout=90
            ).stdout

        require(
            git("rev-parse", "--verify", revision + "^{commit}").decode().strip() == revision,
            "Index base",
        )
        git("read-tree", revision)
        yield git


def apply(git, content, check=False):
    options = ("--check",) if check else ()
    git("apply", "--cached", "--whitespace=nowarn", *options, "-", content=content)


def staged_files(git, paths):
    names = list(paths)
    output = git("cat-file", "--batch", content=b"".join(f":{name}\n".encode() for name in names))
    cursor = 0
    result = {}
    for name in names:
        boundary = output.index(b"\n", cursor)
        _, kind, size = output[cursor:boundary].split()
        start = boundary + 1
        cursor = start + int(size)
        require(kind == b"blob" and output[cursor : cursor + 1] == b"\n", "Git blob stream")
        result[name] = output[start:cursor]
        cursor += 1
    require(cursor == len(output), "Unconsumed Git output")
    return result
