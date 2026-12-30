// SPDX-License-Identifier: MIT
#include "window.h"

static void save_run(jh_window *best, uint64_t start, uint64_t end, uint64_t bias) {
    if (start > UINT64_MAX - JH_BLOCK_MASK)
        return;
    // Match AllocateWindow: round the descriptor up first, then add the offset.
    uint64_t aligned = ((start + JH_BLOCK_MASK) & ~JH_BLOCK_MASK) + bias;
    if (end <= aligned)
        return;
    best->runs++;
    if (end - aligned > best->length) {
        best->start = aligned;
        best->length = end - aligned;
    }
}

int jh_largest(jh_region *map, size_t n, jh_region limits, uint64_t bias, jh_window *result) {
    if (!map || !result || !n || n > 2048 || limits.start >= limits.end ||
        bias > JH_BLOCK_MASK || (bias & 4095))
        return 0;
    for (size_t i = 0; i < n; ++i) {
        jh_region r = map[i];
        if (r.start >= r.end || ((r.start | r.end) & 4095))
            return 0;
        size_t j = i;
        while (j && map[j - 1].start > r.start) {
            map[j] = map[j - 1];
            --j;
        }
        map[j] = r;
    }
    jh_window best = {0, 0, 0};
    uint64_t lo = 0, hi = 0;
    for (size_t i = 0; i < n; ++i) {
        if (i && map[i - 1].end > map[i].start)
            return 0;
        if (!map[i].conventional)
            continue;
        uint64_t start = map[i].start > limits.start ? map[i].start : limits.start;
        uint64_t end = map[i].end < limits.end ? map[i].end : limits.end;
        if (start >= end)
            continue;
        if (start != hi || lo == hi) {
            save_run(&best, lo, hi, bias);
            lo = start;
        }
        hi = end;
    }
    save_run(&best, lo, hi, bias);
    *result = best;
    return 1;
}
