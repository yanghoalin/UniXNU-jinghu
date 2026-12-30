"""Find live initializer slot owners in an Apple linker map. No pointer decoding."""

import re

from .validation import require

MEMBERS = {"IOBlockStorageDevice.o": "parent", "XringUfsBlock.o": "child"}
OBJECT = re.compile(r"^\[\s*(\d+)\]\s+(.+)$")
LIVE = re.compile(r"^(0x[\da-f]+)\s+(0x[\da-f]+)\s+\[\s*(\d+)\]\s+", re.IGNORECASE)


def owners(lines, archive, tables):
    """Compare the map's live, eight-byte symbols with the actual Mach-O sections."""
    objects = {}
    slots = {}
    hits = {"parent": [], "child": []}
    for table in tables:
        address = int(table["address"], 16)
        for slot in range(table["slots"]):
            at = address + 8 * slot
            require(at not in slots, "Overlapping initializer sections")
            slots[at] = (address, table["segment"], slot)
    active = False
    covered = set()
    for line in lines:
        line = line.strip()
        if line.startswith("#"):
            active = line == "# Symbols:"
            continue
        if not active:
            match = OBJECT.match(line)
            if match:
                number, path = match.groups()
                for name, role in MEMBERS.items():
                    if re.search(
                        r"(?:^|/)" + re.escape(archive) + r"(?:\[\d+\])?\(" + re.escape(name) + r"\)$",
                        path,
                    ):
                        require(number not in objects, "Duplicate linker object index")
                        objects[number] = role
            continue
        match = LIVE.match(line)
        if not match:
            continue
        start, size, number = match.groups()
        at = int(start, 16)
        if at not in slots or int(size, 16) != 8:
            continue
        require(at not in covered, "Ambiguous initializer slot")
        covered.add(at)
        if number in objects:
            table, segment, slot = slots[at]
            hits[objects[number]].append({"table": hex(table), "segment": segment, "slot": slot})
    order = None
    parent, child = hits["parent"], hits["child"]
    if len(parent) == len(child) == 1 and parent[0]["table"] == child[0]["table"]:
        order = parent[0]["slot"] < child[0]["slot"]
    return {
        "identified_objects": len(objects),
        "mapped_slots": len(covered),
        "owners": hits,
        "same_table_parent_object_first": order,
        "runtime_order_observed": False,
    }


def inspect_map(archive, tables):
    with archive.with_suffix(".map").open(encoding="utf8") as stream:
        return owners(stream, archive.name, tables)
