// SPDX-License-Identifier: MIT
// Host scaffolding only. No IOKit implementation, GPU submission or threads.
#pragma once
#include "NativeGOPWire.h"
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstring>
#ifdef NDEBUG
#error Assertions required
#endif

using IOReturn = int;
using wait_result_t = int;
enum : int { kIOReturnSuccess, kIOReturnUnsupported, kIOReturnBadArgument,
             kIOReturnTimeout, kIOReturnNotReady, kIOReturnNoMemory, kIOReturnAborted };
enum : int { THREAD_AWAKENED, THREAD_ABORTSAFE, THREAD_TIMED_OUT, THREAD_INTERRUPTED };
constexpr uint64_t kMillisecondScale = 1000000;
static uint64_t now;
static uint64_t mach_absolute_time() { return now; }
static void absolutetime_to_nanoseconds(uint64_t v, uint64_t *out) { *out = v; }
static void clock_interval_to_deadline(uint32_t ms, uint64_t unit, uint64_t *deadline) {
    *deadline = now + ms * unit;
}
static int proc_selfpid() { return 1; }
static IOReturn wake = THREAD_TIMED_OUT;
struct IOLock { bool held = false; };
static IOLock lock;
static void IOLockLock(IOLock *p) { assert(p && !p->held); p->held = true; }
static void IOLockUnlock(IOLock *p) { assert(p && p->held); p->held = false; }
static void IOLockWakeup(IOLock *p, void *slot, bool) { assert(p->held && slot); }
static wait_result_t IOLockSleepDeadline(IOLock *p, void *slot, uint64_t end, int mode) {
    assert(p->held && slot && mode == THREAD_ABORTSAFE && end >= now);
    if (wake == THREAD_TIMED_OUT) now = end;
    return wake;
}

struct Ref {
    int refs = 1;
    void retain() { assert(refs > 0); ++refs; }
    void release() { assert(refs > 0); --refs; }
};
#define OSSafeReleaseNULL(ptr) do { if (ptr) (ptr)->release(); (ptr) = nullptr; } while (0)
using task_t = Ref *;
static void task_reference(task_t p) { p->retain(); }
static void task_deallocate(task_t p) { p->release(); }

constexpr unsigned kIOMapAnywhere = 1;
constexpr uint64_t stride = 3200 * 8, length = stride * 2136;
struct IOMemoryMap : Ref {
    uint64_t address = 0;
    uint64_t getLength() const { return length; }
    uint64_t getVirtualAddress() const { return address; }
};
struct IOMemoryDescriptor : Ref {
    bool fail = false;
    unsigned created = 0;
    IOMemoryMap maps[4];
    uint64_t getLength() const { return length; }
    IOMemoryMap *createMappingInTask(task_t task, uint64_t offset, unsigned flags) {
        assert(!lock.held && task && offset == 0 && flags == kIOMapAnywhere);
        if (fail) return nullptr;
        assert(created < 4);
        // A non-dereferenced token. No real addresses leave the process.
        maps[created].address = created + 1;
        return &maps[created++];
    }
    void balanced() const {
        assert(refs == 1);
        for (unsigned i = 0; i < created; ++i) assert(maps[i].refs == 0);
    }
};

static uint64_t native_gop_gpu_offers, native_gop_gpu_completions;
static uint64_t native_gop_gpu_failures, native_gop_gpu_abandoned;
static uint64_t native_gop_wait_ring[64][3], native_gop_wait_stats[7];
static uint32_t native_gop_wait_ring_count, native_gop_wait_reasons[4];
static uint64_t native_legacy_early_failures;

struct OSObject {};
struct IOWorkLoop {
    unsigned actions = 0;
    template<class Handler>
    IOReturn runAction(Handler handler, OSObject *owner, void *args) {
        assert(!lock.held);
        ++actions;
        return handler(owner, args, nullptr, nullptr, nullptr);
    }
};
struct OriginalLegacySwapRequest {};
static unsigned observed, failed;
static int last_error;
static void native_legacy_transfer_observed(int status, const OriginalLegacySwapRequest *request, uint64_t n) {
    assert(!lock.held && status == kIOReturnSuccess && request && n == length);
    ++observed;
}
static void native_legacy_gpu_fallback_observed(int status) {
    assert(!lock.held && status);
    ++failed;
    last_error = status;
}

struct NativeLegacyDisplay : OSObject {
    IOWorkLoop *loop = nullptr;
    unsigned finishes = 0, kicks = 0;
    bool transferred = false;
    IOWorkLoop *getWorkLoop() { return loop; }
    void finishTransfer(const OriginalLegacySwapRequest *r, bool copied, uint64_t when) {
        assert(!lock.held && r && copied && when == now && transferred);
        ++finishes;
        transferred = false;
    }
    void kickSwapQueue() { assert(!lock.held && !transferred); ++kicks; }
#include "swap_display.inc"
};
#include "swap_callback.inc"

struct NativeGOPPresenter {
    IOLock *gate = &lock;
    NGPMode mode{NGP_VERSION, NGP_BGRX8888, 3200, 2136, 12800, 27340800};
    bool online = true;
#include "swap_fields.inc"
    bool offer(void *, IOMemoryDescriptor *, uint64_t, uint32_t, uint32_t, uint32_t);
    static IOReturn handoffCall(uint32_t, task_t, const void *, size_t, void *, size_t);
};
static NativeGOPPresenter *gHandoff;
#include "swap_presenter.inc"
