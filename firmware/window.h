// SPDX-License-Identifier: MIT
#ifndef JH_WINDOW_H
#define JH_WINDOW_H

#include <stdint.h>
#include <stddef.h>

typedef struct {
    uint64_t start, end; /* exclusive */
    int conventional;
} jh_region;

typedef struct {
    uint64_t start, length;
    size_t runs;
} jh_window;

// Example from build 52652010688 only. The actual loader uses Kernel.Base.
#define JH_BLOCK_MASK 0x1ffffffULL
#define JH_O80_SAMPLE_BIAS (0xfffffff007004000ULL & JH_BLOCK_MASK)

// Sort caller-owned scratch descriptors, validate the map, and coalesce ONLY
// adjacent conventional memory. No physical memory is read or allocated here.
int jh_largest(jh_region *scratch, size_t count, jh_region limits, uint64_t bias, jh_window *result);
#endif
