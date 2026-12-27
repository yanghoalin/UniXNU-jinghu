// SPDX-License-Identifier: MIT
#include "jh_internal.h"

// Packed O80 layout. Five variable-length frequency lists precede the
// controller metadata, so hard-coded register addresses are not portable.
enum {
    TABLES = 32,
    MISC_BYTES = 124,
    OTHER_BYTES = 18,
    FIXED_TAIL = MISC_BYTES + OTHER_BYTES + JH_SUM
};

static uint32_t u32(const uint8_t *p) {
    return (uint32_t)jh_u16(p) | ((uint32_t)jh_u16(p + 2) << 16);
}

jh_status jh_info_decode(const uint8_t *p, size_t n, jh_info *out) {
    static const uint8_t limits[] = {5, 10, 10, 10, 8};
    if (!p || !out)
        return JH_BAD_ARGUMENT;
    if (n < TABLES + sizeof(limits) + FIXED_TAIL)
        return JH_SHORT;
    if (n >= JH_INFO_LIMIT || jh_u16(p) != n)
        return JH_LENGTH;
    if (!jh_sum_ok(p, n - JH_SUM))
        return JH_CHECKSUM;
    size_t pos = TABLES;
    for (size_t i = 0; i < sizeof(limits); ++i) {
        if (pos >= n - FIXED_TAIL)
            return JH_SHORT;
        size_t count = p[pos++];
        if (count > limits[i])
            return JH_COUNT;
        pos += 2 * count;
    }
    if (pos > n - FIXED_TAIL)
        return JH_SHORT;
    const uint8_t *misc = p + pos;
    if (!u32(misc) || !u32(misc + 18) || !u32(misc + 44))
        return JH_UNSUPPORTED;
    const uint8_t *other = misc + MISC_BYTES;
    out->config_id = u32(p + 6);
    out->tx_count = p[28];
    out->rx_count = p[29];
    out->frame_address = u32(misc + 24);
    out->frame_header = jh_u16(misc + 28);
    out->touch_address = u32(misc + 44);
    out->touch_header = jh_u16(misc + 48);
    out->point_bytes = jh_u16(misc + 50);
    out->max_x = jh_u16(other + 14);
    out->max_y = jh_u16(other + 16);
    return JH_OK;
}

jh_status jh_info_read(jh_bus bus, uint32_t address, jh_workspace *s, jh_info *out) {
    if (!s || !out)
        return JH_BAD_ARGUMENT;
    jh_status status = jh_read_into(bus, address, s->tx, s->rx, 2);
    if (status != JH_OK)
        return status;
    const uint8_t *p = s->rx + JH_PREFIX;
    size_t n = jh_u16(p);
    if (n < TABLES + 5 + FIXED_TAIL || n >= JH_INFO_LIMIT)
        return JH_LENGTH;
    status = jh_read_into(bus, address, s->tx, s->rx, n);
    if (status != JH_OK)
        return status;
    return jh_info_decode(p, n, out);
}

static jh_status raw_read(jh_bus bus, uint32_t address, jh_workspace *s, jh_view *raw) {
    if (!s || !raw)
        return JH_BAD_ARGUMENT;
    jh_status status = jh_read_into(bus, address, s->tx, s->rx, JH_THP_HEAD);
    if (status != JH_OK)
        return status;
    const uint8_t *p = s->rx + JH_PREFIX;
    size_t length = 0;
    status = jh_thp_length(p, JH_THP_HEAD, &length);
    if (status != JH_OK)
        return status;
    uint8_t previous[JH_THP_HEAD];
    for (size_t i = 0; i < JH_THP_HEAD; i++)
        previous[i] = p[i];
    status = jh_read_into(bus, address, s->tx, s->rx, length);
    if (status != JH_OK)
        return status;
    // The controller may have produced the next frame between the two reads.
    // Expose an opaque raw view only if the full header is unchanged.
    for (size_t i = 0; i < JH_THP_HEAD; i++)
        if (previous[i] != p[i])
            return JH_CHANGED;
    raw->data = p;
    raw->size = length;
    return JH_OK;
}

jh_status jh_poll(jh_bus bus, const jh_info *info, jh_mode mode, jh_workspace *s, jh_frame *coordinates,
                  jh_view *raw) {
    if (!info)
        return JH_BAD_ARGUMENT;
    if (mode == JH_MODE_COORDINATE && info->touch_header == JH_HEAD && info->point_bytes == JH_CONTACT)
        return jh_poll_coordinate(bus, info->touch_address, coordinates);
    if (mode == JH_MODE_THP && info->frame_header == JH_THP_HEAD)
        return raw_read(bus, info->frame_address, s, raw);
    return JH_UNSUPPORTED;
}
