// SPDX-License-Identifier: MIT
// Ordinary arrays only. No file, address mapping, device or host OS I/O.
#pragma once
#include "ufs_registry.h"
#include <array>
#include <utility>
#include "ufs_protocol.inc"

enum class Fault {
    none, parent, lock, descriptor, mapping, cap, enable, ready, mode, busy,
    first_alloc, second_alloc, third_alloc, segment, alignment, stop_old, queue_ready,
    nop, inquiry, capacity, sector, last_small, last_large, attention_twice,
    attention_always, read_timeout, read_error, copy_short
};

static uint8_t pattern(uint32_t sector, unsigned offset) {
    return static_cast<uint8_t>((sector * 37u) ^ (offset >> 4) ^ (offset & 255));
}

struct Transport {
    static constexpr uint64_t original = 0x2abc00000ULL;
    static constexpr uint64_t addresses[] = {0x311111000ULL, 0x422222000ULL, 0x533333000ULL};
    alignas(64) uint8_t list[4096]{}, command[4096]{}, payload[65536]{};
    uint64_t current = original;
    bool running = true, original_running = true, held = false, pending = false;
    int locks = 0, mappings = 0, descriptors = 0, properties = 0;
    unsigned allocations = 0, published = 0, restores = 0, stop_calls = 0;
    unsigned nop = 0, inquiry = 0, capacity = 0, clears = 0, changes = 0;
    std::vector<std::pair<uint32_t, uint16_t>> reads;
    Fault fault = Fault::none;

    uint32_t read(uint32_t reg) const {
        assert(mappings == 1);
        switch (reg) {
        case kRegCap: return fault == Fault::cap ? 0 : kCapAs64;
        case kRegHce: return fault != Fault::enable;
        case kRegHcs: return fault == Fault::ready ? 0 : kHcsReadyMask;
        case kRegConfig: return fault == Fault::mode;
        case kRegUtrldbr: return fault == Fault::busy || pending;
        case kRegUtrlba: return uint32_t(current);
        case kRegUtrlbau: return uint32_t(current >> 32);
        case kRegUtrlrsr: return running;
        case kRegIs: case kRegUecpa: case kRegUecdl: case kRegUecn:
        case kRegUect: case kRegUecdme: return 0;
        default: assert(false && "unexpected register read"); return 0;
        }
    }
    void write(uint32_t reg, uint32_t value) {
        assert(held && mappings == 1);
        ++changes;
        switch (reg) {
        case kRegUtrlrsr:
            if (fault == Fault::stop_old && current == original && !value) break;
            running = (value & 1) != 0;
            break;
        case kRegUtrlba:
            assert(!running);
            current = (current & 0xffffffff00000000ULL) | value;
            break;
        case kRegUtrlbau:
            assert(!running);
            current = (current & 0xffffffffULL) | (uint64_t(value) << 32);
            if (current == original) ++restores;
            break;
        case kRegIs: case kRegUtrlcnr: break;
        case kRegUtrldbr:
            assert(value == 1 && current == addresses[0] && running && !pending);
            transfer();
            break;
        case kRegUtrlclr:
            assert(pending && value == ~1u);
            pending = false;
            ++clears;
            break;
        default: assert(false && "unexpected register write");
        }
    }
    bool poll(uint32_t reg, uint32_t mask, uint32_t wanted) const {
        assert(held);
        if (fault == Fault::queue_ready && reg == kRegHcs) return false;
        return (read(reg) & mask) == wanted;
    }

    // Decode the submitted structures at the controller side. Use explicit
    // protocol values rather than the driver's CDB builders as an oracle.
    void transfer() {
        UtrdSlot slot{};
        memcpy(&slot, list, sizeof(slot));
        assert(slot.dw[2] == 15 && (slot.dw[4] | (uint64_t(slot.dw[5]) << 32)) == addresses[1]);
        assert(slot.dw[6] == 0x00800080 && command[3] != 0);
        auto *response = command + 512;
        slot.dw[2] = 0;
        memcpy(list, &slot, sizeof(slot));
        if (command[0] == 0) {
            assert(!nop && slot.dw[7] == 0x01000000);
            ++nop;
            response[0] = fault == Fault::nop ? 0 : 0x20;
            return;
        }
        assert(nop == 1 && command[0] == 1 && command[1] == 0x40 && command[2] == 2);
        assert(slot.dw[7] == 0x01000001 && (slot.dw[0] & (3u << 25)) == (2u << 25));
        PrdtEntry entry{};
        memcpy(&entry, command + 1024, sizeof(entry));
        assert((entry.baseLo | (uint64_t(entry.baseHi) << 32)) == addresses[2] && !entry.reserved);
        const unsigned bytes = readBe32(command + 12);
        assert(bytes && bytes <= sizeof(payload) && bytes == entry.byteCountMinus1 + 1);
        response[0] = 0x21;
        const auto *cdb = command + 16;
        switch (cdb[0]) {
        case 0x12:
            assert(bytes == 96 && cdb[4] == 96);
            ++inquiry;
            if (fault == Fault::inquiry) response[6] = 1;
            if (fault == Fault::attention_always || (fault == Fault::attention_twice && inquiry <= 2)) {
                response[7] = 2;
                response[33] = 14;
                response[36] = 6;
            }
            memcpy(payload + 8, "O80TEST ", 8);
            break;
        case 0x9e:
            assert(inquiry && cdb[1] == 0x10 && bytes == 32 && readBe32(cdb + 10) == 32);
            ++capacity;
            if (fault == Fault::capacity) response[7] = 8;
            if (fault == Fault::last_large) payload[3] = 1;
            payload[7] = fault == Fault::last_small ? 7 : 127;
            payload[10] = fault == Fault::sector ? 2 : 16;
            break;
        case 0x28: {
            const uint32_t lba = readBe32(cdb + 2);
            const uint16_t blocks = readBe16(cdb + 7);
            assert(capacity == 1 && published == 1 && blocks && blocks <= 16);
            assert(lba + blocks <= 128 && bytes == unsigned(blocks) * 4096);
            reads.emplace_back(lba, blocks);
            if (reads.size() == 2 && fault == Fault::read_timeout) { pending = true; break; }
            if (reads.size() == 2 && fault == Fault::read_error) { response[7] = 8; break; }
            for (unsigned i = 0; i < bytes; ++i) payload[i] = pattern(lba + i / 4096, i % 4096);
            break;
        }
        default: assert(false && "unexpected command");
        }
    }
    void balanced() const {
        assert(!held && !pending && !locks && !mappings && !descriptors && !properties);
        assert(current == original && running == original_running);
        for (const auto &node : tree) assert(!node.second.refs);
    }
};
static Transport sim;
