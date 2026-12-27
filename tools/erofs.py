"""Bounded reader for the exact EROFS layouts used by the pinned Xiaomi release."""

from struct import unpack_from

BLOCK = 4096


def need(valid):
    if not valid:
        raise ValueError("Unsupported EROFS layout or invalid extent")


def compact_heads(read, size, inline):
    """Decode compact 4- and 2-byte indexes for 4 KiB logical clusters."""
    header = (inline + 7) // 8 * 8
    need(read(header, 8) == bytes.fromhex("0000000001000000"))
    pos = header + 8
    n = (size + BLOCK - 1) // BLOCK
    front = (-pos % 32) // 4
    middle = max(0, (n - front) // 16) * 16
    count = 0
    while count < n:
        group = 16 if front <= count < front + middle else 2
        length, width = (32, 14) if group == 16 else (8, 16)
        raw = read(pos, length)
        bits = int.from_bytes(raw[:-4], "little")
        base = int.from_bytes(raw[-4:], "little")
        for i in range(min(n - count, group)):
            record = bits >> (i * width)
            kind = (record >> 12) & 3
            if kind == 2:
                continue
            need(kind in (0, 1))
            start = (count + i) * BLOCK + (record & 4095)
            if start >= size:
                continue
            cursor = i - 1
            offset = 1
            while cursor >= 0:
                prev = bits >> (cursor * width)
                if (prev >> 12) & 3 == 2:
                    cursor -= prev & 4095
                if cursor >= 0:
                    offset += 1
                cursor -= 1
            yield start, base + offset, kind
        pos += length
        count += group


def compact(read, size, blocks, inline):
    import lz4.block

    heads = list(compact_heads(read, size, inline))
    need(bool(heads) and len(heads) == blocks and heads[0][0] == 0)
    out = bytearray()
    for (start, block, kind), end in zip(heads, [h[0] for h in heads[1:]] + [size], strict=True):
        need(start == len(out) and 0 < end - start <= size <= 2 * 1024**2)
        raw = read(block * BLOCK, BLOCK)
        if kind == 1:
            data = lz4.block.decompress(raw.lstrip(b"\0"), uncompressed_size=end - start)
        else:
            data = raw[: end - start]
        need(len(data) == end - start)
        out.extend(data)
    return bytes(out)


def directory(raw):
    files = {}
    for start in range(0, len(raw), BLOCK):
        buf = raw[start : start + BLOCK]
        end = unpack_from("<H", buf, 8)[0]
        need(12 <= end <= len(buf) and end % 12 == 0)
        for cur in range(0, end, 12):
            child, lo = unpack_from("<QH", buf, cur)
            hi = unpack_from("<H", buf, cur + 20)[0] if cur + 12 < end else len(buf)
            need(end <= lo < hi <= len(buf))
            name = buf[lo:hi].split(b"\0", 1)[0].decode("utf-8")
            need(name and name not in files)
            files[name] = child
    return files


def file_reader(read):
    sb = read(1024, 128)
    need(sb[:4] == bytes.fromhex("e2e1f5e0") and sb[12] == 12)
    root = unpack_from("<H", sb, 14)[0]
    meta = unpack_from("<I", sb, 40)[0] * BLOCK

    def data(nid, expected):
        offset = meta + 32 * nid
        raw = read(offset, 64)
        fmt, xattr, mode = unpack_from("<HHH", raw)
        need(mode & 0xF000 == expected)
        size = unpack_from("<Q" if fmt & 1 else "<I", raw, 8)[0]
        need(0 < size <= 2 * 1024**2)
        block = unpack_from("<I", raw, 16)[0]
        inline = offset + (64 if fmt & 1 else 32) + (8 + 4 * xattr if xattr else 0)
        layout = (fmt >> 1) & 7
        if layout == 3:
            return compact(read, size, block, inline)
        need(layout in (0, 2))
        tail = size % BLOCK if layout == 2 else 0
        return read(block * BLOCK, size - tail) + read(inline, tail)

    def fetch(dirname, name):
        child = directory(data(root, 0x4000))[dirname]
        nid = directory(data(child, 0x4000))[name]
        return data(nid, 0x8000)

    return fetch
