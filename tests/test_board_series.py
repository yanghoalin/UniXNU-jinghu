"""Read Git objects without touching an existing index, its pending changes or the working tree."""

import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.board_series import ordered_sources, resolve
from tools.index_tree import apply, staged_files, temporary_index
from tools.o80_pmap import derived


class PatchReplay(unittest.TestCase):
    def test_profile_relative(self):
        series = resolve("arch:patches/xnu/series")
        self.assertEqual(
            resolve("../../../../../patches/xnu/test.patch", series), ("core", "patches/xnu/test.patch")
        )
        self.assertEqual(
            resolve("arch:../../../patches/xnu/test.patch"), ("core", "patches/xnu/test.patch")
        )
        self.assertEqual(
            resolve("p.patch", resolve("device:patches/xnu/series")), ("device", "patches/xnu/p.patch")
        )
        for path in ("../out", "D:/foo", "/outside", r"foo\bar", "arch:../../../../other", "unknown:x"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                resolve(path, ("device", "series"))

    def test_duplicate_refused_before_loading(self):
        def git(*unused):
            return b"# comment\none.patch\n\n one.patch\n"

        with self.assertRaisesRegex(ValueError, "Duplicate"):
            ordered_sources(git, git, {"kernel": {"patch_series": ["device:series"]}})

    def test_unknown_memory_file(self):
        with self.assertRaisesRegex(ValueError, "Unexpected pmap"):
            derived(lambda *_: b"not the selected file", "base", "target")

    def test_isolation(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp)

            def local(*args):
                return subprocess.check_output(["git", "-C", repo, "-c", "core.autocrlf=false", *args])

            local("init", "--quiet")
            sample = repo / "sample"
            sample.write_bytes(b"one\n")
            (repo / "binary").write_bytes(b"a\0\r\n")
            local("add", "--", "sample", "binary")
            revision = (
                local(
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "user.email=fixture@example.invalid",
                    "commit-tree",
                    local("write-tree").decode().strip(),
                    "-m",
                    "fixture",
                )
                .decode()
                .strip()
            )
            sample.write_bytes(b"staged\n")
            local("add", "--", "sample")
            sample.write_bytes(b"unsaved\n")
            before = local("write-tree")
            patch = b"--- a/sample\n+++ b/sample\n@@ -1 +1 @@\n-one\n+two\n"
            with temporary_index(repo, revision) as git:
                apply(git, patch, check=True)
                self.assertEqual(staged_files(git, ["sample"])["sample"], b"one\n")
                apply(git, patch)
                self.assertEqual(
                    staged_files(git, ["binary", "sample"]), {"binary": b"a\0\r\n", "sample": b"two\n"}
                )
                with self.assertRaises(subprocess.CalledProcessError):
                    apply(git, patch)
            self.assertEqual(before, local("write-tree"))
            self.assertEqual(local("show", ":sample"), b"staged\n")
            self.assertEqual(sample.read_bytes(), b"unsaved\n")
