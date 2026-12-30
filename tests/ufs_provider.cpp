// SPDX-License-Identifier: MIT
#include "ufs_registry.h"

static void lookup(bool expected) {
    uint64_t address = UINT64_MAX, length = UINT64_MAX;
    assert(lookupUfshcCtrlRegion(&address, &length) == expected);
    assert(address == (expected ? expected_base : UINT64_MAX));
    assert(length == (expected ? expected_size : UINT64_MAX));
    for (const auto &entry : tree) assert(entry.second.refs == 0);
}

static Bytes overwrite(Bytes bytes, size_t offset, uint64_t value) {
    assert(offset + sizeof(value) <= bytes.size());
    memcpy(bytes.data() + offset, &value, sizeof(value));
    return bytes;
}

int main() {
    const char *bus = "/arm-io", *controller = "/arm-io/ufshc";
    tree[bus].properties["ranges"] = {offline_bus};
    lookup(false);
    tree[bus].properties["ranges"] = {probe_bus};
    auto &props = tree[controller].properties;
    props["reg"] = {registers};
    props["compatible"] = {compatible};
    lookup(true);
    props.erase("reg");
    lookup(false);
    for (const auto &bad : {Bytes(15), overwrite(registers, 8, 0x3ff),
                            overwrite(registers, 0, UINT64_MAX),
                            overwrite(registers, 8, UINT64_MAX)}) {
        props["reg"] = {bad};
        lookup(false);
    }
    props["reg"] = {registers};
    props["compatible"].value.pop_back();
    lookup(false);
    props["compatible"] = {compatible};
    props["compatible"].value[0] ^= 1;
    lookup(false);
    props["compatible"] = {compatible};
    tree[bus].properties["ranges"].value.pop_back();
    lookup(false);
    tree.erase(bus);
    lookup(false);
    puts("PASS UFS lookup: offline absent, probe accepted, malformed properties rejected, references balanced");
}
