// SPDX-License-Identifier: MIT
// Synthetic matrices only. No touch device, recorded input or platform APIs.
#include "jh_thp.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef NDEBUG
#error Assertions required
#endif
#ifdef JH_REFERENCE_THP
#include "jinghu_thp_decode.h"
static struct thp_decoder peer;
static int16_t samples[THP_CELLS];
static unsigned compared;
#endif

static jh_thp state;
static jh_frame last;
static jh_workspace scratch;
static uint8_t ring[12288], *const bytes = ring + 24;
static unsigned transfers;

static void le16(uint8_t *p, unsigned n) {
    p[0] = (uint8_t)n;
    p[1] = (uint8_t)(n >> 8);
}

static void header(unsigned length) {
    bytes[0] = 0x80;
    le16(bytes + 3, length);
    unsigned sum = 0;
    for (unsigned i = 0; i < JH_THP_HEAD - JH_SUM; ++i) sum += bytes[i];
    le16(bytes + JH_THP_HEAD - JH_SUM, sum);
}

static void cell(unsigned row, unsigned col, int n) {
    assert(row < JH_ROWS && col < JH_COLS);
    le16(bytes + JH_MATRIX + 2 * (row * JH_COLS + col), (uint16_t)n);
}

static int simulated(void *ctx, const uint8_t *tx, uint8_t *rx, size_t n) {
    assert(ctx == bytes && tx[0] == 0xf1 && n >= JH_PREFIX);
    assert(n - JH_PREFIX == ((transfers++ % 2 == 0) ? JH_THP_HEAD : JH_THP_LIMIT));
    memcpy(rx + JH_PREFIX, ctx, n - JH_PREFIX);
    return 0;
}

static jh_xy pixel(unsigned i) {
    jh_xy result;
    assert(last.active & (1u << i));
    assert(jh_pixel(last.finger[i].raw, JH_270, &result) == JH_OK);
    return result;
}

static jh_delta tick(void) {
    const jh_info info = {.frame_address = 1, .frame_header = JH_THP_HEAD};
    jh_view raw = {0};
    jh_frame before = last;
    assert(jh_poll((jh_bus){simulated, bytes}, &info, JH_MODE_THP, &scratch, NULL, &raw) == JH_OK);
    assert(jh_thp_feed(&state, raw, &last) == JH_OK);
    assert(last.kind == JH_FINGERS);
#ifdef JH_REFERENCE_THP
    // The reference takes a Linux ring slot. Our feed takes only its Goodix payload.
    assert(thp_unpack(ring, samples) == 0);
    thp_decode(&peer, samples);
    unsigned used = 0, count = 0;
    for (unsigned i = 0; i < JH_POINTS; ++i) {
        if (!(last.active & (1u << i))) continue;
        ++count;
        jh_xy p = pixel(i);
        unsigned j = 0;
        while (j < MAX_SLOTS) {
            const struct slot_state *s = peer.slots + j;
            if (s->confirmed && !(used & (1u << j)) &&
                abs(s->out_x - p.x) <= 1 && abs(s->out_y - p.y) <= 1) break;
            ++j;
        }
        assert(j < MAX_SLOTS);
        used |= 1u << j;
    }
    assert(count == (unsigned)peer.active_slots);
    ++compared;
#endif
    return jh_changes(&before, &last);
}

static void baseline(void) {
    jh_thp_reset(&state);
    memset(&last, 0, sizeof(last));
    memset(ring, 0, sizeof(ring));
    header(JH_THP_LIMIT);
#ifdef JH_REFERENCE_THP
    thp_reset(&peer);
#endif
    for (unsigned i = 0; i < JH_CALIBRATION; ++i) {
        assert(!tick().down && !last.active);
        assert(state.calibrated == i + 1);
    }
}

static void corners(void) {
    for (unsigned i = 0; i < 4; ++i) {
        unsigned x = i & 1 ? JH_COLS - 1 : 0;
        unsigned y = i & 2 ? JH_ROWS - 1 : 0;
        baseline();
        cell(y, x, -310);
        assert(!tick().down && !last.active);
        assert(tick().down == 1 && last.active == 1);
        jh_xy p = pixel(0);
        assert(p.x == (x ? 3199 : 0) && p.y == (y ? 0 : 2135));
        cell(y, x, 0);
        assert(tick().held == 1 && tick().up == 1 && !last.active);
    }
}

static void gestures(void) {
    baseline();
    for (unsigned i = 0; i < JH_COLS; ++i) cell(7, i, -1100);
    assert(!tick().down && !tick().down);
    for (unsigned i = 0; i < 10; ++i) cell(12, 7 * i, -310);
    assert(!tick().down && tick().down == 0x3ff);
    assert(pixel(0).x == 0);
    for (unsigned c = 1; c <= 3; ++c) {
        cell(12, c - 1, 0);
        cell(12, c, -310);
        assert(tick().held == 0x3ff && pixel(0).x > 30 * c);
    }
    for (unsigned i = 0; i < 10; ++i) cell(12, i ? 7 * i : 3, 0);
    assert(tick().held == 0x3ff && tick().up == 0x3ff);
    baseline();
    cell(8, 23, -155);
    assert(!tick().down && !tick().down);
    cell(8, 23, -310);
    assert(!tick().down && tick().down == 1);
    cell(8, 23, -110);
    assert(tick().held == 1);
    cell(8, 23, 0);
    assert(tick().held == 1);
    cell(8, 23, -300);
    assert(tick().held == 1);
}

static void noisy_path(void) {
    baseline();
    // A moving two-cell peak on top of a changing bias per scan line. The
    // centre is deliberately fractional, including the very last column.
    for (unsigned k = 0; k < 75; ++k) {
        for (unsigned r = 0; r < JH_ROWS; ++r) {
            int bias = (int)((19 * r + 37 * k) % 511) - 255;
            for (unsigned c = 0; c < JH_COLS; ++c)
                cell(r, c, bias - (r == 23 ? (c == k ? 350 : c == k + 1 ? 140 : 0) : 0));
        }
        jh_delta d = tick();
        if (!k) assert(!last.active);
        else {
            assert(last.active == 1 && (k == 1 ? d.down : d.held) == 1);
            assert(abs((int)pixel(0).x - (int)(k * 3199 / 75)) <= 14);
        }
    }
}

static void malformed(void) {
    static jh_thp saved;
    saved = state;
    jh_frame prior = last;
    for (unsigned i = 0; i < JH_THP_LIMIT; ++i)
        assert(jh_thp_feed(&state, (jh_view){bytes, i}, &last) != JH_OK);
    header(JH_MATRIX_END - 1);
    assert(jh_thp_feed(&state, (jh_view){bytes, JH_MATRIX_END - 1}, &last) == JH_LENGTH);
    header(JH_THP_LIMIT);
    bytes[1] ^= 1;
    assert(jh_thp_feed(&state, (jh_view){bytes, JH_THP_LIMIT}, &last) == JH_CHECKSUM);
    assert(!memcmp(&state, &saved, sizeof(saved)) && !memcmp(&prior, &last, sizeof(last)));
    bytes[1] ^= 1;
    header(JH_MATRIX_END);
    assert(jh_thp_feed(&state, (jh_view){bytes, JH_MATRIX_END}, &last) == JH_OK);
}

static void resume(void) {
    baseline();
    for (unsigned i = 0; i < 10; ++i) cell(11, 7 * i, -300);
    assert(!tick().down && tick().down == 0x3ff);
    jh_frame before = last;
    for (unsigned i = 0; i < 10; ++i) cell(11, 7 * i, -5000);
    // Our controller-independent path combines the worker saturation reset with decoding.
    assert(jh_thp_feed(&state, (jh_view){bytes, JH_THP_LIMIT}, &last) == JH_OK);
    assert(!state.calibrated && !last.active && jh_changes(&before, &last).up == 0x3ff);
    memset(bytes + JH_MATRIX, 0, 2 * JH_CELLS);
    for (unsigned i = 0; i < JH_CALIBRATION; ++i)
        assert(jh_thp_feed(&state, (jh_view){bytes, JH_THP_LIMIT}, &last) == JH_OK && !last.active);
    assert(state.calibrated == JH_CALIBRATION);
    for (unsigned i = 0; i < JH_CELLS; ++i) cell(i / JH_COLS, i % JH_COLS, INT16_MIN);
    assert(jh_thp_feed(&state, (jh_view){bytes, JH_THP_LIMIT}, &last) == JH_OK && !last.active);
    jh_thp_reset(&state);
    assert(!state.calibrated);
}

int main(void) {
    corners();
    gestures();
    noisy_path();
    malformed();
    resume();
#ifdef JH_REFERENCE_THP
    printf("PASS PaeoniaOS O80 differential frames=%u (contact sets within one pixel)\n", compared);
#endif
    printf("PASS O80 THP corners, noise, ten slots, drag, reset, bounds; simulated reads=%u\n", transfers);
    return 0;
}
