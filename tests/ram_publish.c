// SPDX-License-Identifier: MIT
// Simulate the handoff state transitions without touching a physical address.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "ram_types.h"
#include "publish_model.h"

#ifdef NDEBUG
#error Assertions required
#endif
#define GIB (1ULL << 30)
#define DEFAULT_END 0x2ffffe000ULL
#define SMALL_END 0x1ffffe000ULL
#define CUT_END 0x1e8000000ULL

static void load(const char *path) {
    FILE *file = fopen(path, "rb");
    assert(file);
    memset(input_tree, 0, sizeof(input_tree));
    size_t n = fread(input_tree, 1, sizeof(input_tree), file);
    assert(n >= 40 && n < sizeof(input_tree) && !ferror(file) && feof(file));
    fclose(file);
    assert(O1ReadBe32(input_tree + 4) == n);
    synthetic_fdt[0] = O1_FDT_HANDOFF_MAGIC_VAL;
    // Token only. The compiled model substitutes the host array at translation.
    synthetic_fdt[1] = 0x800000;
}

static void check(UINT64 end, UINT64 gib) {
    UINT64 observed = O1DetectAndPublishDynamicRam(DEFAULT_END, 12 * GIB);
    assert(observed == end && synthetic_ram.Magic == O1_RAM_HANDOFF_MAGIC_VAL);
    assert(synthetic_ram.Bank1UsableEnd == end);
    assert(synthetic_ram.Bank1RawSize == (gib - 4) * GIB);
    assert(synthetic_ram.TotalRamBytes == gib * GIB);
    assert(O1GetDetectedBank1UsableEnd(0) == end);
    assert(O1GetDetectedTotalRamBytes(0) == gib * GIB);
}

int main(int argc, char **argv) {
    assert(argc == 5);
    load(argv[1]);
    check(SMALL_END, 8);
    load(argv[2]);
    check(SMALL_END, 8);  // existing publication is reused
    synthetic_ram.Magic = 0;
    check(DEFAULT_END, 12);
    load(argv[3]);
    check(DEFAULT_END, 12); // valid cached end masks a later fixed reservation
    synthetic_ram.Magic = 0;
    check(CUT_END, 12);
    load(argv[4]);
    UINT64 end, total, bank;
    assert(!O1ParseRamFromFdt(input_tree, &end, &total, &bank));
    synthetic_ram.Magic = 0;
    check(DEFAULT_END, 12); // rejected tree still results in published defaults
    load(argv[1]);
    check(DEFAULT_END, 12);
    synthetic_ram.Bank1UsableEnd = O1_MAIN_RAM_START_ADDR;
    check(SMALL_END, 8); // out-of-range cached end triggers re-parse
    synthetic_ram.Magic = synthetic_fdt[0] = 0;
    check(DEFAULT_END, 12);
    load(argv[1]);
    synthetic_ram.Magic = 0;
    synthetic_fdt[1]++;
    check(DEFAULT_END, 12);
    puts("PASS 10 synthetic publications: parsed, cached, invalidated and default maps");
    return 0;
}
