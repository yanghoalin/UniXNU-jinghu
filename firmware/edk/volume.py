"""Read back a small uncompressed EDK II FFS2 test volume. Never accept it as board firmware."""

from hashlib import sha256
from struct import iter_unpack, unpack_from
from uuid import UUID

from tools.validation import require

FFS2 = UUID("8c8ce578-8a3d-4f1c-9935-896185c32dd3")


def header_size(data):
    require(len(data) >= 72 and data[16:32] == FFS2.bytes_le, "Expected FFS2")
    size, signature, attrs, length, _, ext, _, version = unpack_from("<Q4sIHHHBB", data, 32)
    require(signature == b"_FVH" and version == 2 and size == len(data), "Invalid volume header")
    require(attrs & 0x800 and not ext, "Unsupported erase polarity or extended volume header")
    require(
        length == 72
        and unpack_from("<IIII", data, 56) == (size // 4096, 4096, 0, 0)
        and not size % 4096,
        "Unexpected test FV block map",
    )
    require(sum(w for (w,) in iter_unpack("<H", data[:length])) % 65536 == 0, "FV checksum")
    return length


def files(data):
    pos = header_size(data)
    while pos < len(data):
        head = data[pos : pos + 24]
        if head == b"\xff" * len(head):
            require(all(v == 255 for v in data[pos:]), "Unexpected data after erased space")
            break
        require(len(head) == 24 and head[23] == 0xF8, "Incomplete FFS file")
        require((sum(head[:17]) + sum(head[18:23])) % 256 == 0, "FFS header checksum")
        size = int.from_bytes(head[20:23], "little")
        require(not head[19] & 1 and 24 <= size <= len(data) - pos, "FFS size")
        payload = data[pos + 24 : pos + size]
        checksum = (-sum(payload) & 255) if head[19] & 0x40 else 0xAA
        require(head[17] == checksum, "FFS data checksum")
        if head[18] != 0xF0:
            yield UUID(bytes_le=bytes(head[:16])), head[18], payload
        pos += (size + 7) & ~7


def executable(payload):
    pos = 0
    binaries = []
    while pos < len(payload):
        require(len(payload) - pos >= 4, "Short section header")
        length = int.from_bytes(payload[pos : pos + 3], "little")
        require(4 <= length < 0xFFFFFF and pos + length <= len(payload), "Section size")
        kind = payload[pos + 3]
        require(kind in (0x10, 0x15, 0x13), "Unexpected section")
        if kind == 0x10:
            binaries.append(payload[pos + 4 : pos + length])
        pos += (length + 3) & ~3
    require(len(binaries) == 1, "Expected one PE32 section")
    return binaries[0]


def verify_volume(data, expected):
    remaining = dict(expected)
    require(len(remaining) == 2, "Expected two distinct module IDs")
    matched = []
    for identifier, kind, payload in files(data):
        require(identifier in remaining, "Unexpected or repeated file GUID")
        file_type, binary = remaining.pop(identifier)
        require(kind == file_type, "Incorrect firmware file type")
        require(executable(payload) == binary, "Embedded executable differs from linked file")
        matched.append(str(identifier))
    require(not remaining, "Missing module in FV")
    return {"bytes": len(data), "sha256": sha256(data).hexdigest(), "matched_files": matched}
