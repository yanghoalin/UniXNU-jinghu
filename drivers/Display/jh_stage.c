// SPDX-License-Identifier: MIT
// RGBA16F (encoded channels) to opaque BGRA8. Ordinary memory only.
#include "jh_coverage.h"

struct jh_job {
    jh_render frame;
    unsigned claimed, finished, rejected;
    const jh_coverage *coverage;
    unsigned converted[JH_BANDS];
};

typedef struct {
    uintptr_t lo, hi;
} span;

static int extent(span *out, const uint8_t *data, size_t pitch, size_t length,
                  size_t row, unsigned height) {
    if (!data || !height || pitch < row || length < row || height - 1 > (length - row) / pitch)
        return 0;
    size_t used = pitch * (height - 1) + row;
    uintptr_t lo = (uintptr_t)data;
    if (used > UINTPTR_MAX - lo)
        return 0;
    out->lo = lo;
    out->hi = lo + used;
    return 1;
}

static int disjoint(const jh_render *r) {
    unsigned w = r->width, h = r->height;
    if (!((w == 3200 && h == 2136) || (w == 2136 && h == 3200)))
        return 0;
    span areas[4];
    if (!extent(areas, r->rgba16, r->source_pitch, r->source_length, 8 * w, h) ||
        !extent(areas + 1, r->staging.data, r->staging.pitch, r->staging.length, 4 * w, h) ||
        !extent(areas + 2, r->destination.data, r->destination.pitch, r->destination.length, 4 * w, h) ||
        !extent(areas + 3, r->codes, JH_CODES, JH_CODES, JH_CODES, 1))
        return 0;
    for (unsigned i = 1; i < 4; ++i)
        for (unsigned j = 0; j < i; ++j)
            if (areas[i].lo < areas[j].hi && areas[j].lo < areas[i].hi)
                return 0;
    return 1;
}

int jh_make_codes(uint8_t codes[JH_CODES], const uint16_t thresholds[255]) {
    if (!codes || !thresholds || !thresholds[0] || thresholds[254] > 0x3c00)
        return 0;
    for (unsigned i = 1; i < 255; ++i)
        if (thresholds[i] <= thresholds[i - 1])
            return 0;
    unsigned level = 0;
    for (unsigned bits = 0; bits < JH_CODES; ++bits) {
        if (level < 255 && thresholds[level] == bits)
            ++level;
        codes[bits] = bits <= 0x7c00 ? (uint8_t)level : 0;
    }
    return 1;
}

static uint8_t channel(const uint8_t *codes, const uint8_t *p) {
    return codes[p[0] | ((unsigned)p[1] << 8)];
}

static int valid_windows(const jh_coverage *plan, const jh_render *r) {
    if (!plan) return 1;
    if (plan->count > JH_MAX_WINDOWS) return 0;
    unsigned left = 0;
    for (unsigned i = 0; i < plan->count; ++i) {
        jh_window w = plan->windows[i];
        if (w.left < left || w.left >= w.right || w.right > r->width ||
            w.top >= w.bottom || w.bottom > r->height)
            return 0;
        left = w.left;
    }
    return 1;
}

static void convert_row(const jh_render *r, unsigned y, unsigned left, unsigned right) {
    const uint8_t *s = r->rgba16 + y * r->source_pitch + left * 8u;
    uint8_t *p = r->staging.data + y * r->staging.pitch + left * 4u;
    for (unsigned x = left; x < right; ++x, s += 8, p += 4) {
        p[0] = channel(r->codes, s + 4);
        p[1] = channel(r->codes, s + 2);
        p[2] = channel(r->codes, s);
        p[3] = 255;
    }
}

static unsigned convert_windows(const jh_render *r, const jh_coverage *plan, unsigned y) {
    // Every earlier interval starts at or to the left of the next one.
    // Trim only its already converted prefix, preserving gaps on this row.
    unsigned pixels = 0, cursor = 0;
    for (unsigned i = 0; i < plan->count; ++i) {
        jh_window w = plan->windows[i];
        if (y < w.top || y >= w.bottom || w.right <= cursor) continue;
        unsigned first = w.left > cursor ? w.left : cursor;
        convert_row(r, y, first, w.right);
        pixels += w.right - first;
        cursor = w.right;
    }
    return pixels;
}

int jh_render_band(struct jh_job *job, unsigned index) {
    if (!job)
        return 0;
    if (index >= JH_BANDS ||
        (__atomic_fetch_or(&job->claimed, 1u << index, __ATOMIC_RELAXED) & (1u << index))) {
        __atomic_store_n(&job->rejected, 1, __ATOMIC_RELEASE);
        return 0;
    }
    const jh_render *r = &job->frame;
    unsigned begin = r->height * index / JH_BANDS;
    unsigned end = r->height * (index + 1) / JH_BANDS;
    unsigned pixels = 0;
    if (!job->coverage) {
        for (unsigned y = begin; y < end; ++y)
            convert_row(r, y, 0, r->width);
        pixels = (end - begin) * r->width;
    } else if (job->coverage->count) {
        for (unsigned y = begin; y < end; ++y)
            pixels += convert_windows(r, job->coverage, y);
    }
    job->converted[index] = pixels;
    __atomic_fetch_or(&job->finished, 1u << index, __ATOMIC_RELEASE);
    return 1;
}

int jh_prepare_pass(jh_pass *pass, jh_dispatch dispatch, void *context) {
    if (!pass || !pass->frame || !dispatch || !disjoint(pass->frame) ||
        !valid_windows(pass->coverage, pass->frame))
        return 0;
    struct jh_job job = {.frame = *pass->frame, .coverage = pass->coverage};
    if (!dispatch(context, &job) || __atomic_load_n(&job.rejected, __ATOMIC_ACQUIRE) ||
        __atomic_load_n(&job.finished, __ATOMIC_ACQUIRE) != (1u << JH_BANDS) - 1)
        return 0;
    pass->converted = 0;
    for (unsigned i = 0; i < JH_BANDS; ++i)
        pass->converted += job.converted[i];
    return 1;
}

int jh_prepare_frame(const jh_render *request, jh_dispatch dispatch, void *context) {
    jh_pass pass = {.frame = request};
    return jh_prepare_pass(&pass, dispatch, context);
}

int jh_stage_frame(const jh_render *request, jh_dispatch dispatch, void *context) {
    if (!request)
        return 0;
    const jh_render frame = *request;
    const jh_render *r = &frame;
    if (!jh_prepare_frame(r, dispatch, context))
        return 0;
    for (unsigned y = 0; y < r->height; ++y)
        __builtin_memcpy(r->destination.data + y * r->destination.pitch,
                         r->staging.data + y * r->staging.pitch, r->width * 4u);
    return 1;
}
