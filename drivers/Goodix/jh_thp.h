// SPDX-License-Identifier: MIT
#ifndef JH_THP_H
#define JH_THP_H

#include "jh_touch.h"

#ifdef __cplusplus
extern "C" {
#endif

enum {
    JH_ROWS = 51, JH_COLS = 76, JH_CELLS = JH_ROWS * JH_COLS,
    JH_MATRIX = 186, JH_CALIBRATION = 15,
    JH_MATRIX_END = JH_MATRIX + 2 * JH_CELLS
};

typedef struct {
    jh_xy screen;
    uint8_t seen, absent;
} jh_track;

// One persistent workspace per controller. Never put it on a kernel stack.
// Keep it private to the serial event consumer, separate from input and output.
typedef struct {
    int32_t reference[JH_CELLS], signal[JH_CELLS];
    jh_track tracks[JH_POINTS];
    unsigned calibrated;
} jh_thp;

// Reset on a display or controller restart. Supply 15 untouched frames first.
// A successful feed during calibration or after saturation emits no contacts.
// Pass the exact, stable Goodix payload from jh_poll, without any OS ring prefix.
// Rejected packets change neither the decoder nor the caller's output.
void jh_thp_reset(jh_thp *state);
jh_status jh_thp_feed(jh_thp *state, jh_view payload, jh_frame *out);
// Full O80 TLV records must be selected independently of the legacy fixed offset.
// For pen-only payloads return JH_UNSUPPORTED without emitting a finger release.
jh_status jh_thp_feed_tlv(jh_thp *state, jh_view payload, jh_frame *out);

#ifdef __cplusplus
}
#endif
#endif
