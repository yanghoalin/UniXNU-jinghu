// SPDX-License-Identifier: MIT
// The reference marks pixels directly and does not use interval merging.
#include "jh_damage.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef NDEBUG
#error Assertions required
#endif

static uint8_t codes[JH_CODES];

static int convert(void *skip, struct jh_job *job) {
    for (unsigned n = JH_BANDS; n > 0; --n)
        if (!skip || *(const unsigned *)skip != n - 1)
            assert(jh_render_band(job, n - 1));
    return 1;
}

static void paint(jh_render *r, uint8_t *input, uint32_t *reference, O80Rect rect) {
    for (unsigned y = rect.y; y < rect.y + rect.height; ++y) {
        for (unsigned x = rect.x; x < rect.x + rect.width; ++x) {
            input[y * r->source_pitch + 8 * x + 1] = 0x3c;
            reference[y * r->destination.pitch / 4 + x] = 0xffff0000u;
        }
    }
}

static void exercise(unsigned w, unsigned h, unsigned pitch) {
    const size_t bytes = (size_t)h * pitch * 4;
    const size_t length = (size_t)h * w * 8;
    uint8_t *input = calloc(length, 1);
    uint32_t *scratch = malloc(length / 2), *screen = malloc(bytes), *ref = malloc(bytes);
    assert(input && scratch && screen && ref);
    memset(screen, 0x5c, bytes);
    memset(ref, 0x5c, bytes);
    for (unsigned y = 0; y < h; ++y)
        for (unsigned x = 0; x < w; ++x)
            ref[y * pitch + x] = 0xff000000u;

    jh_update u = {
        .frame = {w, h, input, 8 * w, length, codes,
                  {(uint8_t *)scratch, w * 4, length / 2}, {(uint8_t *)screen, pitch * 4, bytes}},
        .epoch = 1, .current = 1, .flags = O80_COPY_READY | O80_DAMAGE_COMPLETE
    };
    jh_presenter surface = {0};
    assert(jh_present_changes(&surface, &u, convert, NULL));
    assert(surface.copied.kind == O80_FULL && surface.copied.pixels == (uint64_t)w * h);
    assert(memcmp(screen, ref, bytes) == 0);
    u.previous = 1;
    assert(jh_present_changes(&surface, &u, convert, NULL));
    assert(surface.copied.kind == O80_SKIP && surface.copied.pixels == 0);

    O80Rect changes[] = {{20, 21, 40, 50}, {40, 31, 40, 20}, {20, 21, 40, 50}, {w - 1, h - 1, 1, 1}};
    u.changes = changes;
    u.count = 4;
    u.current = 2;
    input[8 * 20 + 21 * u.frame.source_pitch + 1] = 0x3c;
    unsigned skip = 3;
    assert(!jh_present_changes(&surface, &u, convert, &skip));
    assert(surface.history.token == 1 && surface.copied.kind == O80_SKIP && !memcmp(screen, ref, bytes));
    changes[3].width = 2;
    assert(!jh_present_changes(&surface, &u, convert, NULL));
    assert(surface.history.token == 1 && !memcmp(screen, ref, bytes));
    changes[3].width = 1;
    u.flags = 0;
    assert(!jh_present_changes(&surface, &u, convert, NULL));
    u.flags = O80_COPY_READY | O80_DAMAGE_COMPLETE;
    u.frame.staging.data++;
    assert(!jh_present_changes(&surface, &u, convert, NULL));
    u.frame.staging.data--;

    for (unsigned i = 0; i < u.count; ++i) paint(&u.frame, input, ref, changes[i]);
    assert(jh_present_changes(&surface, &u, convert, NULL));
    assert(!memcmp(screen, ref, bytes));
    assert(surface.copied.kind == O80_PARTIAL && surface.copied.pixels == 2401 && surface.copied.rows == 51);
    printf("PASS O80Blit %ux%u full=%u partial=%llu skip=0 bytes, visible pixels and padding verified\n",
           w, h, w * h * 4, (unsigned long long)surface.copied.pixels * 4);

    // Reject stale commits. Replace the entire frame on epoch or history loss.
    u.current = 1;
    assert(!jh_present_changes(&surface, &u, convert, NULL));
    assert(surface.history.token == 2 && !memcmp(screen, ref, bytes));
    u.current = 3;
    paint(&u.frame, input, ref, (O80Rect){0, 0, 3, 1});
    assert(jh_present_changes(&surface, &u, convert, NULL));
    assert(surface.copied.kind == O80_FULL && !memcmp(screen, ref, bytes));
    u.previous = 3;
    u.current = 4;
    u.epoch++;
    paint(&u.frame, input, ref, (O80Rect){4, 0, 1, 1});
    assert(jh_present_changes(&surface, &u, convert, NULL));
    assert(surface.copied.kind == O80_FULL && !memcmp(screen, ref, bytes));
    free(input);
    free(scratch);
    free(screen);
    free(ref);
}

int main(void) {
    codes[0x3c00] = 255;
    exercise(3200, 2136, 3200);
    exercise(2136, 3200, 2144);
    return 0;
}
