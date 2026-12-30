// SPDX-License-Identifier: MIT
#ifndef JH_STAGE_H
#define JH_STAGE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum { JH_BANDS = 4, JH_CODES = 65536 };

typedef struct {
    uint8_t *data;
    size_t pitch, length;
} jh_surface;

typedef struct {
    unsigned width, height;
    const uint8_t *rgba16;
    size_t source_pitch, source_length;
    const uint8_t *codes;  // JH_CODES bytes, precomputed from the chosen sRGB thresholds
    jh_surface staging, destination;
} jh_render;

struct jh_job;
// A dispatcher must join all workers before returning and never retain the job.
// Return 0 to cancel even if every band finished. Use ordinary, disjoint RAM.
typedef int (*jh_dispatch)(void *context, struct jh_job *job);
int jh_make_codes(uint8_t codes[JH_CODES], const uint16_t thresholds[255]);
int jh_render_band(struct jh_job *job, unsigned index);
// Convert into staging only. Consume it only on success, before any buffer reuse.
int jh_prepare_frame(const jh_render *request, jh_dispatch dispatch, void *context);
int jh_stage_frame(const jh_render *request, jh_dispatch dispatch, void *context);

#ifdef __cplusplus
}
#endif
#endif
