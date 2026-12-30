"""Export deterministic synthetic DTS vectors for independent O80 implementations."""

import argparse
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from . import peer_inputs, peer_ram, ram, sources
from .validation import require


def inputs():
    files, expected = {}, {}
    for name, tree, sku, status, mu_end, prefix, high in peer_ram.cases():
        require(name not in expected, f"Duplicate fixture {name}")
        raw = tree.encode("ascii")
        files[f"dts/{name}.dts"] = raw
        expected[name] = {
            "dts_sha256": sha256(raw).hexdigest(),
            "sku_gib": sku,
            "mu": hex(mu_end),
            "local_fixed_prefix": hex(prefix) if prefix else None,
            "peer": status,
            "peer_4k": hex(prefix) if status == "ok" else None,
            "peer_16k": hex(prefix & ~0x3FFF) if status == "ok" else None,
            "high_excluded": hex(high * ram.GIB) if status == "ok" else None,
        }
    return files, expected


def archive():
    files, expected = inputs()
    manifest = {
        "format": "jinghu-ram-v1",
        "synthetic_only": True,
        "endpoints": "exclusive byte addresses, high_excluded is a byte count",
        "source": "https://github.com/yanghoalin/UniXNU-jinghu",
        "references": {
            "mu": sources.pins()["Mu-XringO1"],
            "peer": peer_inputs.PINS[peer_inputs.ULTRA],
        },
        "expected": expected,
    }
    files["manifest.json"] = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("ascii")
    files["LICENSE"] = (sources.ROOT / "LICENSE").read_text(encoding="utf8").encode("utf8")
    buffer = BytesIO()
    with ZipFile(buffer, "w") as bundle:
        for path, raw in sorted(files.items()):
            entry = ZipInfo(path, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, raw)
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="New archive path")
    data = archive()
    with parser.parse_args().out.open("xb") as stream:
        stream.write(data)
    print(f"jinghu-ram-v1 sha256={sha256(data).hexdigest()}")


if __name__ == "__main__":
    main()
