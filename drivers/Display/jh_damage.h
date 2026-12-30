// SPDX-License-Identifier: MIT
// Optional adapter for the pinned WHR6666-creater O80Blit interface.
#ifndef JH_DAMAGE_H
#define JH_DAMAGE_H

#include "jh_stage.h"
#include "O80Blit.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    jh_render frame;
    uint64_t epoch, previous, current;
    uint32_t flags, count;
    const O80Rect *changes;
} jh_update;

typedef struct {
    O80Surface history;
    O80Copy copied;
    uint64_t converted;  // Actual RGBA16F pixels converted on the last accepted submission.
} jh_presenter;

// Zero-initialize each presenter. One serial owner per destination. The two
// writable pixel buffers must be independent uint32_t arrays in ordinary RAM.
// Caller supplies an immutable change list, disjoint from all buffers. Change
// epoch on mode switch, color change, resume or buffer reuse. Only declare
// O80_DAMAGE_COMPLETE for truthful, complete changes from the previous frame.
// Partial submission leaves staging outside the union unspecified. Never use
// that scratch buffer as a full frame without preparing it again.
int jh_present_changes(jh_presenter *output, const jh_update *request,
                       jh_dispatch dispatch, void *context);

#ifdef __cplusplus
}
#endif
#endif
