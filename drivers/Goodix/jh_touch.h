// SPDX-License-Identifier: MIT
#ifndef JINGHU_TOUCH_H
#define JINGHU_TOUCH_H
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum {
    JH_POINTS = 10,
    JH_X_COUNT = 21360,
    JH_Y_COUNT = 32000,
    JH_SCALE = 10,
    JH_HEAD = 8,
    JH_PEN_DATA = 16,
    JH_CONTACT = 8,
    JH_SUM = 2,
    JH_FRAME_LIMIT = JH_HEAD + JH_POINTS * JH_CONTACT + JH_SUM,
    JH_THP_HEAD = 16,
    JH_THP_LIMIT = 9100,
    JH_INFO_LIMIT = 1024,
    JH_PREFIX = 8
};

typedef enum {
    JH_OK,
    JH_BAD_ARGUMENT,
    JH_SHORT,
    JH_CHECKSUM,
    JH_UNSUPPORTED,
    JH_COUNT,
    JH_SLOT,
    JH_COORDINATE,
    JH_LENGTH,
    JH_IO,
    JH_CHANGED
} jh_status;

typedef enum { JH_FINGERS, JH_HOVER, JH_PEN } jh_kind;
typedef enum { JH_0, JH_90, JH_180, JH_270 } jh_rotation;
typedef struct {
    uint16_t x, y;
} jh_xy;
typedef struct {
    jh_xy raw;
    uint16_t width;
} jh_contact;
typedef struct {
    jh_xy raw;
    uint16_t pressure;
    int16_t tilt_x_100, tilt_y_100;
    uint8_t buttons;
} jh_pen;
typedef struct {
    uint16_t active;
    jh_kind kind;
    jh_contact finger[JH_POINTS];
    jh_pen pen;
} jh_frame;
typedef struct {
    uint16_t down, held, up;
    uint8_t pen_end;
} jh_delta;

// Call only when the controller is known to be in coordinate mode.
// On error the output frame remains unchanged. Only active entries are meaningful.
jh_status jh_decode(const uint8_t *packet, size_t length, jh_frame *out);
jh_delta jh_changes(const jh_frame *prev, const jh_frame *now);
jh_status jh_pixel(jh_xy raw, jh_rotation clockwise, jh_xy *pixel);
// THP is a separate raw-sensor transport. This only validates the declared length.
jh_status jh_thp_length(const uint8_t *header, size_t length, size_t *required);

typedef int (*jh_exchange)(void *ctx, const uint8_t *tx, uint8_t *rx, size_t size);
typedef struct {
    jh_exchange exchange;
    void *ctx;
} jh_bus;
// Address must come from the actual chip information. No default and no writes.
jh_status jh_poll_coordinate(jh_bus bus, uint32_t address, jh_frame *out);

typedef struct {
    uint32_t config_id, frame_address, touch_address;
    uint16_t frame_header, touch_header, point_bytes, max_x, max_y;
    uint8_t tx_count, rx_count;
} jh_info;
typedef enum { JH_MODE_UNKNOWN, JH_MODE_COORDINATE, JH_MODE_THP } jh_mode;
// Caller owns this scratch space. Do not allocate it on a kernel stack.
typedef struct {
    uint8_t tx[JH_PREFIX + JH_THP_LIMIT], rx[JH_PREFIX + JH_THP_LIMIT];
} jh_workspace;
typedef struct {
    const uint8_t *data;
    size_t size;
} jh_view;
// The chip information describes both possible transports. It cannot tell us
// which transport is currently active. Require an independent mode decision.
jh_status jh_info_decode(const uint8_t *p, size_t length, jh_info *out);
jh_status jh_info_read(jh_bus bus, uint32_t address, jh_workspace *scratch, jh_info *out);
// For THP, raw points at scratch until the next transaction. No contact
// inference is made from raw data. Only the selected output is set on success.
jh_status jh_poll(jh_bus bus, const jh_info *info, jh_mode mode, jh_workspace *scratch,
                  jh_frame *coordinates, jh_view *raw);

#ifdef __cplusplus
}
#endif
#endif
