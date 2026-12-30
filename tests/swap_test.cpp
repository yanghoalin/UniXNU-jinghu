// SPDX-License-Identifier: MIT
#include "swap_sim.h"
#include <array>

struct Scenario {
    NativeGOPPresenter p;
    OriginalLegacySwapRequest request;
    NativeLegacyDisplay d;
    IOWorkLoop loop;
    Ref client;

    explicit Scenario(bool workloop = true) {
        assert(!gHandoff && !lock.held);
        gHandoff = &p;
        p.gpuMode = true;
        d.loop = workloop ? &loop : nullptr;
    }
    ~Scenario() {
        p.abandonSwap();
        assert(!p.swap.offered && !lock.held && client.refs == 1 && !d.gpuRequest);
        gHandoff = nullptr;
    }

    IOReturn wait(NGPSwap &out, uint64_t ms = 5) {
        NGPWait q{ms};
        return p.handoffCall(NGP_METHOD_WAIT_SWAP, &client, &q, sizeof(q), &out, sizeof(out));
    }
    IOReturn complete(uint64_t id, uint32_t status = 0) {
        NGPComplete q{id, status, 0};
        return p.handoffCall(NGP_METHOD_COMPLETE_SWAP, &client, &q, sizeof(q), nullptr, 0);
    }
    bool offer(IOMemoryDescriptor &mem) {
        return p.offer(&d, &mem, stride, 3200, 2136, NGP_RGBA16F_LINEAR);
    }
    void submit(IOMemoryDescriptor &mem, bool early) {
        if (!p.gpuClient) {
            NGPSwap out{};
            assert(!offer(mem) && wait(out) == kIOReturnTimeout);
        }
        assert(offer(mem) && !offer(mem));
        // These fields are normally populated by the compositor after offer().
        // The offer decision and all handling of completion use upstream code.
        d.gpuLength = mem.getLength();
        d.gpuRequest = &request;
        d.gpuRetired = early;
        d.transferred = true;
        d.gpuBypass = false;
    }
    NGPSwap take() {
        NGPSwap out{};
        assert(wait(out) == kIOReturnSuccess);
        assert(out.sequence == p.swapSequence && out.address && out.bytes == length);
        assert(out.stride == stride && out.width == 3200 && out.height == 2136);
        assert(out.format == NGP_RGBA16F_LINEAR && out.reserved);
        return out;
    }
};

static void completion(bool loop, bool early, bool error, bool abandon) {
    IOMemoryDescriptor mem;
    const unsigned ok = observed, fail = failed;
    const auto lost = native_legacy_early_failures, done = native_gop_gpu_completions;
    const auto bad = native_gop_gpu_failures, dropped = native_gop_gpu_abandoned;
    {
        Scenario s(loop);
        s.submit(mem, early);
        assert(s.complete(s.p.swapSequence) == kIOReturnBadArgument);
        NGPSwap swap = s.take();
        assert(s.complete(swap.sequence + 1) == kIOReturnBadArgument);
        assert(s.d.gpuRequest && !s.loop.actions && s.d.transferred);
        if (abandon) s.p.abandonSwap();
        else assert(s.complete(swap.sequence, error ? 7 : 0) == kIOReturnSuccess);
        assert(s.complete(swap.sequence) == kIOReturnBadArgument);
        assert(!s.d.gpuRequest && !s.d.transferred && !s.d.gpuRetired);
        const bool fallback = error || abandon;
        assert(observed - ok == !fallback && failed - fail == fallback);
        assert(s.d.gpuBypass == fallback && s.loop.actions == unsigned(loop));
        assert(s.d.finishes == unsigned(!fallback && !early));
        assert(s.d.kicks == unsigned(fallback || early));
        assert(native_legacy_early_failures - lost == unsigned(early && fallback));
        assert(native_gop_gpu_completions - done == !fallback);
        assert(native_gop_gpu_failures - bad == unsigned(error && !abandon));
        assert(native_gop_gpu_abandoned - dropped == unsigned(abandon));
        if (fallback) assert(last_error == (abandon ? kIOReturnAborted : 7));
        s.p.abandonSwap();
        assert(s.loop.actions == unsigned(loop)); // no second completion on disconnect
    }
    mem.balanced();
}

static void cancel_and_recover() {
    IOMemoryDescriptor mem;
    Scenario s;
    s.submit(mem, false);
    s.p.abandonSwap();
    assert(!s.d.gpuRequest && s.d.gpuBypass && s.d.kicks == 1);
    mem.balanced();
    s.submit(mem, false);
    const uint64_t id = s.p.swapSequence;
    mem.fail = true;
    NGPSwap untouched{};
    untouched.address = 9;
    assert(s.wait(untouched) == kIOReturnNoMemory && untouched.address == 9);
    assert(s.p.swap.delivered && s.p.swap.offered && s.d.gpuRequest && !s.offer(mem));
    assert(s.wait(untouched) == kIOReturnTimeout);
    assert(s.p.swap.offered && s.d.gpuRequest && untouched.sequence == 0);
    s.p.abandonSwap();
    assert(!s.d.gpuRequest && s.d.gpuBypass && s.d.kicks == 2);
    mem.balanced();
    mem.fail = false;
    s.submit(mem, false);
    NGPSwap next = s.take();
    assert(next.sequence > id && s.complete(id) == kIOReturnBadArgument);
    assert(s.complete(next.sequence) == kIOReturnSuccess && s.d.finishes == 1);
    s.p.abandonSwap();
    mem.balanced();
}

static void mapping_cache() {
    std::array<IOMemoryDescriptor, 7> surfaces{};
    Scenario s;
    auto copy = [&](unsigned slot) {
        s.submit(surfaces[slot], false);
        auto swap = s.take();
        assert(s.complete(swap.sequence) == kIOReturnSuccess);
        return swap.reserved;
    };
    const auto first = copy(0), second = copy(1);
    for (unsigned i = 2; i < 6; ++i) copy(i);
    assert(s.client.refs == 7 && first != second && copy(0) == first);
    copy(6);
    assert(surfaces[0].created == 1 && surfaces[1].refs == 1);
    assert(copy(1) != second && surfaces[1].created == 2);
    s.p.abandonSwap();
    assert(s.client.refs == 1);
    for (auto &surface : surfaces) surface.balanced();
}

static void protocol() {
    Scenario s;
    NGPMode mode{};
    auto query = [&](size_t bytes) {
        return s.p.handoffCall(NGP_METHOD_MODE, &s.client, nullptr, 0, &mode, bytes);
    };
    assert(query(sizeof(mode)-1) == kIOReturnBadArgument);
    assert(query(sizeof(mode)) == kIOReturnSuccess && mode.bytes == 27340800);
    NGPSwap out{};
    s.p.online = false;
    assert(s.wait(out) == kIOReturnNotReady);
    s.p.online = true;
    assert(s.wait(out, 2000) == kIOReturnTimeout && native_gop_wait_stats[2] == 1000);
    assert(native_gop_wait_ring_count == 1 && native_gop_wait_ring[0][1] == 1000000000ULL);
    wake = THREAD_INTERRUPTED;
    assert(s.wait(out) == kIOReturnTimeout && native_gop_wait_reasons[1] == 1);
    wake = THREAD_TIMED_OUT;
    assert(!s.p.swap.offered && !s.loop.actions);
}

int main() {
    protocol();
    for (bool loop : {true, false})
        for (bool early : {true, false}) {
            completion(loop, early, false, false);
            completion(loop, early, true, false);
            completion(loop, early, false, true);
        }
    cancel_and_recover();
    mapping_cache();
    // Four explicit error completions plus one failed mapping, subsequently cancelled.
    assert(native_gop_gpu_failures == 5 && failed == 10 && observed == 14);
    assert(native_gop_gpu_offers == native_gop_gpu_completions + native_gop_gpu_abandoned + 4);
    std::printf("PASS O80 swap: offered=%llu completed=%llu error_completions=4 aborted=%llu early_failures=%llu\n",
                (unsigned long long)native_gop_gpu_offers, (unsigned long long)native_gop_gpu_completions,
                (unsigned long long)native_gop_gpu_abandoned, (unsigned long long)native_legacy_early_failures);
}
