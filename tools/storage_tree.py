"""Compare the offline O80 tree with one temporary UFS-only change. No payload output."""

import json
from struct import iter_unpack, unpack

from .board import decode_adt, inside, load
from .host import execute
from .sources import ROOT, SOC
from .upstream import devicetree
from .validation import require

BUS = "/device-tree/arm-io"
CONTROLLER = BUS + "/ufshc"
IRQ = BUS + "/intc"


def generate(folder, include_ufs):
    # Only the host serializer sees this override. Keep the source tree unchanged.
    extra = '\n&ufs { status = "okay"; };\n' if include_ufs else ""
    src = folder / ("probe.dts" if include_ufs else "offline.dts")
    original = (ROOT / "dts/jinghu.dts").read_text(encoding="utf8")
    src.write_text(original + extra, encoding="utf8")
    blob = src.with_suffix(".dtb")
    execute(["dtc", "-I", "dts", "-O", "dtb", "-i", SOC / "dts", "-o", blob, src])
    profile = load(ROOT / "board.toml")
    return decode_adt(devicetree.generate(blob, profile, unique_chip_id="1"))


def physical(nodes, path):
    origin, base, size = unpack("<QQQ", nodes[BUS]["ranges"])
    require(base + size <= 1 << 64, "Address overflow")
    regions = []
    for offset, count in iter_unpack("<QQ", nodes[path]["reg"]):
        start = base + offset - origin
        region = [start, start + count]
        require(count and inside(region, [base, base + size]), "Register range outside bus")
        regions.append(region)
    return regions


def prepare(folder):
    offline, probe = (generate(folder, present) for present in (False, True))
    stock = json.loads((ROOT / "fixtures/o80.json").read_text(encoding="utf8"))
    for tree, expected in ((offline, {IRQ}), (probe, {IRQ, CONTROLLER})):
        require({key for key in tree if key.startswith(BUS + "/")} == expected, "Unexpected ADT child")
        require(physical(tree, IRQ) == stock["gic"], "GIC moved when adding UFS")
    require(physical(probe, CONTROLLER) == stock["ufs"], "UFS ranges do not match O80")
    values = {
        "offline_bus": offline[BUS]["ranges"],
        "probe_bus": probe[BUS]["ranges"],
        "registers": probe[CONTROLLER]["reg"],
        "compatible": probe[CONTROLLER]["compatible"],
    }
    start, end = stock["ufs"][0]
    lines = [f"constexpr uint64_t expected_base = {start}, expected_size = {end - start};"]
    for name, raw in values.items():
        lines.append("const Bytes " + name + " = {" + ",".join(map(str, raw)) + "};")
    (folder / "provider_data.inc").write_text("\n".join(lines) + "\n", encoding="ascii")
    # The set above is closed and validated before any names enter a compiler.
    children = []
    for label, nodes in (("offline", offline), ("probe", probe)):
        names = [json.dumps(path.split("/")[-1]) for path in nodes if path.startswith(BUS + "/")]
        children.append(f"const char *const {label}_children[] = {{" + ",".join(names) + "};")
    (folder / "platform_data.inc").write_text("\n".join(children) + "\n", encoding="ascii")
    return {
        "offline_has_ufs": False,
        "gic_unchanged": True,
        "ufs_ranges_checked": len(stock["ufs"]),
        "synthetic_bus_bases": [hex(unpack("<QQQ", t[BUS]["ranges"])[1]) for t in (offline, probe)],
    }
