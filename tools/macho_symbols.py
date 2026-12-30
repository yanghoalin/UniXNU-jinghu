"""Inspect names in an arm64e Mach-O symbol table without loading or executing code."""

from struct import iter_unpack, unpack_from
from typing import NamedTuple

from .validation import require


class Symbols(NamedTuple):
    deployment: tuple[int, int] | None
    defined: frozenset[bytes]
    needed: frozenset[bytes]
    weak: frozenset[bytes]


def symbol_table(data, kind):
    require(len(data) >= 32, "Short Mach-O header")
    magic, cpu, subtype, actual, count, size = unpack_from("<6I", data)
    require(
        (magic, cpu, subtype & 0xFFFFFF, actual) == (0xFEEDFACF, 0x100000C, 2, kind),
        "Expected arm64e object or executable",
    )
    pos, end = 32, 32 + size
    require(end <= len(data) and count <= size // 8, "Command bounds")
    table = deployment = None
    for _ in range(count):
        require(pos + 8 <= end, "Truncated command")
        cmd, length = unpack_from("<II", data, pos)
        require(8 <= length <= end - pos and length % 8 == 0, "Command length")
        if cmd == 2:  # LC_SYMTAB
            require(table is None and length == 24, "Invalid symbol table command")
            table = unpack_from("<4I", data, pos + 8)
        elif cmd == 0x32:  # LC_BUILD_VERSION
            require(deployment is None and length >= 24, "Invalid build version")
            platform, minimum, _, tools = unpack_from("<4I", data, pos + 8)
            require(24 + tools * 8 == length, "Build tools count")
            deployment = platform, minimum
        pos += length
    require(pos == end and table, "Missing symbol table")
    offset, count, strings, size = table
    require(
        end <= offset < offset + count * 16 <= strings < strings + size <= len(data),
        "Invalid symbol table bounds",
    )
    return deployment, table


def section_addresses(data, names):
    """Keep local N_SECT locations as well as external ones for initializer inspection."""
    _, (offset, count, strings, size) = symbol_table(data, 2)
    wanted = {name.encode("ascii") + b"\0": name for name in names}
    found = {}
    for idx, tag, section, _, value in iter_unpack(
        "<IBBHQ", memoryview(data)[offset : offset + count * 16]
    ):
        if tag & 0xE0 or tag & 0x0E != 0x0E or not section or not idx:
            continue
        require(idx < size, "Bad section symbol index")
        for raw, name in wanted.items():
            if data.startswith(raw, strings + idx, strings + size):
                require(name not in found, "Duplicate initializer definition")
                found[name] = value
    return found


def read_symbols(data, kind):
    deployment, (offset, count, strings, size) = symbol_table(data, kind)
    defined, needed, weak = set(), set(), set()
    entries = memoryview(data)[offset : offset + count * 16]
    for idx, tag, _, desc, value in iter_unpack("<IBBHQ", entries):
        if tag & 0xE0 or not tag & 1:  # Exclude debug and local names.
            continue
        require(0 < idx < size, "Bad string table index")
        start = strings + idx
        stop = data.find(b"\0", start, strings + size)
        require(stop > start, "Empty or unterminated external name")
        name = data[start:stop]
        ntype = tag & 0x0E
        if ntype in (0x0E, 2):  # N_SECT, N_ABS
            defined.add(name)
        elif not ntype and not value:  # Undefined, excluding tentative/common symbols.
            (weak if desc & 0x40 else needed).add(name)
    return Symbols(deployment, frozenset(defined), frozenset(needed), frozenset(weak))


def compare(kernel, obj):
    # Name presence alone cannot show class layout, linkage visibility or runtime support.
    missing = sorted(obj.needed - kernel.defined)
    return {
        "defined_names": len(obj.defined),
        "required_names": len(obj.needed),
        "weak_imports": len(obj.weak),
        "found_in_kernel": len(obj.needed & kernel.defined),
        "missing_count": len(missing),
        "missing_sample": [s[:125].decode("ascii", "backslashreplace") for s in missing[:16]],
    }
