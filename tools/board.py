"""Cross-check the board description against stock metadata, UEFI and live observations."""

from __future__ import annotations

import json
import re
import struct
import tomllib
from itertools import pairwise

from .sources import REPOS, ROOT
from .stock import O80, ranges
from .upstream import devicetree as dt
from .validation import one, require

ALIGN = 2 * 1024**2
UEFI = REPOS / "Mu-XringO1/Platforms/Xiaomi/jinghuPkg"


def load(path):
    return tomllib.loads(path.read_text(encoding="utf-8"))


def descriptors():
    text = (UEFI / "Library/MemoryMapLib/MemoryMapLib.c").read_text(encoding="utf-8")
    spec = r'\{"([^"]+)",\s*(0x[\da-fA-F]+)ULL,\s*(0x[\da-fA-F]+)ULL,\s*AddMem,'
    return {k: (int(a, 16), int(a, 16) + int(n, 16)) for k, a, n in re.findall(spec, text)}


def inside(inner, outer):
    return outer[0] <= inner[0] < inner[1] <= outer[1]


def overlaps(a, b):
    return max(a[0], b[0]) < min(a[1], b[1])


def check_window(window, owned, stock, ref, regions):
    names = ["UEFI FD", "UEFI Stack", "UEFI Handoff", "DXE Heap", "System RAM Main"]
    require(all(regions[a][1] == regions[b][0] for a, b in pairwise(names)), "Firmware gap/overlap")
    main = regions["System RAM Main"]
    require(
        regions[names[0]][0] == ref["bank1_start"]
        and main[1] + ref["tail_reserved_bytes"] == ref["bank1_end"],
        "Bank 1 reference drift",
    )
    require(regions["Display Reserved"][0] == 0x20000000, "UEFI display base changed")
    bank = one(b for b in stock["banks"] if b[0] == ref["bank1_start"])
    require(inside(window, bank) and inside(window, main), "Outside firmware/stock overlap")
    require(all(x % ALIGN == 0 for x in (*window, owned)), "2 MiB alignment")
    require(window[0] % (32 * 2**20) == 0, "32 MiB alignment at zero kernel bias")
    require(256 * 1024**2 <= owned <= window[1] - window[0], "Owned window size")
    for key, extents in stock["fixed_reserved"].items():
        require(not any(overlaps(window, s) for s in extents), f"Reserved overlap: {key}")
    for key, span in regions.items():
        if key != "System RAM Main":
            require(not overlaps(window, span), f"Firmware overlap: {key}")
    logo = one(stock["fixed_reserved"]["rsv_mem_dpu_logo@20000000"])
    require(inside(logo, regions["Display Reserved"]), "Display reservation mismatch")
    limits = stock["dynamic_limits"]
    require(set(limits) == set(stock["dynamic_reserved"]), "Incomplete dynamic ranges")
    possible = [name for name, v in limits.items() if overlaps(window, v["allowed"])]
    return {
        "start": hex(window[0]),
        "end_exclusive": hex(window[1]),
        "owned_mib": owned // 2**20,
        "dynamic_allowed_to_overlap": possible,
        "possible_total_mib": sum(limits[name]["bytes"] for name in possible) // 2**20,
        "static_bank_mib": (bank[1] - bank[0]) // 2**20,
        "uefi_bank_mib": (ref["bank1_end"] - ref["bank1_start"]) // 2**20,
        "fixed_checked": len(stock["fixed_reserved"]),
        "dynamic_unverified": len(stock["dynamic_reserved"]),
    }


def compare_template(stock, target):
    template = load(REPOS / "UniXNU-violin/board.toml")["payload"]
    lo, hi = descriptors()["System RAM Main"]
    main = hi - lo
    template_bytes = {
        "dram": int(template["dram_size"], 0),
        "owned": int(template["adt"]["owned_memory_size"], 0),
    }
    excess = {key: n - main for key, n in template_bytes.items()}
    require(all(extra > 0 for extra in excess.values()), "7S Pro comparison changed")
    static_mib = sum(hi - lo for lo, hi in stock["banks"]) // 2**20
    require(static_mib == 8192 and target["device"]["ram_gib"] == 12, "RAM reference changed")
    return {
        "main_bytes": main,
        "main_start": hex(lo),
        "main_end_exclusive": hex(hi),
        "static_all_banks_mib": static_mib,
        "nominal_ram_gib": target["device"]["ram_gib"],
        "android_memtotal_kib": target["observed"]["memtotal_kib"],
        "violin_excess_bytes": excess,
        "runtime_map_verified": False,
    }


def check_tree(root, stock, target, board):
    nodes = list(root.walk())

    def named(name):
        return one(n for n in nodes if n.name == name)

    require(
        root.strings("model") == [stock["model"]]
        and root.strings("compatible")[0] == stock["compatible"] == O80,
        "Wrong board",
    )
    require(target["firmware"]["build"] == stock["build"], "Firmware version mismatch")
    require(
        stock["gpio_lines"] == {"cs": "GPIO_080", "irq": "GPIO_076", "reset": "GPIO_074"},
        "O80 pin mismatch",
    )
    require(
        len(stock["panels"]) == 4 and all(mode == "dsi_cmd_mode" for _, mode in stock["panels"]),
        "O80 panel mode",
    )
    require(
        [c.cells("reg") for c in named("cpus").children if c.enabled()] == stock["cpu_ids"],
        "MPIDR mismatch",
    )
    require(named("psci").strings("method") == [stock["psci"]], "PSCI")
    intc = named("interrupt-controller@ebc00000")
    require(
        ranges(intc) == stock["gic"] and intc.cells("redistributor-stride") == stock["stride"], "GICv3"
    )
    irq = named("timer").cells("interrupts")
    # Strip legacy PPI CPU-mask bits in the stock three-cell specifiers.
    require(
        irq == [n & 15 if i % 3 == 2 else n for i, n in enumerate(stock["timer_interrupts"])],
        "PPI lines",
    )
    ufs = named("ufshc@e1a40000")
    require(not ufs.enabled() and ranges(ufs) == stock["ufs"], "UFS must match and remain offline")
    spi = named("spi@e1507000")
    touch = named("touchscreen@0")
    require(touch.parent is spi and not spi.enabled() and not touch.enabled(), "SPI offline")
    require(ranges(spi) == stock["spi"] and spi.cells("interrupts") == stock["spi_irq"], "SPI bus")
    require(touch.scalar("spi-max-frequency") == stock["clock_max"], "SPI frequency")
    for key, val in stock["touch"].items():
        require(touch.scalar("goodix," + key) == val, "Touch " + key)
    raw = [stock["touch"]["panel-max-" + a] for a in "xy"]
    obs = target["observed"]
    require(
        [v + 1 for v in obs["touch_max"]] == raw
        and [v * stock["touch"]["support-super-resolution"] for v in obs["display_px"]] == raw,
        "Input and Android screen coordinates disagree",
    )
    require(
        [n.name for n in nodes if n.enabled() and "unixnu,adt-name" in n.properties] == [intc.name],
        "Unexpected enabled hardware",
    )
    window = one(
        ranges(one(n for n in nodes if n.strings("device_type") == ["memory"] and n.enabled()))
    )
    payload = board["payload"]
    require(int(payload["dram_size"], 0) == window[1] - window[0], "FDT memory size")
    return check_window(
        window, int(payload["adt"]["owned_memory_size"], 0), stock, target["reference"], descriptors()
    )


def decode_adt(raw):
    """Strict little-endian decoder independent of the UniXNU serializer."""
    pos = 0
    nodes = {}

    def take(n):
        nonlocal pos
        require(n >= 0 and pos + n <= len(raw), "Truncated ADT")
        pos += n
        return raw[pos - n : pos]

    def visit(parent, depth):
        require(depth < 32, "ADT depth")
        count, children = struct.unpack("<II", take(8))
        values = {}
        for _ in range(count):
            key, n = struct.unpack("<32sI", take(36))
            key = key.split(b"\0", 1)[0].decode("ascii")
            require(key and key not in values, "Invalid/duplicate ADT key")
            values[key] = take(n)
            require(not any(take((-n) % 4)), "Invalid ADT padding")
        require("name" in values and values["name"].endswith(b"\0"), "Missing ADT name")
        name = values["name"].rstrip(b"\0").decode("ascii")
        require(name and "/" not in name, "Invalid ADT name")
        path = parent + "/" + name
        require(path not in nodes, "Duplicate ADT node")
        nodes[path] = values
        for _ in range(children):
            visit(path, depth + 1)

    visit("", 0)
    require(pos == len(raw), "Trailing ADT bytes")
    return nodes


def validate_adt(raw, stock, memory):
    nodes = decode_adt(raw)

    def node(key):
        return nodes["/device-tree/" + key]

    def num(blob, width=8):
        require(len(blob) == width, "Incorrect ADT cell width")
        return int.from_bytes(blob, "little")

    chosen = node("chosen")
    low = num(chosen["dram-base"])
    require(
        (low, low + num(chosen["dram-size"]))
        == (int(memory["start"], 16), int(memory["end_exclusive"], 16)),
        "ADT RAM",
    )
    require(num(chosen["darwinboot-memory-size"]) == memory["owned_mib"] * 2**20, "ADT owned window")
    require(node("psci")["method"] == b"smc\0", "ADT PSCI method")
    affinities = [(hi << 32) + lo for hi, lo in stock["cpu_ids"]]
    require(len(affinities) == 10 and len(set(affinities)) == 10, "CPU count")
    require(sum(p.startswith("/device-tree/cpus/") for p in nodes) == len(affinities), "ADT CPU count")
    for i, mpidr in enumerate(affinities):
        core = node(f"cpus/cpu{i}")
        require(
            num(core["reg"], 4) == mpidr and num(core["timebase-frequency"], 4) == 38400000, "ADT CPU"
        )
        require("cluster-type" not in core, "Unexpected cluster assignments")
        require(core["state"] == (b"running\0" if i == 0 else b"waiting\0"), "Boot CPU")
    require(
        [p for p in nodes if p.startswith("/device-tree/arm-io/")] == ["/device-tree/arm-io/intc"],
        "Unexpected ADT hardware",
    )
    origin, base, size = struct.unpack("<QQQ", node("arm-io")["ranges"])
    gic = node("arm-io/intc")
    regs = [
        [base + off - origin, base + off - origin + n]
        for off, n in struct.iter_unpack("<QQ", gic["reg"])
    ]
    require(
        regs == stock["gic"] and all(inside(r, [base, base + size]) for r in regs),
        "ADT interrupt ranges",
    )
    stride = num(gic["redistributor-stride"])
    require(stride == 0x40000 and regs[1][1] - regs[1][0] == len(affinities) * stride, "GICR span")
    return {
        "adt_bytes": len(raw),
        "adt_nodes": len(nodes),
        "cpu_count": len(affinities),
        "gicr_stride": hex(stride),
        "active_io": ["intc"],
    }


def verify_files(fdt, board):
    stock = json.loads((ROOT / "fixtures/o80.json").read_text(encoding="utf-8"))
    target = load(ROOT / "target.toml")
    memory = check_tree(dt.read_fdt(fdt.read_bytes()), stock, target, board)
    require(
        len(memory["dynamic_allowed_to_overlap"]) == 6 and memory["possible_total_mib"] == 656,
        "Unexpected O80 allocation constraints",
    )
    # Only a synthetic test identity. Do not save the ADT or its random seed.
    sidecar = dt.generate(fdt, board, unique_chip_id="1")
    return {
        "memory": memory,
        "comparison": compare_template(stock, target),
        **validate_adt(sidecar, stock, memory),
    }
