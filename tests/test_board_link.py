"""Keep a partial board link distinct from standalone or kernel definitions."""

import unittest

from tools import board_link as link
from tools.display_abi import header_only
from tools.macho_symbols import Symbols


def obj(exports=(), imports=(), weak=()):
    return Symbols(None, frozenset(exports), frozenset(imports), frozenset(weak))


class BoardLink(unittest.TestCase):
    def test_explicit_generator_end(self):
        end = b"(OUT / 'OriginalLegacyFramebufferABI.h').write_text(header)\n"
        self.assertEqual(header_only(end + b"build-arm-driver.py"), end)
        for raw in (b"", end * 2, b"build-arm-driver.py" + end):
            with self.assertRaises(ValueError):
                header_only(raw)

    def test_check_direct_edges(self):
        graph = {
            "presenter": obj([link.HANDOFF], imports=[link.CALLBACK]),
            "reference": obj([link.CALLBACK]),
            "o80": obj([link.CALLBACK], [link.OFFER], weak=[link.COPY, link.REFRESH]),
            "probe": obj([link.OFFER], [link.HANDOFF]),
            "touch": obj([link.TOUCH], weak=[link.KICK]),
            "refresh": obj([link.COPY, link.REFRESH, link.KICK]),
        }
        self.assertEqual(len(link.validate_edges(graph)), 7)
        for name in graph:
            with self.subTest(name=name), self.assertRaises(ValueError):
                link.validate_edges({**graph, name: obj()})
        with self.assertRaises(ValueError):
            link.validate_edges({**graph, "presenter": obj(weak=[link.CALLBACK])})

    def test_group_still_requires_external_code(self):
        exports = [
            link.CALLBACK,
            link.COPY,
            link.REFRESH,
            link.TOUCH,
            link.KICK,
            link.OFFER,
            link.HANDOFF,
        ]
        kernel = obj([b"_k"])
        missing = [b"_k", b"_native_legacy_unknown", b"__Z22IOMobileFramebufferLegacy", b"_other"]
        report = link.inspect_group(kernel, obj(exports, missing, [b"_may"]))
        self.assertEqual(report["missing_groups"], {"display glue": 1, "framebuffer": 1, "other": 1})
        self.assertEqual(report["missing_count"], 3)
        self.assertEqual(report["unresolved_weak"], ["_may"])
        for group in (obj(exports[1:]), obj(exports, [link.COPY]), obj(exports, weak=[link.KICK])):
            with self.assertRaises(ValueError):
                link.inspect_group(kernel, group)
