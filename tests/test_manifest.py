"""Fast checks for the public device repository. No fetched dependencies needed."""

import fnmatch
import json
import subprocess
import tomllib
import unittest
from pathlib import Path

from tools import sources

ROOT = sources.ROOT


class Manifest(unittest.TestCase):
    def test_resolved_sources(self):
        repos = sources.pins()
        sources.check_locks(repos)
        workflow = (ROOT / ".github/workflows/porting-record.yml").read_text(encoding="utf8")
        self.assertIn("ref: " + repos["UniXNU"]["commit"], workflow)

    def test_stale_source(self):
        for name in ("libdispatch", "Mu-XringO1", sources.SOC.name):
            with self.subTest(name=name), self.assertRaises(ValueError):
                repos = sources.pins()
                repos[name]["commit"] = "0" * 40
                sources.check_locks(repos)

    def test_vendor_metadata(self):
        expected = json.loads((ROOT / "fixtures/firmware.json").read_text(encoding="utf8"))
        target = tomllib.loads((ROOT / "target.toml").read_text(encoding="utf8"))
        actual = {}
        for line in (ROOT / "proprietary-files.txt").read_text(encoding="utf8").splitlines():
            if not line or line.startswith("#"):
                continue
            path, origin, size, digest, consumer = line.split(" | ")
            self.assertNotIn(path, actual)
            self.assertIn(target["firmware"]["build"], origin)
            self.assertTrue(consumer)
            actual[path] = {"bytes": int(size), "sha256": digest}
        self.assertEqual(expected, actual)
        self.assertEqual(len(actual), target["factory_package"]["firmware_files_checked"])

    def test_record_coverage(self):
        record = tomllib.loads((ROOT / "porting.toml").read_text(encoding="utf8"))
        patterns = [p for area in record["area"] for p in area["paths"]]
        if (ROOT / ".git").exists():
            data = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
            names = data.decode("utf8").split("\0")
        else:
            names = (
                file.relative_to(ROOT).as_posix()
                for file in ROOT.rglob("*")
                if file.is_file()
                and not {"build", "__pycache__", ".ruff_cache"}.intersection(file.relative_to(ROOT).parts)
            )
        for name in names:
            if not name or name == "porting.toml" or Path(name).suffix in (".md", ".rst"):
                continue
            self.assertTrue(any(fnmatch.fnmatchcase(name, pat) for pat in patterns), name)
