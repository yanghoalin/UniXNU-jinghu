// SPDX-License-Identifier: MIT
// Raw ADT properties and the upstream controller lookup in a host-only registry.
#pragma once
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <vector>
#ifdef NDEBUG
#error Assertions required
#endif

using Bytes = std::vector<uint8_t>;
#include "provider_data.inc"

struct OSData {
    Bytes value;
    size_t getLength() const { return value.size(); }
    const void *getBytesNoCopy() const { return value.data(); }
};
struct IORegistryEntry {
    std::map<std::string, OSData> properties;
    unsigned refs = 0;
    OSData *getProperty(const char *key) {
        auto it = properties.find(key);
        return it == properties.end() ? nullptr : &it->second;
    }
    static IORegistryEntry *fromPath(const char *, int);
    void release() { assert(refs); --refs; }
};
constexpr int gIODTPlane = 1;
static std::map<std::string, IORegistryEntry> tree;
IORegistryEntry *IORegistryEntry::fromPath(const char *path, int plane) {
    assert(plane == gIODTPlane);
    auto it = tree.find(path);
    if (it == tree.end()) return nullptr;
    ++it->second.refs;
    return &it->second;
}
#define OSDynamicCast(type, ptr) static_cast<type *>(ptr)
#include "ufs_lookup.inc"
#undef OSDynamicCast
