// SPDX-License-Identifier: MIT
#include "jh_internal.h"

// The O80 driver selects the non-Berlin-A read prefix for "xiaomi,touch-spi".
// One exchange holds CS across the address, dummy bytes and payload.
enum { FIRST = JH_HEAD + JH_PEN_DATA + JH_SUM };

jh_status jh_read_into(jh_bus bus, uint32_t address, uint8_t *tx, uint8_t *rx, size_t size) {
    if (!bus.exchange || !address || !tx || !rx || !size || size > JH_THP_LIMIT ||
        address > UINT32_MAX - (size - 1u))
        return JH_BAD_ARGUMENT;
    tx[0] = 0xf1;
    for (size_t i = 0; i < 4; ++i)
        tx[1 + i] = (uint8_t)(address >> (24u - 8u * i));
    tx[5] = tx[6] = tx[7] = 0xff;
    for (size_t i = 0; i < size; ++i)
        tx[JH_PREFIX + i] = 0;
    if (bus.exchange(bus.ctx, tx, rx, JH_PREFIX + size))
        return JH_IO;
    return JH_OK;
}

static jh_status read_bytes(jh_bus bus, uint32_t address, uint8_t *out, size_t size) {
    uint8_t tx[JH_PREFIX + JH_FRAME_LIMIT], rx[JH_PREFIX + JH_FRAME_LIMIT];
    if (size > JH_FRAME_LIMIT)
        return JH_LENGTH;
    jh_status status = jh_read_into(bus, address, tx, rx, size);
    if (status != JH_OK)
        return status;
    for (size_t i = 0; i < size; ++i)
        out[i] = rx[JH_PREFIX + i];
    return JH_OK;
}

jh_status jh_poll_coordinate(jh_bus bus, uint32_t address, jh_frame *out) {
    if (!bus.exchange || !out || !address || address > UINT32_MAX - (JH_FRAME_LIMIT - 1u))
        return JH_BAD_ARGUMENT;
    uint8_t raw[JH_FRAME_LIMIT];
    jh_status rc = read_bytes(bus, address, raw, FIRST);
    if (rc != JH_OK)
        return rc;
    size_t needed = 0;
    rc = jh_extent(raw, FIRST, &needed);
    if (rc != JH_OK)
        return rc;
    if (needed > FIRST) {
        rc = read_bytes(bus, address + FIRST, raw + FIRST, needed - FIRST);
        if (rc != JH_OK)
            return rc;
    }
    return jh_decode(raw, needed, out);
}
