// SPDX-License-Identifier: MIT
#ifndef JH_TLV_H
#define JH_TLV_H

#include "jh_thp.h"
#include "jh_internal.h"

// Boot 140 full-frame convention. All offsets are relative to the controller header.
// Call after jh_thp_length and exact size validation. No fallback to a fixed offset.
enum { JH_SUB_HEADER = 4, JH_MUTUAL_HEADER = 12, JH_MAX_SUB = 16 };

static inline int jh_plausible_matrix(const uint8_t *p) {
    uint32_t total = 0;
    unsigned lo = 65535, hi = 0;
    for (unsigned i = 0; i < JH_CELLS; ++i) {
        unsigned n = jh_u16(p + 2 * i);
        if (n < 3000 || n > 25000) return 0;
        if (n < lo) lo = n;
        if (n > hi) hi = n;
        total += n;
    }
    unsigned mean = total / JH_CELLS;
    return lo < hi && mean >= 4000 && mean <= 24000;
}

static inline jh_status jh_mutual_matrix(jh_view frame, const uint8_t **matrix) {
    if (!frame.data || !matrix) return JH_BAD_ARGUMENT;
    if (frame.size < 64 || frame.size > JH_THP_LIMIT) return JH_LENGTH;
    const unsigned count = frame.data[10];
    if (!count || count > JH_MAX_SUB) return JH_COUNT;
    if (frame.size & 1u) return JH_LENGTH;
    const size_t end = frame.size - 4;
    uint32_t sum = 0;
    for (size_t i = 0; i < end; i += 2)
        sum += jh_u16(frame.data + i);
    uint32_t supplied = jh_u16(frame.data + end) | ((uint32_t)jh_u16(frame.data + end + 2) << 16);
    if (sum != supplied) return JH_CHECKSUM;
    const uint8_t *found = NULL;
    size_t offset = JH_THP_HEAD;
    for (unsigned i = 0; i < count; ++i) {
        if (end - offset < JH_SUB_HEADER) return JH_SHORT;
        const uint8_t *sub = frame.data + offset;
        size_t length = jh_u16(sub);
        if (length < JH_SUB_HEADER || length > end - offset) return JH_LENGTH;
        unsigned type = jh_u16(sub + 2);
        if (type == 10 || type == 11) {
            if (found) return JH_COUNT;
            if (length < JH_MUTUAL_HEADER + 2 * JH_CELLS) return JH_SHORT;
            found = sub + JH_MUTUAL_HEADER;
        }
        offset += length;
    }
    if (offset != end) return JH_LENGTH;
    if (!found || !jh_plausible_matrix(found)) return JH_UNSUPPORTED;
    *matrix = found;
    return JH_OK;
}
#endif
