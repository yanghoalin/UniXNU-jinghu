// SPDX-License-Identifier: MIT
// Minimal in-memory services for ArmDTPlatform::createDeviceNubs. The two
// child lists come from the real O80 ADT serializer, not a second board file.
#pragma once
#include <cassert>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
#include "platform_data.inc"
#ifdef NDEBUG
#error Assertions required
#endif

struct Ref {
    int holds = 0;
    void retain() { ++holds; }
    void release() { assert(holds > 0); --holds; }
};

struct IORegistryEntry;
struct OSIterator : Ref {
    std::vector<IORegistryEntry *> entries;
    size_t position = 0;
    IORegistryEntry *getNextObject() {
        return position == entries.size() ? nullptr : entries[position++];
    }
};
constexpr int gIODTPlane = 1;
struct IORegistryEntry : Ref {
    std::string name;
    OSIterator *children = nullptr;
    OSIterator *getChildIterator(int plane) {
        assert(plane == gIODTPlane);
        if (children) children->retain();
        return children;
    }
};

enum class Publish { offline, probe, no_bus, no_iterator, no_nub, attach_error };
struct ArmDTPlatform;
struct IOService : IORegistryEntry {
    IORegistryEntry *bus = nullptr;
    ArmDTPlatform *parent = nullptr;
    bool visible = false, reject = false;
    IORegistryEntry *childFromPath(const char *path, int plane) {
        assert(plane == gIODTPlane && !strcmp(path, "arm-io"));
        if (bus) bus->retain();
        return bus;
    }
    bool attach(ArmDTPlatform *p) {
        assert(!parent && p);
        if (reject) return false;
        parent = p;
        retain();  // Simulate the registry's reference.
        return true;
    }
    void registerService() { assert(parent && !visible); visible = true; }
};

static uint32_t armdt_platform_device_count;
struct ArmDTPlatform {
    Publish mode;
    IOService root, bus;
    IORegistryEntry irq_node, storage_node;
    IOService irq, storage;
    OSIterator iterator;

    explicit ArmDTPlatform(Publish input) : mode(input) {
        if (mode != Publish::no_bus) root.bus = &bus;
        if (mode != Publish::no_iterator) bus.children = &iterator;
        storage.reject = mode == Publish::attach_error;
        irq_node.name = "intc";
        storage_node.name = "ufshc";
        auto populate = [&](const auto &children) {
            for (const char *name : children) {
                assert(irq_node.name == name || storage_node.name == name);
                iterator.entries.push_back(irq_node.name == name ? &irq_node : &storage_node);
            }
        };
        if (mode == Publish::offline) populate(offline_children);
        else populate(probe_children);
    }
    IOService *createNub(IORegistryEntry *entry) {
        assert(entry == &irq_node || entry == &storage_node);
        if (entry == &storage_node && mode == Publish::no_nub) return nullptr;
        IOService *nub = entry == &irq_node ? &irq : &storage;
        nub->name = entry->name;
        nub->retain();
        return nub;
    }
    bool createDeviceNubs(IOService *provider);
    void verify() {
        armdt_platform_device_count = 0;
        const bool completed = mode != Publish::no_bus && mode != Publish::no_iterator;
        assert(createDeviceNubs(&root) == completed);
        assert(irq.visible == completed && storage.visible == (mode == Publish::probe));
        assert(armdt_platform_device_count == unsigned(irq.visible) + unsigned(storage.visible));
        assert(bus.holds == 0 && iterator.holds == 0);
        assert(irq.holds == int(irq.visible) && storage.holds == int(storage.visible));
        if (storage.visible) assert(storage.parent == this && storage.name == "ufshc");
    }
    ~ArmDTPlatform() {
        for (auto *service : {&irq, &storage}) {
            if (service->visible) service->release();
            assert(!service->holds);
        }
    }
};

#define OSDynamicCast(type, value) static_cast<type *>(value)
#include "armdt_nubs.inc"
#undef OSDynamicCast
