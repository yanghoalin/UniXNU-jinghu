// SPDX-License-Identifier: MIT
// Private staging contract. Bounds are half-open and sorted by left edge.
#ifndef JH_COVERAGE_H
#define JH_COVERAGE_H

#include "jh_stage.h"
enum { JH_MAX_WINDOWS = 32 };

typedef struct {
    uint16_t left, right, top, bottom;
} jh_window;

typedef struct {
    unsigned count;
    jh_window windows[JH_MAX_WINDOWS];
} jh_coverage;

typedef struct {
    const jh_render *frame;
    // NULL means full. An empty coverage still requires all four workers to finish.
    const jh_coverage *coverage;
    uint64_t converted;
} jh_pass;

#ifdef __cplusplus
extern "C"
#endif
int jh_prepare_pass(jh_pass *pass, jh_dispatch dispatch, void *context);
#endif
