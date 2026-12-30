// SPDX-License-Identifier: MIT
// Pair the same synthetic DTB with Mu's actual parser outputs. No platform data.
#include "O80Capacity.h"
#include "topology.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static _Alignas(8) unsigned char blob[JH_FDT_LIMIT];

static void le64(uint8_t *p, uint64_t n) {
    for (unsigned i = 0; i < 8; ++i) p[i] = (uint8_t)(n >> (8 * i));
}

static uint64_t number(const char *text) {
    char *end;
    unsigned long long n = strtoull(text, &end, 10);
    if (!*text || *end || n > (1ULL << 40)) exit(2);
    return (uint64_t)n;
}

int main(int argc, char **argv) {
    if (argc != 6) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    size_t bytes = fread(blob, 1, sizeof(blob), f);
    int complete = fgetc(f) == EOF && !ferror(f);
    fclose(f);
    jh_topology tree;
    if (!complete || !jh_describe(blob, bytes, &tree) || tree.bank_count != 3) return 3;
    uint64_t sku = number(argv[2]);
    if (sku != 12 && sku != 16) return 2;
    // This is a simulation with a shared fixture ID. Never infer real capture
    // provenance or pool placement from a DTB alone.
    O80Inventory v = {0};
    v.session = 1;
    v.ram_gib = (uint32_t)sku;
    v.storage_gb = sku == 12 ? 512 : 1024;
    v.checks = O80_INVENTORY_REQUIRED;
    if (tree.dynamic) v.checks &= ~O80_POOLS_SETTLED;
    for (unsigned i = 0; i < 3; ++i)
        v.bank[i] = (JhBootSpan){tree.banks[i].start, tree.banks[i].end};
    JhBootSpan spans[JH_UNAVAILABLE];
    for (size_t i = 0; i < tree.fixed; ++i)
        spans[i] = (JhBootSpan){tree.reserved[i].start, tree.reserved[i].end};
    v.fixed = spans;
    v.fixed_count = (uint32_t)tree.fixed;
    memcpy(v.handoff, "ODYNRAM1", 8);
    le64(v.handoff + 8, number(argv[5]));
    le64(v.handoff + 16, number(argv[3]));
    le64(v.handoff + 24, number(argv[4]));
    O80Capacity result;
    O80CapacityStatus status = o80_capacity_review(&v, 1, &result);
    jh_region prefix;
    int ok = jh_main_prefix(&tree, &prefix);
    const char *labels[] = {"ok", "input", "identity", "geometry", "fixed", "too-small", "handoff"};
    if ((unsigned)status >= sizeof(labels) / sizeof(*labels)) return 4;
    printf("%s %llu %llu %llu %llu\n", labels[status],
           (unsigned long long)(ok ? prefix.end : 0),
           (unsigned long long)result.main_end_4k, (unsigned long long)result.main_end_16k,
           (unsigned long long)result.high_excluded);
    return 0;
}
