"""Read-only inspection of plain constructor table entries in our unstripped kernel."""

from struct import iter_unpack, unpack_from

from .macho_symbols import section_addresses
from .validation import require

PARENT = "__GLOBAL__sub_I_IOBlockStorageDevice.cpp"
CHILD = "__GLOBAL__sub_I_XringUfsBlock.cpp"


def initializer_tables(data, pos, sections):
    """Caller has already bounded this LC_SEGMENT_64 and all its section headers."""
    segment, address, _, start, length = unpack_from("<16s4Q", data, pos + 8)
    for index in range(sections):
        item = pos + 72 + 80 * index
        name, owner, vm, size, offset = unpack_from("<16s16sQQI", data, item)
        if name.rstrip(b"\0") != b"__mod_init_func":
            continue
        require(owner == segment and size % 8 == 0 and offset % 8 == 0, "Initializer table alignment")
        require(start <= offset and offset + size <= start + length <= len(data), "Initializer bounds")
        require(vm - address == offset - start, "Initializer mapping")
        yield {
            "segment": segment.rstrip(b"\0").decode("ascii"),
            "offset": offset,
            "slots": size // 8,
            "address": hex(vm),
        }


def compare_order(data, tables, symbols):
    hits = {"parent": [], "child": []}
    for table in tables:
        start = table["offset"]
        end = start + table["slots"] * 8
        require(0 <= start <= end <= len(data), "Table extent")
        for index, (value,) in enumerate(iter_unpack("<Q", memoryview(data)[start:end])):
            for label, name in (("parent", PARENT), ("child", CHILD)):
                if value and value == symbols.get(name):
                    hits[label].append((start, index))
    parent, child = hits["parent"], hits["child"]
    order = None
    if len(parent) == len(child) == 1 and parent[0][0] == child[0][0] and parent[0] != child[0]:
        order = parent[0][1] < child[0][1]
    return {
        "same_table_parent_first": order,
        "parent_slots": [slot for _, slot in parent],
        "child_slots": [slot for _, slot in child],
        "ctor_symbols_found": len(symbols),
        "runtime_order_observed": False,
    }


def inspect_order(data, tables):
    return compare_order(data, tables, section_addresses(data, (PARENT, CHILD)))
