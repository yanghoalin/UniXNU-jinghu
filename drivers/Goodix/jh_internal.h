// SPDX-License-Identifier: MIT
#ifndef JINGHU_INTERNAL_H
#define JINGHU_INTERNAL_H
#include "jh_touch.h"

// Bytes needed to decode a complete snapshot from an initial coordinate read.
jh_status jh_extent(const uint8_t *packet, size_t have, size_t *needed);
uint16_t jh_u16(const uint8_t *p);
int jh_sum_ok(const uint8_t *p, size_t size);
jh_status jh_read_into(jh_bus bus, uint32_t address, uint8_t *tx, uint8_t *rx, size_t size);
#endif
