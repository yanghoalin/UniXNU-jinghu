"""Find live initializer slot owners in an Apple linker map. No pointer decoding."""

import re

from .validation import require

MEMBERS = {"IOBlockStorageDevice.o": "parent", "XringUfsBlock.o": "child"}
OBJECT = re.compile(r"^\[\s*(\d+)\]\s+(.+)$", re.ASCII)
LIVE = re.compile(r"^(0x[\da-f]+)\s+(0x[\da-f]+)\s+\[\s*(\d+)\]\s+", re.IGNORECASE | re.ASCII)


def map_rows(lines, archive):
    """Read just the two tables. Column headings such as '# Address ...' keep the current table."""
    objects = {}
    member = re.compile(r"(?:^|/)" + re.escape(archive) + r"(?:\[\d+\])?\(([^()/]+)\)$", re.ASCII)
    section = ""
    for raw in lines:
        line = raw.strip(" \t\r\n")
        if line.startswith("#"):
            if line.endswith(":"):
                section = line
            continue
        if section == "# Object files:":
            match = OBJECT.fullmatch(line)
            if not match:
                continue
            number, path = match.groups()
            index = int(number)
            require(index not in objects, "Duplicate linker object index")
            obj = member.search(path)
            objects[index] = MEMBERS.get(obj[1]) if obj else None
        elif section == "# Symbols:":
            match = LIVE.match(line)
            if match:
                start, size, number = match.groups()
                yield int(start, 16), int(size, 16), objects.get(int(number))


def owners(lines, archive, tables):
    """Compare the map's live, eight-byte symbols with the actual Mach-O sections."""
    slots = {}
    hits = {"parent": [], "child": []}
    for table in tables:
        address = int(table["address"], 16)
        for slot in range(table["slots"]):
            at = address + 8 * slot
            require(at not in slots, "Overlapping initializer sections")
            slots[at] = (address, table["segment"], slot)
    covered = set()
    live = 0
    identified = set()
    for at, size, role in map_rows(lines, archive):
        live += 1
        if role:
            identified.add(role)
        if at not in slots or size != 8:
            continue
        require(at not in covered, "Ambiguous initializer slot")
        covered.add(at)
        if role:
            table, segment, slot = slots[at]
            hits[role].append({"table": hex(table), "segment": segment, "slot": slot})
    order = None
    parent, child = hits["parent"], hits["child"]
    if len(parent) == len(child) == 1 and parent[0]["table"] == child[0]["table"]:
        order = parent[0]["slot"] < child[0]["slot"]
    return {
        "identified_objects": len(identified),
        "live_records": live,
        "total_slots": len(slots),
        "mapped_slots": len(covered),
        "owners": hits,
        "same_table_parent_object_first": order,
        "runtime_order_observed": False,
    }


def inspect_map(archive, tables):
    # Linker symbol descriptions can contain literal non-UTF-8 data. Preserve
    # each byte, including in filenames, so a bad name cannot become a match.
    with archive.with_suffix(".map").open(
        encoding="ascii", errors="surrogateescape", newline="\n"
    ) as stream:
        result = owners(stream, archive.name, tables)
    require(result["live_records"] > 0, "No live rows in linker map")
    return result
