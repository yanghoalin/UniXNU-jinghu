"""The optional peer build may consume only the reviewed Git blobs."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import peer_inputs as peer


class Inputs(unittest.TestCase):
    def test_peer_lock(self):
        self.assertEqual(set(peer.FILES), set(peer.PINS))
        for name, pin in peer.PINS.items():
            self.assertRegex(pin["commit"], r"^[0-9a-f]{40}$")
            self.assertTrue(pin["git"].endswith(f"/{name}.git"))
            for path, digest in peer.FILES[name].items():
                self.assertFalse(path.is_absolute() or ".." in path.parts)
                self.assertIn(path.suffix, {".h", ".c"})
                self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def test_decline_unreviewed_blob(self):
        name = peer.TOUCH
        with (
            TemporaryDirectory() as temp,
            patch.object(peer, "verify") as verify,
            patch.object(peer.subprocess, "check_output", return_value=b"different") as read,
        ):
            root = Path(temp)
            with self.assertRaisesRegex(ValueError, "source changed"):
                peer.stage(root, name)
            revision = peer.PINS[name]["commit"]
            verify.assert_called_once_with(peer.REPOS / name, revision)
            self.assertTrue(read.call_args.args[0][-1].startswith(revision + ":"))
            self.assertFalse(list(root.rglob("*.h")))
