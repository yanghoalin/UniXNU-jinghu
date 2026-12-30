// SPDX-License-Identifier: MIT
// Convert all four bands before exposing the changed rectangles to O80Blit.
#include "jh_damage.h"

static int word_surface(jh_surface s) {
    return (uintptr_t)s.data % _Alignof(uint32_t) == 0 &&
           s.pitch % sizeof(uint32_t) == 0 && s.length % sizeof(uint32_t) == 0 &&
           s.pitch / sizeof(uint32_t) <= 16384;
}

int jh_present_changes(jh_presenter *output, const jh_update *request,
                       jh_dispatch dispatch, void *context) {
    if (!output || !request || !(request->flags & O80_COPY_READY) ||
        !request->epoch || !request->current || request->count > O80_RECTS ||
        (request->count && !request->changes))
        return 0;
    const jh_render r = request->frame;
    jh_surface src = r.staging, dst = r.destination;
    if (!word_surface(src) || !word_surface(dst))
        return 0;
    O80Frame blit = {
        .epoch = request->epoch, .previous = request->previous, .current = request->current,
        .width = r.width, .height = r.height,
        .source_pitch = (uint32_t)(src.pitch / sizeof(uint32_t)),
        .target_pitch = (uint32_t)(dst.pitch / sizeof(uint32_t)),
        .flags = request->flags, .count = request->count, .rects = request->changes
    };
    jh_presenter next = *output;
    if (!jh_prepare_frame(&r, dispatch, context))
        return 0;
    if (!o80_copy_frame(&next.history, &blit, (const uint32_t *)src.data,
                        src.length / sizeof(uint32_t), (uint32_t *)dst.data,
                        dst.length / sizeof(uint32_t), &next.copied))
        return 0;
    *output = next;
    return 1;
}
