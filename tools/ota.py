"""Read a local, pinned OS4.0.6.0.XOXCNXM ZIP or previously cached byte ranges.

Only the required partitions and vendor/odm extents are reconstructed. This is
a consistency check against the reference metadata, not signature validation.
"""

from __future__ import annotations

import argparse
import bz2
import json
import lzma
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from struct import unpack_from

from .sources import ROOT

LENGTH = 8662033919
META_OFFSET = 5258
META_SIZE = 297045
META_SHA = "9c2c51cc94fbfdbdddb514f4e8b168f7c5936543c504c89550ab972ec4011baa"
BLOCK = 4096
CHUNK = 512 * BLOCK
RANGE_LIST_SHA = "52a7bb96bba0764f8f9b193b7860c35cbc30baab0391f7ea772a9a844331e4d0"


def check(value, what):
    if not value:
        raise ValueError(what)


def range_plan():
    spec = (ROOT / "fixtures/ranges.json").read_bytes().replace(b"\r\n", b"\n")
    check(sha256(spec).hexdigest() == RANGE_LIST_SHA, "Unexpected list of OTA ranges")
    items = {(x["start"], x["length"]): x["sha256"] for x in json.loads(spec)}
    check(items.get((META_OFFSET, META_SIZE)) == META_SHA, "Missing metadata range")
    check(len(items) == 70 and sum(n for _, n in items) == 16179872, "Wrong OTA range count")
    return items


def read_at(source):
    """Read exactly the requested range. No network fallback, no raw-device input."""
    folder = source.is_dir()
    if not folder:
        check(source.is_file() and source.stat().st_size == LENGTH, "Wrong OTA file size")

    def read(start, n):
        check(0 <= start < start + n <= LENGTH and n <= CHUNK, "Unexpected byte range")
        if folder:
            path = source / f"{start}_{n}"
            check(path.is_file() and path.stat().st_size == n, "Range cache missing or truncated")
            data = path.read_bytes()
        else:
            with source.open("rb") as stream:
                stream.seek(start)
                data = stream.read(n)
        check(len(data) == n, "Short read")
        return data

    return read


def manifest_class():
    # Subset of AOSP update_engine/update_metadata.proto, schema v2.
    # Unknown fields are handled by the protobuf library.
    from google.protobuf import descriptor_pb2 as pb
    from google.protobuf import descriptor_pool, message_factory

    descriptor = pb.FileDescriptorProto(name="jinghu_ota.proto", syntax="proto2")

    def message(name, fields):
        definition = descriptor.message_type.add(name=name)
        for index, key, kind, many in fields:
            item = definition.field.add(name=key, number=index, label=3 if many else 1)
            if isinstance(kind, str):
                item.type = pb.FieldDescriptorProto.TYPE_MESSAGE
                item.type_name = "." + kind
            else:
                item.type = kind

    u64, u32, blob, text = (
        pb.FieldDescriptorProto.TYPE_UINT64,
        pb.FieldDescriptorProto.TYPE_UINT32,
        pb.FieldDescriptorProto.TYPE_BYTES,
        pb.FieldDescriptorProto.TYPE_STRING,
    )
    message("Extent", [(1, "start", u64, False), (2, "blocks", u64, False)])
    message("Info", [(1, "size", u64, False), (2, "digest", blob, False)])
    message(
        "Operation",
        [
            (1, "method", u32, False),
            (2, "offset", u64, False),
            (3, "length", u64, False),
            (6, "dst", "Extent", True),
            (8, "digest", blob, False),
        ],
    )
    message(
        "Partition",
        [(1, "name", text, False), (7, "info", "Info", False), (8, "ops", "Operation", True)],
    )
    message("Manifest", [(3, "block_size", u32, False), (13, "partitions", "Partition", True)])
    pool = descriptor_pool.DescriptorPool()
    pool.Add(descriptor)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName("Manifest"))


def manifest(read):
    data = read(META_OFFSET, META_SIZE)
    check(sha256(data).hexdigest() == META_SHA, "OTA metadata differs")
    magic, version, size, sig = unpack_from(">4sQQI", data)
    check((magic, version, size) == (b"CrAU", 2, META_SIZE - 24), "Payload format")
    info = manifest_class().FromString(data[24:])
    check(info.block_size == BLOCK, "Unexpected OTA block size")
    selected = {
        p.name: p for p in info.partitions if p.name in {"dtbo", "vendor_boot", "odm", "vendor"}
    }
    check(len(selected) == 4, "Missing partition")
    return META_OFFSET + META_SIZE + sig, selected


def partition(read, base, part, used):
    @lru_cache(maxsize=12)
    def chunk(index):
        op = part.ops[index]
        check(
            len(op.dst) == 1 and op.dst[0].start == index * 512 and 0 < op.dst[0].blocks <= 512,
            "Unexpected destination extent",
        )
        raw = read(base + op.offset, op.length)
        check(sha256(raw).digest() == op.digest, "Payload operation digest")
        check(op.method in (0, 1, 8), "Delta updates are not supported")
        data = {0: bytes, 1: bz2.decompress, 8: lzma.decompress}[op.method](raw)
        check(len(data) == op.dst[0].blocks * BLOCK, "Incorrect expansion")
        used.add((part.name, index))
        return data

    def extract(off, n):
        if n == 0:
            return b""
        check(0 <= off < off + n <= part.info.size and n <= 100663296, "Outside partition")
        buf = b"".join(chunk(j) for j in range(off // CHUNK, (off + n - 1) // CHUNK + 1))
        result = buf[off % CHUNK : off % CHUNK + n]
        check(len(result) == n, "Partition short read")
        return result

    return extract


def emit(folder, name, data, digest):
    check(sha256(data).hexdigest() == digest, "Unexpected digest for " + name)
    check(Path(name).name == name, "Invalid filename")
    path = folder / name
    if path.exists():
        check(
            path.is_file()
            and path.stat().st_size == len(data)
            and sha256(path.read_bytes()).hexdigest() == digest,
            "Existing file differs, left unchanged",
        )
    else:
        with path.open("xb") as stream:
            stream.write(data)


def extract(source, folder):
    from .erofs import file_reader

    reader = read_at(source)
    plan = range_plan()
    ranges = set()

    def read(start, n):
        check((start, n) in plan, "Unexpected OTA range")
        data = reader(start, n)
        check(sha256(data).hexdigest() == plan[start, n], "Range digest differs")
        ranges.add((start, n))
        return data

    base, parts = manifest(read)
    used = set()
    fixtures = ROOT / "fixtures"
    expected = json.loads((fixtures / "firmware.json").read_text(encoding="utf-8"))
    stock = json.loads((fixtures / "o80.json").read_text(encoding="utf-8"))
    folder.mkdir(exist_ok=True, parents=True)
    for name in ("vendor_boot", "dtbo"):
        part = parts[name]
        digest = stock[name + "_sha256"]
        check(part.info.digest.hex() == digest, "Partition SHA-256 differs")
        emit(folder, name + ".img", partition(read, base, part, used)(0, part.info.size), digest)
    for name in ("vendor", "odm"):
        get = file_reader(partition(read, base, parts[name], used))
        for path, spec in expected.items():
            root, dirname, filename = path.split("/")
            if root == name:
                blob = get(dirname, filename)
                check(len(blob) == spec["bytes"], "Unexpected file size")
                emit(folder, filename, blob, spec["sha256"])
    check(ranges == plan.keys() and len(used) == 69, "Incomplete OTA replay")
    return {
        "metadata_sha256": META_SHA,
        "unique_ranges": len(ranges),
        "unique_input_bytes": sum(n for _, n in ranges),
        "operations_checked": len(used),
        "complete_partitions": 2,
        "firmware_files": len(expected),
        "whole_zip_verified": False,
        "signature_verified": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Exact local OTA ZIP or existing range cache")
    parser.add_argument("destination", type=Path, help="Local private directory")
    args = parser.parse_args()
    print(json.dumps(extract(args.source, args.destination), indent=2))
