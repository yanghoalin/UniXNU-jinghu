// SPDX-License-Identifier: MIT
#include "jh_internal.h"

uint16_t jh_u16(const uint8_t *p) {
    return (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
}

static int16_t signed_le16(const uint8_t *p) {
    uint16_t u = jh_u16(p);
    return (int16_t)(u < 32768u ? (int32_t)u : (int32_t)u - 65536);
}

int jh_sum_ok(const uint8_t *p, size_t size) {
    uint16_t sum = 0;
    for (size_t i = 0; i < size; ++i)
        sum = (uint16_t)(sum + p[i]);
    return sum == jh_u16(p + size);
}

static int is_pen(uint8_t tag) {
    unsigned type = tag & 15u;
    return type == 1 || type == 3;
}

static jh_xy coordinates(const uint8_t *point) {
    return (jh_xy){jh_u16(point + 2), jh_u16(point + 4)};
}

static int in_bounds(jh_xy raw) {
    return raw.x < JH_X_COUNT && raw.y < JH_Y_COUNT;
}

jh_status jh_thp_length(const uint8_t *p, size_t n, size_t *needed) {
    if (!p || !needed)
        return JH_BAD_ARGUMENT;
    if (n < JH_THP_HEAD)
        return JH_SHORT;
    if (!jh_sum_ok(p, JH_THP_HEAD - JH_SUM))
        return JH_CHECKSUM;
    if (!(p[0] & 0x80))
        return JH_UNSUPPORTED;
    size_t size = jh_u16(p + 3);
    if (size < JH_THP_HEAD || size > JH_THP_LIMIT)
        return JH_LENGTH;
    *needed = size;
    return JH_OK;
}

jh_status jh_extent(const uint8_t *p, size_t n, size_t *needed) {
    if (!p || !needed)
        return JH_BAD_ARGUMENT;
    if (n < JH_HEAD)
        return JH_SHORT;
    if (!jh_sum_ok(p, JH_HEAD - JH_SUM))
        return JH_CHECKSUM;
    // Drop request/gesture packets even when the coordinate-ready bit is set.
    if ((p[0] & 0xe0u) != 0x80u)
        return JH_UNSUPPORTED;
    unsigned count = p[2] & 15u;
    if (count > JH_POINTS)
        return JH_COUNT;
    if (!count) {
        *needed = JH_HEAD;
        return JH_OK;
    }
    if (n == JH_HEAD)
        return JH_SHORT;
    int pen = is_pen(p[JH_HEAD]);
    if (pen && count > 2)
        return JH_COUNT;
    *needed = JH_HEAD + (pen ? JH_PEN_DATA : count * JH_CONTACT) + JH_SUM;
    return JH_OK;
}

jh_status jh_decode(const uint8_t *p, size_t n, jh_frame *out) {
    if (!out)
        return JH_BAD_ARGUMENT;
    size_t needed = 0;
    jh_status rc = jh_extent(p, n, &needed);
    if (rc != JH_OK)
        return rc;
    if (n < needed)
        return JH_SHORT;
    const uint8_t *data = p + JH_HEAD;
    unsigned count = p[2] & 15u;
    if (count && !jh_sum_ok(data, needed - JH_HEAD - JH_SUM))
        return JH_CHECKSUM;
    int pen = count && is_pen(data[0]);
    uint16_t mask = 0;
    // Validate the complete packet before updating any state.
    if (pen) {
        if (!in_bounds(coordinates(data)) || jh_u16(data + 6) > 8192u)
            return JH_COORDINATE;
    } else {
        for (unsigned i = 0; i < count; ++i) {
            const uint8_t *pt = data + i * JH_CONTACT;
            unsigned id = pt[0] >> 4;
            if (id >= JH_POINTS || (mask & (1u << id)))
                return JH_SLOT;
            if (is_pen(pt[0]))
                return JH_UNSUPPORTED;
            if (!in_bounds(coordinates(pt)))
                return JH_COORDINATE;
            mask |= (uint16_t)(1u << id);
        }
    }
    out->active = mask;
    out->kind = JH_FINGERS;
    for (unsigned i = 0; i < JH_POINTS; ++i)
        out->finger[i] = (jh_contact){{0, 0}, 0};
    out->pen = (jh_pen){{0, 0}, 0, 0, 0, 0};
    if (pen) {
        out->kind = (data[0] & 15u) == 1 ? JH_HOVER : JH_PEN;
        out->pen = (jh_pen){coordinates(data), jh_u16(data + 6), signed_le16(data + 8),
                            signed_le16(data + 10), (uint8_t)((p[3] >> 1) & 3u)};
    } else {
        for (unsigned i = 0; i < count; ++i) {
            const uint8_t *pt = data + i * JH_CONTACT;
            out->finger[pt[0] >> 4] = (jh_contact){coordinates(pt), jh_u16(pt + 6)};
        }
    }
    return JH_OK;
}

jh_delta jh_changes(const jh_frame *prev, const jh_frame *now) {
    uint16_t a = prev->active, b = now->active;
    return (jh_delta){(uint16_t)(b & ~a), (uint16_t)(a & b), (uint16_t)(a & ~b),
                      (uint8_t)(prev->kind != JH_FINGERS && now->kind == JH_FINGERS)};
}

jh_status jh_pixel(jh_xy raw, jh_rotation rot, jh_xy *out) {
    if (!out)
        return JH_BAD_ARGUMENT;
    if (!in_bounds(raw))
        return JH_COORDINATE;
    uint16_t x = raw.x / JH_SCALE, y = raw.y / JH_SCALE;
    uint16_t inv_x = JH_X_COUNT / JH_SCALE - 1 - x;
    uint16_t inv_y = JH_Y_COUNT / JH_SCALE - 1 - y;
    switch (rot) {
    case JH_0:
        *out = (jh_xy){x, y};
        break;
    case JH_90:
        *out = (jh_xy){inv_y, x};
        break;
    case JH_180:
        *out = (jh_xy){inv_x, inv_y};
        break;
    case JH_270:
        *out = (jh_xy){y, inv_x};
        break;
    default:
        return JH_BAD_ARGUMENT;
    }
    return JH_OK;
}
