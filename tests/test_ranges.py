"""The optional range fetcher must never accept a full ZIP as a partial response."""

import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock

from tools import fetch_ota, ota


class Ranges(unittest.TestCase):
    def setUp(self):
        self.reply = Mock(status=206)
        self.reply.getheader.side_effect = lambda key, default=None: self.headers.get(key, default)
        self.reply.read.return_value = b"abc"
        self.headers = {"Content-Range": f"bytes 1-3/{ota.LENGTH}"}

    def read(self):
        return fetch_ota.verified_slice(self.reply, 1, 3, sha256(b"abc").hexdigest())

    def test_full_response_is_rejected_without_read(self):
        self.reply.status = 200
        with self.assertRaises(ValueError):
            self.read()
        self.reply.read.assert_not_called()

    def test_response_must_match_extent(self):
        self.headers["Content-Range"] = f"bytes 2-4/{ota.LENGTH}"
        with self.assertRaises(ValueError):
            self.read()
        self.reply.read.assert_not_called()

    def test_length_and_hash(self):
        for data in (b"ab", b"abcx", b"xbc"):
            self.reply.read.return_value = data
            with self.assertRaises(ValueError):
                self.read()

    def test_expected_response(self):
        self.assertEqual(self.read(), b"abc")
        self.reply.read.assert_called_once_with(4)

    def test_do_not_replace_damaged_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / f"{ota.META_OFFSET}_{ota.META_SIZE}"
            path.write_bytes(b"previous")
            fetch = Mock()
            with self.assertRaisesRegex(ValueError, "Existing range"):
                fetch_ota.prepare(Path(folder), fetch)
            fetch.assert_not_called()
            self.assertEqual(path.read_bytes(), b"previous")
