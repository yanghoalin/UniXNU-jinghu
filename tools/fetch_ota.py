"""Explicit, optional network step. Request only 70 pinned byte ranges of the Xiaomi update."""

from hashlib import sha256
from http.client import HTTPException, HTTPSConnection

from .ota import LENGTH, check, emit, range_plan
from .sources import ASSETS

SERVERS = ("cdnorg.d.miui.com", "bn.d.miui.com")
PATH = "/OS4.0.6.0.XOXCNXM/jinghu-ota_full-OS4.0.6.0.XOXCNXM-user-17.0-edf6d4521a.zip"


def verified_slice(reply, offset, size, digest):
    end = offset + size - 1
    check(reply.status == 206, "Expected partial content")
    check(reply.getheader("Content-Range") == f"bytes {offset}-{end}/{LENGTH}", "Unmatched byte range")
    check(reply.getheader("Content-Encoding", "identity") == "identity", "Unexpected transfer encoding")
    data = reply.read(size + 1)
    check(len(data) == size and sha256(data).hexdigest() == digest, "Unexpected OTA bytes")
    return data


def download(offset, size, digest):
    reason = None
    for host in SERVERS:
        link = HTTPSConnection(host, timeout=35)
        try:
            request = {"Range": f"bytes={offset}-{offset + size - 1}", "Accept-Encoding": "identity"}
            link.request("GET", PATH, headers=request)
            with link.getresponse() as response:
                return verified_slice(response, offset, size, digest)
        except (OSError, HTTPException, ValueError) as exc:
            reason = exc
        finally:
            link.close()
    raise RuntimeError(
        f"No verified range at {offset}. Retry later or use the local update ZIP."
    ) from reason


def prepare(folder, fetch):
    plan = range_plan()
    folder.mkdir(parents=True, exist_ok=True)
    saved = 0
    for (offset, size), digest in plan.items():
        path = folder / f"{offset}_{size}"
        if path.exists():
            check(
                path.is_file()
                and path.stat().st_size == size
                and sha256(path.read_bytes()).hexdigest() == digest,
                f"Existing range differs, left unchanged: {path.name}",
            )
            continue
        data = fetch(offset, size, digest)
        check(len(data) == size, "Wrong range length")
        emit(folder, path.name, data, digest)
        saved += size
    return saved


if __name__ == "__main__":
    amount = prepare(ASSETS / "ota/cache", download)
    print(f"70 verified ranges. Downloaded {amount} bytes. No full ZIP or signature verification.")
