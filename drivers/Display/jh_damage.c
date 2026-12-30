// SPDX-License-Identifier: MIT
// Plan from an immutable snapshot. Only hand O80Blit pixels that were converted.
#include "jh_damage.h"
#include "jh_coverage.h"

_Static_assert((unsigned)O80_RECTS <= (unsigned)JH_MAX_WINDOWS, "Window capacity");

static int word_surface(jh_surface s) {
    return (uintptr_t)s.data % _Alignof(uint32_t) == 0 &&
           s.pitch % sizeof(uint32_t) == 0 && s.length % sizeof(uint32_t) == 0 &&
           s.pitch / sizeof(uint32_t) <= 16384;
}

static int snapshot(jh_coverage *plan, O80Rect *rects, const jh_update *u) {
    if (u->frame.width > 3200 || u->frame.height > 3200) return 0;
    for (unsigned i = 0; i < u->count; ++i) {
        O80Rect r = u->changes[i];
        if (!r.width || !r.height || r.x >= u->frame.width || r.y >= u->frame.height ||
            r.width > u->frame.width - r.x || r.height > u->frame.height - r.y)
            return 0;
        rects[i] = r;
        unsigned j = i;
        while (j && plan->windows[j - 1].left > r.x) {
            plan->windows[j] = plan->windows[j - 1];
            --j;
        }
        plan->windows[j] = (jh_window){(uint16_t)r.x, (uint16_t)(r.x + r.width),
                                       (uint16_t)r.y, (uint16_t)(r.y + r.height)};
    }
    plan->count = u->count;
    return 1;
}

// Mirrors only the eligibility rules of the pinned O80Blit revision. Missing
// or inconsistent history requires a full conversion, even on a clean scratch.
static unsigned coverage_kind(const O80Surface *history, const O80Frame *f, const uint32_t *target) {
    int bound = history->target == target && history->epoch == f->epoch && history->token &&
                history->width == f->width && history->height == f->height &&
                history->pitch == f->target_pitch;
    if (bound && f->current < history->token) return 0;
    if (!bound || f->previous != history->token || !(f->flags & O80_DAMAGE_COMPLETE) ||
        (f->flags & O80_FORCE_REPAINT))
        return O80_FULL;
    if (f->current == f->previous) return f->count ? O80_FULL : O80_SKIP;
    return f->count ? O80_PARTIAL : O80_FULL;
}

int jh_present_changes(jh_presenter *output, const jh_update *request,
                       jh_dispatch dispatch, void *context) {
    if (!output || !request || !(request->flags & O80_COPY_READY) ||
        (request->flags & ~(unsigned)(O80_COPY_READY | O80_DAMAGE_COMPLETE | O80_FORCE_REPAINT)) ||
        !request->epoch || !request->current || request->count > O80_RECTS ||
        (request->count && !request->changes))
        return 0;
    const jh_render r = request->frame;
    jh_surface src = r.staging, dst = r.destination;
    O80Rect rects[O80_RECTS];
    jh_coverage plan;
    if (!word_surface(src) || !word_surface(dst) || !snapshot(&plan, rects, request))
        return 0;
    O80Frame blit = {
        .epoch = request->epoch, .previous = request->previous, .current = request->current,
        .width = r.width, .height = r.height,
        .source_pitch = (uint32_t)(src.pitch / sizeof(uint32_t)),
        .target_pitch = (uint32_t)(dst.pitch / sizeof(uint32_t)),
        .flags = request->flags, .count = request->count, .rects = rects
    };
    jh_presenter next = *output;
    unsigned kind = coverage_kind(&next.history, &blit, (const uint32_t *)dst.data);
    jh_pass pass = {.frame = &r, .coverage = kind == O80_FULL ? NULL : &plan};
    if (!kind || !jh_prepare_pass(&pass, dispatch, context))
        return 0;
    if (!o80_copy_frame(&next.history, &blit, (const uint32_t *)src.data,
                        src.length / sizeof(uint32_t), (uint32_t *)dst.data,
                        dst.length / sizeof(uint32_t), &next.copied))
        return 0;
    next.converted = pass.converted;
    *output = next;
    return 1;
}
