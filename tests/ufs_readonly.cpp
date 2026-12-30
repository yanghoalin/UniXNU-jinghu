// SPDX-License-Identifier: MIT
// Host-only facsimile of the small IOKit surface used by the pinned request code.
// No device, filesystem, MMIO, DMA or actual kernel calls.
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <utility>
#include <vector>
#ifdef NDEBUG
#error Assertions required
#endif

using UInt64 = uint64_t;
using UInt32 = uint32_t;
using IOByteCount = UInt64;
using IOStorageSynchronizeOptions = unsigned;
using IOStorageUnmapOptions = unsigned;
struct IOBlockStorageDeviceExtent {};
struct IOStorageAttributes {};
enum IOReturn { kIOReturnSuccess, kIOReturnBadArgument, kIOReturnNotReady,
                kIOReturnNotWritable, kIOReturnIOError, kIOReturnUnderrun };
constexpr unsigned kIODirectionIn = 1;
static void kprintf(const char *, ...) {}
static uint64_t xring_ufs_block_errors, xring_ufs_block_write_rejects;
static uint64_t xring_ufs_block_reads, xring_ufs_block_read_blocks;
#include "ufs_chunks.inc"

struct Lock { bool held = false; };
static void IOLockLock(Lock *p) { assert(!p->held); p->held = true; }
static void IOLockUnlock(Lock *p) { assert(p->held); p->held = false; }
struct IOStorageCompletion {
    void *target, *parameter;
    void (*action)(void *, void *, IOReturn, uint64_t);
};
struct IOMemoryDescriptor {
    unsigned direction = kIODirectionIn;
    uint64_t length = 33 * 4096, copied = 0;
    int short_at = -1, copies = 0;
    unsigned getDirection() const { return direction; }
    uint64_t getLength() const { return length; }
    uint64_t writeBytes(uint64_t off, const void *src, uint64_t size) {
        assert(src && off == copied && size <= length - off);
        if (copies++ == short_at) return 0;
        copied += size;
        return size;
    }
};

struct Policy {
    virtual IOReturn doFormatMedia(UInt64) = 0;
    virtual IOReturn reportWriteProtection(bool *) = 0;
    virtual IOReturn getWriteCacheState(bool *) = 0;
    virtual IOReturn setWriteCacheState(bool) = 0;
    virtual IOReturn doSynchronizeCache() = 0;
    virtual IOReturn doSynchronize(UInt64, UInt64, IOStorageSynchronizeOptions) = 0;
    virtual IOReturn doUnmap(IOBlockStorageDeviceExtent *, UInt32, IOStorageUnmapOptions) = 0;
};

using Trace = std::vector<std::pair<uint32_t, uint16_t>>;
struct XringUfsBlock final : Policy {
    uint32_t blockSize_ = 4096;
    uint64_t lastLba_ = 0xffffffffULL;
    bool online_ = true, utrlAdopted_ = true;
    Lock lock;
    Lock *ioLock_ = &lock;
    int fail_at = -1;
    Trace trace;
    uint8_t dataVa_[kMaxChunkBlocks * 4096]{};
    bool scsiRead10Locked(uint32_t lba, uint16_t count) {
        assert(lock.held && count && count <= kMaxChunkBlocks);
        trace.emplace_back(lba, count);
        return int(trace.size()) - 1 != fail_at;
    }
    IOReturn doAsyncReadWrite(IOMemoryDescriptor *, UInt64, UInt64, IOStorageAttributes *, IOStorageCompletion *);
    #include "ufs_policy.inc"
};
#include "ufs_request.inc"

struct Test {
    XringUfsBlock disk;
    IOMemoryDescriptor buffer;
    bool called = false;
    IOReturn status = kIOReturnNotReady;
    uint64_t done = 0;
    static void complete(void *target, void *context, IOReturn result, uint64_t bytes) {
        auto &t = *static_cast<Test *>(target);
        assert(context == &t.buffer && !t.disk.lock.held && !t.called);
        t.called = true;
        t.status = result;
        t.done = bytes;
    }
    IOStorageCompletion cb{this, &buffer, complete};
    void reject(IOReturn rc, uint64_t start = 0, uint64_t count = 1) {
        assert(disk.doAsyncReadWrite(&buffer, start, count, nullptr, &cb) == rc);
        assert(disk.trace.empty() && !called && !disk.lock.held && !buffer.copies);
    }
    void read(uint64_t start, uint64_t count, IOReturn rc, uint64_t blocks, const Trace &expected) {
        assert(disk.doAsyncReadWrite(&buffer, start, count, nullptr, &cb) == kIOReturnSuccess);
        assert(called && status == rc && done == blocks * 4096 && done == buffer.copied);
        assert(disk.trace == expected && !disk.lock.held);
    }
};

static void policy() {
    Test t;
    auto &d = t.disk;
    bool flag = false;
    assert(d.reportWriteProtection(&flag) == kIOReturnSuccess && flag);
    assert(d.getWriteCacheState(&flag) == kIOReturnSuccess && !flag);
    assert(d.doFormatMedia(1) == kIOReturnNotWritable);
    assert(d.setWriteCacheState(true) == kIOReturnNotWritable);
    assert(d.doUnmap(nullptr, 0, 0) == kIOReturnNotWritable);
    assert(d.doAsyncReadWrite(nullptr, 0, 1, nullptr, &t.cb) == kIOReturnBadArgument);
    assert(d.doAsyncReadWrite(&t.buffer, 0, 1, nullptr, nullptr) == kIOReturnBadArgument);
    for (unsigned dir : {0u, 2u, 3u}) {
        t.buffer.direction = dir;
        t.reject(kIOReturnNotWritable);
    }
    assert(xring_ufs_block_write_rejects == 3);
    t.cb.action = nullptr;
    t.reject(kIOReturnBadArgument);
}

static void bounds() {
    Test t;
    t.reject(kIOReturnBadArgument, 0, 0);
    t.reject(kIOReturnBadArgument, t.disk.lastLba_, 2);
    t.reject(kIOReturnBadArgument, t.disk.lastLba_ + 1, 1);
    t.buffer.length = 4095;
    t.reject(kIOReturnBadArgument);
    t.buffer.length++;
    t.disk.online_ = false;
    t.reject(kIOReturnNotReady);
    t.disk.online_ = true;
    t.disk.utrlAdopted_ = false;
    t.reject(kIOReturnNotReady);
    t.disk.utrlAdopted_ = true;
    t.disk.ioLock_ = nullptr;
    t.reject(kIOReturnNotReady);
}

static void chunks() {
    static_assert(kMaxChunkBlocks == 16);
    Test{}.read(0xffffffff, 1, kIOReturnSuccess, 1, {{0xffffffff, 1}});
    Test{}.read(5, 16, kIOReturnSuccess, 16, {{5, 16}});
    Test{}.read(5, 33, kIOReturnSuccess, 33, {{5, 16}, {21, 16}, {37, 1}});
    Test error;
    error.disk.fail_at = 1;
    error.read(0, 17, kIOReturnIOError, 16, {{0, 16}, {16, 1}});
    Test partial;
    partial.buffer.short_at = 1;
    partial.read(0, 17, kIOReturnUnderrun, 16, {{0, 16}, {16, 1}});
    assert(xring_ufs_block_errors == 2 && xring_ufs_block_reads == 3 && xring_ufs_block_read_blocks == 50);
}

int main() {
    policy();
    bounds();
    chunks();
    std::puts("PASS UFS policy, range, chunks and completion (synthetic backend only)");
}
