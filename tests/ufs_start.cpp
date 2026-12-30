// SPDX-License-Identifier: MIT
// Integrate the board binding, original read-only block methods and a RAM controller.
#include "ufs_services.h"
#include "jh_binding.h"

struct XringUfsBlock final : IOBlockStorageDevice {
#include "ufs_members.inc"
    uint32_t read32(uint32_t reg) const { return sim.read(reg); }
    void write32(uint32_t reg, uint32_t value) const { sim.write(reg, value); }
    bool pollMask(uint32_t reg, uint32_t mask, uint32_t expected, uint32_t, uint32_t) const {
        return sim.poll(reg, mask, expected);
    }
#define bzero(p,n) std::memset((p),0,(n))
#include "ufs_transfers.inc"
#include "ufs_protection.inc"
    bool start(IOService *) override;
    void stop(IOService *) override;
    void free() override;
    IOReturn doAsyncReadWrite(IOMemoryDescriptor *, UInt64, UInt64, IOStorageAttributes *, IOStorageCompletion *);
};
#include "ufs_lifecycle.inc"
#include "ufs_request.inc"
#undef bzero

struct ControllerRegistry {
    using Service = IOService;
    IOService provider;
    IORegistryEntry *find(const char *path) { return IORegistryEntry::fromPath(path, gIODTPlane); }
    IOService *platform_device(IORegistryEntry *entry) {
        assert(entry == &tree.at("/arm-io/ufshc"));
        return &provider;
    }
    bool published(IOService *p) { return p == &provider; }
    const Meta *registered(const char *name) const {
        if (!strcmp(name, "IOBlockStorageDevice")) return &block_meta;
        assert(!strcmp(name, "XringUfsBlock"));
        return &child_meta;
    }
    const Meta *block_class() const { return &block_meta; }
    const Meta *service_class() const { return &service_meta; }
    XringUfsBlock *allocate_block() { return new XringUfsBlock; }
    bool read_only(XringUfsBlock *b) {
        bool ro = false;
        return b->reportWriteProtection(&ro) == kIOReturnSuccess && ro;
    }
};

struct Completion {
    unsigned calls = 0;
    IOReturn status = kIOReturnNotReady;
    uint64_t done = 0;
};

static void respond(void *target, void *, IOReturn status, uint64_t done) {
    auto &reply = *static_cast<Completion *>(target);
    assert(!sim.held && !reply.calls);
    reply = {1, status, done};
}

static void exercise(XringUfsBlock &block) {
    assert(sim.nop == 1 && sim.capacity == 1 && sim.published == 1);
    assert(sim.inquiry == (sim.fault == Fault::attention_twice ? 3u : 1u));
    assert(!strcmp(block.vendor_, "O80TEST"));
    assert(xring_ufs_block_ready && xring_ufs_block_blksize == 4096 && xring_ufs_block_last_lba == 127);

    IOMemoryDescriptor destination;
    destination.output.assign(33 * 4096, 0xac);
    Completion reply;
    IOStorageCompletion callback{&reply, nullptr, respond};
    destination.direction = kIODirectionInOut;
    const auto initial = sim.changes;
    assert(block.doAsyncReadWrite(&destination, 5, 33, nullptr, &callback) == kIOReturnNotWritable);
    destination.direction = kIODirectionIn;
    assert(block.doAsyncReadWrite(&destination, 127, 2, nullptr, &callback) == kIOReturnBadArgument);
    assert(!reply.calls && sim.changes == initial && sim.reads.empty());

    const bool io_error = sim.fault == Fault::read_timeout || sim.fault == Fault::read_error;
    const bool copy_error = sim.fault == Fault::copy_short;
    const bool failed = io_error || copy_error;
    const auto prior = xring_ufs_block_reads;
    assert(block.doAsyncReadWrite(&destination, 5, 33, nullptr, &callback) == kIOReturnSuccess);
    assert(reply.calls == 1 && reply.done == (failed ? 16u : 33u) * 4096);
    assert(reply.status == (io_error ? kIOReturnIOError : copy_error ? kIOReturnUnderrun : kIOReturnSuccess));
    assert(xring_ufs_block_reads == prior + !failed);
    std::vector<std::pair<uint32_t, uint16_t>> expected{{5, 16}, {21, 16}};
    if (!failed) expected.emplace_back(37, 1);
    assert(sim.reads == expected);
    assert(sim.clears == unsigned(sim.fault == Fault::read_timeout));
    for (size_t i = 0; i < destination.output.size(); ++i) {
        uint8_t wanted = i < reply.done ? pattern(5 + i / 4096, i % 4096) : 0xac;
        assert(destination.output[i] == wanted);
    }
    // Read the last sector without rebooting, also following each partial failure.
    reply = {};
    assert(block.doAsyncReadWrite(&destination, 127, 1, nullptr, &callback) == kIOReturnSuccess);
    assert(reply.calls == 1 && reply.status == kIOReturnSuccess && reply.done == 4096);
    for (unsigned i = 0; i < 4096; ++i) assert(destination.output[i] == pattern(127, i));
}

static void trial(Fault fault, bool succeeds, bool running = true) {
    sim = Transport{};
    sim.running = sim.original_running = running;
    sim.fault = fault;
    assert(!xring_ufs_block_ready);
    ControllerRegistry registry;
    IOService *owner = nullptr;
    auto result = jinghu::bind_ufs(registry, &owner);
    if (!succeeds) {
        assert(result == jinghu::BindResult::start_failed && !owner);
        assert(!sim.published && !sim.stop_calls && !xring_ufs_block_ready);
        if (fault == Fault::attention_always) assert(sim.inquiry == 3 && sim.capacity == 0);
        if (fault == Fault::stop_old) assert(!sim.nop && !sim.restores);
        if (fault == Fault::queue_ready) assert(!sim.nop && sim.restores == 1);
        if (sim.nop) assert(sim.restores == 1);
    } else {
        assert(result == jinghu::BindResult::started && owner == registry.provider.client);
        auto &block = *static_cast<XringUfsBlock *>(owner);
        exercise(block);
        owner->stop(&registry.provider);
        assert(!xring_ufs_block_ready && sim.stop_calls == 1 && sim.restores == 1);
        assert(!block.online_ && !block.utrlAdopted_);
        owner->detach(&registry.provider);
        owner->release();
        assert(sim.restores == 1);
    }
    assert(!registry.provider.client);
    sim.balanced();
}

int main() {
    tree["/arm-io"].properties["ranges"] = {probe_bus};
    auto &props = tree["/arm-io/ufshc"].properties;
    props["reg"] = {registers};
    props["compatible"] = {compatible};
    constexpr Fault rejected[] = {
        Fault::parent, Fault::lock, Fault::descriptor, Fault::mapping, Fault::cap, Fault::enable,
        Fault::ready, Fault::mode, Fault::busy, Fault::first_alloc, Fault::second_alloc,
        Fault::third_alloc, Fault::segment, Fault::alignment, Fault::stop_old, Fault::queue_ready,
        Fault::nop, Fault::inquiry, Fault::capacity, Fault::sector, Fault::last_small,
        Fault::last_large, Fault::attention_always,
    };
    for (auto fault : rejected) trial(fault, false);
    for (auto fault : {Fault::none, Fault::attention_twice, Fault::read_timeout, Fault::read_error,
                       Fault::copy_short}) trial(fault, true);
    trial(Fault::none, true, false);
    assert(xring_ufs_block_reads == 9 && xring_ufs_block_read_blocks == 105);
    assert(xring_ufs_block_errors == 3 && xring_ufs_block_write_rejects == 6);
    std::printf("PASS UFS startup: %zu rejected, 6 started, 3 partial reads, 6 last-sector checks, queues restored\n",
                sizeof(rejected) / sizeof(*rejected));
}
