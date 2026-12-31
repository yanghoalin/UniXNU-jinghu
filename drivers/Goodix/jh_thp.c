// SPDX-License-Identifier: MIT
// Integer-only O80 matrix processing. Geometry, calibration and thresholds are
// cross-checked with jinghu-linux and the PaeoniaOS port (see docs/thp.md).
#include "jh_thp.h"
#include "jh_internal.h"
#include "jh_tlv.h"

enum {
    SCREEN_X = JH_Y_COUNT / JH_SCALE - 1, SCREEN_Y = JH_X_COUNT / JH_SCALE - 1,
    FRACTION = 256, DOWN = 180, KEEP = 100, WEIGHT = 50,
    NEAR_PX = 170, SAME_PX = 94
};

_Static_assert((int)JH_MATRIX_END <= (int)JH_THP_LIMIT, "Invalid O80 layout");

void jh_thp_reset(jh_thp *s) {
    if (s)
        __builtin_memset(s, 0, sizeof(*s));
}

static int32_t value(const uint8_t *matrix, unsigned index) {
    int32_t v = jh_u16(matrix + 2 * index);
    return v < 32768 ? v : v - 65536;
}

static void calibrate(jh_thp *s, const uint8_t *matrix) {
    for (unsigned i = 0; i < JH_CELLS; ++i)
        s->reference[i] += value(matrix, i);
    if (++s->calibrated == JH_CALIBRATION)
        for (unsigned i = 0; i < JH_CELLS; ++i)
            s->reference[i] = s->reference[i] * FRACTION / JH_CALIBRATION;
}

// A line-wide change is common-mode. Use the upper median of the 76 columns.
static int32_t median(const int32_t *line) {
    int32_t ordered[JH_COLS];
    for (unsigned i = 0; i < JH_COLS; ++i) {
        unsigned j = i;
        while (j && line[i] < ordered[j - 1]) {
            ordered[j] = ordered[j - 1];
            --j;
        }
        ordered[j] = line[i];
    }
    return ordered[JH_COLS / 2];
}

static int32_t detrend(jh_thp *s, const uint8_t *matrix) {
    int32_t high = 0, low = 0;
    for (unsigned first = 0; first < JH_CELLS; first += JH_COLS) {
        for (unsigned i = first; i < first + JH_COLS; ++i)
            s->signal[i] = s->reference[i] / FRACTION - value(matrix, i);
        int32_t common = median(s->signal + first);
        for (unsigned i = first; i < first + JH_COLS; ++i) {
            int32_t strength = (s->signal[i] -= common);
            if (strength > high) high = strength;
            if (strength < low) low = strength;
        }
    }
    if (high < 70) {
        int32_t divisor = low < -DOWN ? 7 : 50;
        for (unsigned i = 0; i < JH_CELLS; ++i)
            s->reference[i] += (value(matrix, i) * FRACTION - s->reference[i]) / divisor;
    }
    return high;
}

static unsigned distance(jh_xy a, jh_xy b) {
    int x = (int)a.x - b.x, y = (int)a.y - b.y;
    return (unsigned)(x * x + y * y);
}

// Treat a plateau as one peak. A two-cell neighbourhood provides a weighted
// centre without any floating point or SIMD in the kernel.
static int centre(const int32_t *signal, unsigned index, jh_xy *point) {
    int y = (int)(index / JH_COLS), x = (int)(index % JH_COLS);
    uint64_t total = 0, sum_x = 0, sum_y = 0;
    for (int r = y - 2; r <= y + 2; ++r) {
        if ((unsigned)r >= JH_ROWS) continue;
        for (int c = x - 2; c <= x + 2; ++c) {
            if ((unsigned)c >= JH_COLS) continue;
            unsigned i = (unsigned)(r * JH_COLS + c);
            int32_t v = signal[i];
            if (r >= y - 1 && r <= y + 1 && c >= x - 1 && c <= x + 1 &&
                (v > signal[index] || (v == signal[index] && i < index)))
                return 0;
            if (v > WEIGHT) {
                total += (unsigned)v;
                sum_x += (unsigned)v * (unsigned)c;
                sum_y += (unsigned)v * (unsigned)(JH_ROWS - 1 - r);
            }
        }
    }
    uint64_t dx = total * (JH_COLS - 1), dy = total * (JH_ROWS - 1);
    point->x = (uint16_t)((sum_x * SCREEN_X + dx / 2) / dx);
    point->y = (uint16_t)((sum_y * SCREEN_Y + dy / 2) / dy);
    return 1;
}

typedef struct {
    jh_xy screen;
    int32_t strength;
} peak;

// Keep at most ten independent, strongest contacts. Do not let an early weak
// peak take precedence over a later finger.
static unsigned find_peaks(const jh_thp *s, peak *points) {
    unsigned count = 0;
    for (unsigned i = 0; i < JH_CELLS; ++i) {
        int32_t strength = s->signal[i];
        jh_xy position;
        if (strength < KEEP || !centre(s->signal, i, &position)) continue;
        unsigned replace = count;
        for (unsigned j = 0; j < count; ++j) {
            if (distance(position, points[j].screen) < SAME_PX * SAME_PX) {
                replace = j;
                break;
            }
            if (count == JH_POINTS && (replace == count || points[j].strength < points[replace].strength))
                replace = j;
        }
        if (replace < count && strength <= points[replace].strength) continue;
        if (replace == count) ++count;
        points[replace] = (peak){position, strength};
    }
    return count;
}

static uint16_t smooth(uint16_t old, uint16_t next, unsigned percent) {
    return (uint16_t)((old * (100 - percent) + next * percent + 50) / 100);
}

// Match the nearest available pair globally before allocating any new slot.
static void track(jh_thp *s, const peak *points, unsigned n, jh_frame *out) {
    unsigned claimed = 0, matched = 0;
    for (;;) {
        unsigned best = NEAR_PX * NEAR_PX, slot = JH_POINTS, which = n;
        for (unsigned i = 0; i < JH_POINTS; ++i) {
            if (!s->tracks[i].seen || (matched & (1u << i))) continue;
            for (unsigned j = 0; j < n; ++j) {
                if (claimed & (1u << j)) continue;
                unsigned d = distance(s->tracks[i].screen, points[j].screen);
                if (d < best) {
                    best = d;
                    slot = i;
                    which = j;
                }
            }
        }
        if (slot == JH_POINTS) break;
        jh_track *t = s->tracks + slot;
        jh_xy next = points[which].screen;
        unsigned alpha = best > 24 * 24 ? 85 : best > 6 * 6 ? 50 : 25;
        t->screen.x = smooth(t->screen.x, next.x, alpha);
        t->screen.y = smooth(t->screen.y, next.y, alpha);
        t->absent = 0;
        t->seen = 2;
        claimed |= 1u << which;
        matched |= 1u << slot;
    }
    for (unsigned i = 0; i < JH_POINTS; ++i) {
        jh_track *t = s->tracks + i;
        if (t->seen && !(matched & (1u << i)) && (t->seen == 1 || ++t->absent >= 2))
            *t = (jh_track){0};
        if (t->seen == 2) {
            // Existing coordinate reports use a portrait origin in tenths of a pixel.
            out->active |= (uint16_t)(1u << i);
            out->finger[i].raw = (jh_xy){(uint16_t)((SCREEN_Y - t->screen.y) * JH_SCALE),
                                        (uint16_t)(t->screen.x * JH_SCALE)};
        }
    }
    for (unsigned j = 0; j < n; ++j) {
        if ((claimed & (1u << j)) || points[j].strength < DOWN) continue;
        for (unsigned i = 0; i < JH_POINTS; ++i) {
            if (s->tracks[i].seen) continue;
            s->tracks[i] = (jh_track){points[j].screen, 1, 0};
            break;
        }
    }
}

static jh_status consume_matrix(jh_thp *s, const uint8_t *matrix, jh_frame *out) {
    *out = (jh_frame){.kind = JH_FINGERS};
    if (s->calibrated < JH_CALIBRATION) {
        calibrate(s, matrix);
        return JH_OK;
    }
    if (detrend(s, matrix) < KEEP) {
        track(s, NULL, 0, out);
        return JH_OK;
    }
    peak points[JH_POINTS];
    unsigned count = find_peaks(s, points);
    if (count >= 8) {
        for (unsigned i = 0; i < count; ++i) {
            if (points[i].strength > 2000) {
                jh_thp_reset(s);
                return JH_OK;
            }
        }
    }
    track(s, points, count, out);
    return JH_OK;
}

static jh_status checked_frame(jh_thp *s, jh_view payload, jh_frame *out) {
    if (!s || !out || s->calibrated > JH_CALIBRATION) return JH_BAD_ARGUMENT;
    size_t length = 0;
    jh_status status = jh_thp_length(payload.data, payload.size, &length);
    if (status != JH_OK) return status;
    return length == payload.size ? JH_OK : JH_LENGTH;
}

jh_status jh_thp_feed(jh_thp *s, jh_view payload, jh_frame *out) {
    jh_status status = checked_frame(s, payload, out);
    if (status != JH_OK) return status;
    if (payload.size < JH_MATRIX_END) return JH_LENGTH;
    return consume_matrix(s, payload.data + JH_MATRIX, out);
}

jh_status jh_thp_feed_tlv(jh_thp *s, jh_view payload, jh_frame *out) {
    jh_status status = checked_frame(s, payload, out);
    if (status != JH_OK) return status;
    const uint8_t *matrix = NULL;
    status = jh_mutual_matrix(payload, &matrix);
    if (status != JH_OK) return status;
    return consume_matrix(s, matrix, out);
}
