// SPDX-License-Identifier: MIT
// Services used by the upstream UFS lifecycle. Addresses are integer tokens,
// never dereferenced. All transfers use Transport's fixed host arrays.
#pragma once
#include "ufs_transport.h"

using UInt64 = uint64_t;
using IOByteCount = uint64_t;
using IOOptionBits = unsigned;
struct IOStorageAttributes {};
enum IOReturn { kIOReturnSuccess, kIOReturnBadArgument, kIOReturnNotReady,
                kIOReturnNotWritable, kIOReturnIOError, kIOReturnUnderrun };
enum : unsigned { kIODirectionIn = 1, kIODirectionInOut = 3, kIOMemoryPhysicallyContiguous = 4,
                  kIOMapWriteCombineCache = 8, kIOMapAnywhere = 16, kIOMapInhibitCache = 32 };
static constexpr unsigned kernel_task = 1;
static uint32_t xring_ufs_block_ready, xring_ufs_block_blksize;
static uint64_t xring_ufs_block_last_lba, xring_ufs_block_reads, xring_ufs_block_read_blocks;
static uint64_t xring_ufs_block_write_rejects, xring_ufs_block_errors;
static void kprintf(const char *, ...) {}
static void cleanToMemory(const void *buffer, size_t size) {
    assert((buffer == sim.list && size <= sizeof(sim.list)) ||
           (buffer == sim.command && size <= sizeof(sim.command)) ||
           (buffer == sim.payload && size <= sizeof(sim.payload)));
}

struct IOLock {};
static IOLock *IOLockAlloc() {
    if (sim.fault == Fault::lock) return nullptr;
    ++sim.locks;
    return new IOLock;
}
static void IOLockLock(IOLock *lock) { assert(lock && !sim.held); sim.held = true; }
static void IOLockUnlock(IOLock *lock) { assert(lock && sim.held); sim.held = false; }
static void IOLockFree(IOLock *lock) {
    assert(!sim.held && sim.locks == 1);
    --sim.locks;
    delete lock;
}

struct IOStorageCompletion {
    void *target, *parameter;
    void (*action)(void *, void *, IOReturn, uint64_t);
};
struct IOMemoryMap {
    uintptr_t getVirtualAddress() const { return 1; }
    void release() { assert(sim.mappings == 1); --sim.mappings; delete this; }
};
struct IOMemoryDescriptor {
    unsigned direction = kIODirectionIn;
    Bytes output;
    static IOMemoryDescriptor *withPhysicalAddress(uint64_t token, uint64_t size, unsigned dir) {
        assert(token == expected_base && size == expected_size && dir == kIODirectionInOut);
        if (sim.fault == Fault::descriptor) return nullptr;
        ++sim.descriptors;
        return new IOMemoryDescriptor;
    }
    IOMemoryMap *map(unsigned flags) {
        assert(flags == (kIOMapAnywhere | kIOMapInhibitCache));
        if (sim.fault == Fault::mapping) return nullptr;
        ++sim.mappings;
        return new IOMemoryMap;
    }
    unsigned getDirection() const { return direction; }
    size_t getLength() const { return output.size(); }
    uint64_t writeBytes(uint64_t off, const void *src, uint64_t n) {
        assert(sim.held && src == sim.payload && off <= output.size() && n <= output.size() - off);
        if (sim.fault == Fault::copy_short && off) return 0;
        memcpy(output.data() + off, src, n);
        return n;
    }
    void release() { assert(sim.descriptors > 0); --sim.descriptors; delete this; }
};
struct IOBufferMemoryDescriptor {
    unsigned index;
    size_t size;
    static IOBufferMemoryDescriptor *inTaskWithOptions(unsigned task, IOOptionBits opts, size_t n, size_t align) {
        const unsigned pos = sim.allocations++;
        assert(pos < 3 && task == kernel_task && n == (pos == 2 ? 65536 : 4096) && align == 4096);
        assert(opts == (kIODirectionInOut | kIOMemoryPhysicallyContiguous | kIOMapWriteCombineCache));
        constexpr Fault faults[]{Fault::first_alloc, Fault::second_alloc, Fault::third_alloc};
        if (sim.fault == faults[pos]) return nullptr;
        ++sim.descriptors;
        return new IOBufferMemoryDescriptor{pos, n};
    }
    uint64_t getPhysicalSegment(unsigned off, IOByteCount *n) const {
        assert(!off);
        *n = size - (sim.fault == Fault::segment && index == 2);
        return Transport::addresses[index] + (sim.fault == Fault::alignment && index == 1);
    }
    void *getBytesNoCopy() const {
        return index == 0 ? sim.list : index == 1 ? sim.command : sim.payload;
    }
    void release() { assert(!sim.held && sim.descriptors > 0); --sim.descriptors; delete this; }
};

enum { kIOPropertyMediumTypeKey, kIOPropertyDeviceCharacteristicsKey,
       kIOPropertyPhysicalInterconnectTypeKey, kIOPropertyPhysicalInterconnectLocationKey,
       kIOPropertyProtocolCharacteristicsKey };
constexpr const char *kIOPropertyMediumTypeSolidStateKey = "SSD";
constexpr const char *kIOPropertyInternalKey = "Internal";
struct OSString {
    static OSString *withCString(const char *p) { assert(p); ++sim.properties; return new OSString; }
    void release() { --sim.properties; delete this; }
};
struct OSDictionary {
    static OSDictionary *withCapacity(unsigned n) { assert(n); ++sim.properties; return new OSDictionary; }
    bool setObject(unsigned, OSString *value) { assert(value); return true; }
    void release() { --sim.properties; delete this; }
};
#define OSSafeReleaseNULL(value) do { if (value) (value)->release(); (value) = nullptr; } while (0)

struct Meta {
    const Meta *base;
    const Meta *getSuperClass() const { return base; }
};
constexpr Meta service_meta{nullptr}, block_meta{&service_meta}, child_meta{&block_meta};
struct IOService {
    IOService *parent = nullptr, *client = nullptr;
    bool isInactive() const { return false; }
    IOService *getClient() const { return client; }
    bool init() { return true; }
    bool attach(IOService *p) {
        assert(p && !p->client && !parent);
        p->client = this;
        parent = p;
        return true;
    }
    void detach(IOService *p) {
        assert(p == parent && p->client == this);
        p->client = nullptr;
        parent = nullptr;
    }
    virtual bool start(IOService *p) { assert(p == parent); return sim.fault != Fault::parent; }
    virtual void stop(IOService *p) { assert(p == parent && !sim.held); ++sim.stop_calls; }
    virtual void free() { assert(!parent && !client); }
    virtual ~IOService() = default;
    void release() { free(); delete this; }
};
struct IOBlockStorageDevice : IOService {
    const Meta *getMetaClass() const { return &child_meta; }
    void setName(const char *name) { assert(!strcmp(name, "XringUfsBlockRO")); }
    void setProperty(unsigned, OSDictionary *p) { assert(p); }
    void registerService() { assert(parent && !sim.held && xring_ufs_block_ready); ++sim.published; }
    virtual IOReturn reportWriteProtection(bool *) = 0;
};
