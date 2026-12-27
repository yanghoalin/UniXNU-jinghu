"""Read-only audit of the stock O80 device tree. Never guesses by overlay index."""

from __future__ import annotations

import ctypes
import json
import struct
import sys
from hashlib import sha256
from pathlib import Path

from .sources import ROOT
from .upstream import read_fdt, registers
from .validation import one, require

VENDOR_SHA = "da15c63ce628daa8a1124c66cca5db0247e052ed79d67e5b2b62ee20c005dcb8"
DTBO_SHA = "c551bbd26b26d1108dec9ca08f22f386774eb92fab8a325f19498500a5beda1f"
O80 = "XiaoMi,Xring_o1-o80-pad"


def base_tree(image):
    require(image[:8] == b"VNDRBOOT", "Vendor boot header")
    version, page = struct.unpack_from("<II", image, 8)
    require((version, page) == (4, 4096), "Unexpected vendor header version/page")
    ramdisk = struct.unpack_from("<I", image, 24)[0]
    header, size = struct.unpack_from("<II", image, 2096)
    offset = sum((n + page - 1) // page * page for n in (header, ramdisk))
    require(header == 2128 and offset + size <= len(image), "Invalid vendor_boot offsets")
    raw = image[offset : offset + size]
    require(struct.unpack_from(">2I", raw) == (0xD00DFEED, size), "Expected one base FDT")
    return raw


def overlays(data):
    magic, total, hsize, esize, count, off, _, version = struct.unpack_from(">8I", data)
    require((magic, hsize, esize, version) == (0xD7B7AB1E, 32, 32, 0), "Unexpected DTBO header")
    require(hsize <= off and off + count * esize <= total <= len(data), "Invalid overlay index")
    for index in range(count):
        size, pos, ident = struct.unpack_from(">3I", data, off + index * esize)
        require(
            pos >= off + count * esize and size >= 40 and pos + size <= total, "Invalid DTBO extent"
        )
        raw = data[pos : pos + size]
        require(struct.unpack_from(">2I", raw) == (0xD00DFEED, size), "Invalid DTBO tree")
        yield index, ident, raw


def merge(lib, base, overlay):
    f = ctypes.CDLL(str(lib))
    f.fdt_open_into.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    f.fdt_overlay_apply.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    f.fdt_pack.argtypes = [ctypes.c_void_p]
    space = ctypes.create_string_buffer(4 * 1024**2)
    src = ctypes.create_string_buffer(base)
    delta = ctypes.create_string_buffer(overlay)
    for fn, args in [
        (f.fdt_open_into, (src, space, len(space))),
        (f.fdt_overlay_apply, (space, delta)),
        (f.fdt_pack, (space,)),
    ]:
        rc = fn(*args)
        require(rc == 0, f"{fn.__name__} error {rc}")
    return space[: int.from_bytes(space[4:8], "big")]


def ranges(node):
    return [[a, a + n] for a, n in registers(node)]


def dynamic_limits(node):
    cells = node.cells("alloc-ranges")
    require(len(cells) == 4, "Unexpected dynamic allocation range")

    def pair(values):
        return values[0] << 32 | values[1]

    start = pair(cells[:2])
    return {
        "allowed": [start, start + pair(cells[2:])],
        "bytes": pair(node.cells("size")),
        "alignment": pair(node.cells("alignment")) if "alignment" in node.properties else None,
    }


def facts(root):
    nodes = list(root.walk())

    def named(name):
        return one(n for n in nodes if n.name.lower() == name)

    def compatible(key):
        return one(n for n in nodes if key in n.strings("compatible") and n.enabled())

    cpus = named("cpus")
    gic = compatible("arm,gic-v3")
    touch = one(n for n in nodes if "goodix,firmware-name" in n.properties and n.enabled())
    spi = touch.parent
    gpio = one(n for n in nodes if n.cells("phandle") == touch.cells("goodix,irq-gpio")[:1])
    cs = spi.cells("cs-gpios")
    reset = touch.cells("goodix,reset-gpio")
    require(cs[0] == reset[0] == gpio.scalar("phandle"), "Pins are on different controllers")
    reserved = named("reserved-memory").children
    return {
        "model": root.strings("model")[0],
        "compatible": root.strings("compatible")[0],
        "cpu_ids": [
            n.cells("reg") for n in cpus.children if n.strings("device_type") == ["cpu"] and n.enabled()
        ],
        "psci": named("psci").strings("method")[0],
        "timer_interrupts": compatible("arm,armv8-timer").cells("interrupts"),
        "gic": ranges(gic),
        "stride": gic.cells("redistributor-stride"),
        "banks": ranges(named("memory@0")),
        "fixed_reserved": {
            n.name: ranges(n) for n in reserved if n.enabled() and "reg" in n.properties
        },
        "dynamic_reserved": [n.name for n in reserved if n.enabled() and "size" in n.properties],
        "dynamic_limits": {
            n.name: dynamic_limits(n) for n in reserved if n.enabled() and "size" in n.properties
        },
        "disabled_borders": [
            n.name for n in reserved if not n.enabled() and n.name.startswith("border_prot")
        ],
        "ufs": ranges(compatible("xring,ufs")),
        "spi": ranges(spi),
        "spi_irq": spi.cells("interrupts"),
        "clock_max": touch.scalar("spi-max-frequency"),
        "gpio_bank": gpio.cells("xring,reg"),
        "gpio_lines": {
            k: gpio.strings("gpio-line-names")[i]
            for k, i in (("cs", cs[1]), ("irq", touch.cells("goodix,irq-gpio")[1]), ("reset", reset[1]))
        },
        "touch": {
            k: touch.scalar("goodix," + k)
            for k in [
                "panel-max-x",
                "panel-max-y",
                "panel-max-p",
                "panel-max-w",
                "support-super-resolution",
            ]
        },
        "panels": [
            [n.strings("dsi-panel-name")[0], n.strings("dsi-panel-type")[0]]
            for n in nodes
            if "o80" in " ".join(n.strings("dsi-panel-name"))
            and "fpga" not in n.name.lower()
            and "fpga" not in n.strings("dsi-panel-name")[0].lower()
        ],
    }


def collect(folder, lib, merged_output=None):
    image = (folder / "vendor_boot.img").read_bytes()
    table = (folder / "dtbo.img").read_bytes()
    require(
        sha256(image).hexdigest() == VENDOR_SHA and sha256(table).hexdigest() == DTBO_SHA,
        "Only the recorded OS4.0.6.0 O80 build is accepted",
    )
    base = base_tree(image)
    entries = list(overlays(table))
    index, ident, raw = one(e for e in entries if O80.encode() + b"\0" in e[2])
    merged = merge(lib, base, raw)
    root = read_fdt(merged)
    require(root.strings("compatible") == [O80], "Wrong overlay")
    if merged_output is not None:
        merged_output.write_bytes(merged)
    return {
        "build": "OS4.0.6.0.XOXCNXM",
        "vendor_boot_sha256": VENDOR_SHA,
        "dtbo_sha256": DTBO_SHA,
        "base_sha256": sha256(base).hexdigest(),
        "overlay_sha256": sha256(raw).hexdigest(),
        "overlay_id": hex(ident),
        "overlay_index": index,
        "overlay_count": len(entries),
        **facts(root),
    }


if __name__ == "__main__":
    report = collect(Path(sys.argv[1]), Path(sys.argv[2]).resolve())
    ref = json.loads((ROOT / "fixtures/o80.json").read_text(encoding="utf-8"))
    require(report == ref, "Stock results changed")
    print("O80 reference matches the two OTA images.")
