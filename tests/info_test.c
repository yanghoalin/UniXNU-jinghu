// SPDX-License-Identifier: MIT
#include <assert.h>
#include <string.h>
#include "jh_touch.h"

static void write16(uint8_t *dst, unsigned n) {
    dst[0] = (uint8_t)n;
    dst[1] = (uint8_t)(n >> 8);
}
static void checksum(uint8_t *packet, size_t count) {
    unsigned value = 0;
    for (size_t i = 0; i < count - 2; i++)
        value += packet[i];
    write16(packet + count - 2, value);
}

typedef struct {
    uint8_t data[JH_THP_LIMIT];
    uint32_t address;
    unsigned calls, change, fail;
    size_t initial, full;
} model;

static int receive(void *context, const uint8_t *tx, uint8_t *rx, size_t length) {
    model *m = context;
    assert(length == JH_PREFIX + (m->calls ? m->full : m->initial));
    assert(length <= JH_PREFIX + sizeof(m->data));
    assert(tx[0] == 0xf1 && tx[5] == 255 && tx[6] == 255 && tx[7] == 255);
    for (unsigned i = 0; i < 4; i++)
        assert(tx[1 + i] == (uint8_t)(m->address >> (24 - 8 * i)));
    for (size_t i = JH_PREFIX; i < length; i++)
        assert(!tx[i]);
    if (++m->calls == m->fail)
        return -1;
    memcpy(rx + JH_PREFIX, m->data, length - JH_PREFIX);
    if (m->calls == 2 && m->change)
        rx[JH_PREFIX + 1] ^= 1;
    return 0;
}
static jh_workspace temp;
static model sim;

static void metadata(void) {
    uint8_t *p = sim.data;
    const size_t tail = 124 + 18 + 2;
    // Four frequency values in lists of size 1, 0, 2, 1 and 0.
    const uint8_t lists[] = {1, 50, 0, 0, 2, 100, 0, 101, 0, 1, 120, 0, 0};
    const size_t base = 32 + sizeof(lists);
    size_t n = base + tail;
    write16(p, (unsigned)n);
    p[6] = 0xc0;
    p[7] = 0x6b;
    p[8] = 0x23;
    p[9] = 0x69;
    p[28] = 12;
    p[29] = 16;
    memcpy(p + 32, lists, sizeof(lists));
    p[base] = 1;
    p[base + 18] = 2;
    write16(p + base + 24, 0x3210);
    write16(p + base + 28, 16);
    write16(p + base + 44, 0x4567);
    write16(p + base + 48, 8);
    write16(p + base + 50, 8);
    write16(p + base + 124 + 14, 21360);
    write16(p + base + 124 + 16, 32000);
    checksum(p, n);
    jh_info info = {0};
    for (size_t i = 0; i < n; i++)
        assert(jh_info_decode(p, i, &info) != JH_OK && !info.config_id);
    assert(jh_info_decode(p, n, &info) == JH_OK);
    assert(info.config_id == 0x69236bc0u && info.tx_count == 12 && info.rx_count == 16);
    assert(info.frame_header == 16 && info.touch_header == 8 && info.point_bytes == 8);
    assert(info.max_x == 21360 && info.max_y == 32000);
    assert(info.frame_address == 0x3210 && info.touch_address == 0x4567);
    sim.address = 0x10070;
    sim.initial = 2;
    sim.full = n;
    jh_bus bus = {receive, &sim};
    assert(jh_info_read(bus, sim.address, &temp, &info) == JH_OK && sim.calls == 2);
    p[6] ^= 1;
    assert(jh_info_decode(p, n, &info) == JH_CHECKSUM && info.config_id == 0x69236bc0u);
    p[32] = 6;
    checksum(p, n);
    assert(jh_info_decode(p, n, &info) == JH_COUNT);
    p[32] = 5;
    checksum(p, n);
    assert(jh_info_decode(p, n, &info) != JH_OK);
    p[32] = 1;
    p[base + 44] = p[base + 45] = 0;
    checksum(p, n);
    assert(jh_info_decode(p, n, &info) == JH_UNSUPPORTED);
    sim.calls = 0;
    write16(p, 1024);
    assert(jh_info_read(bus, sim.address, &temp, &info) == JH_LENGTH && sim.calls == 1);
    sim.calls = 0;
    sim.address = info.touch_address;
    sim.initial = 26;
    memset(sim.data, 0, sizeof(sim.data));
    sim.data[0] = 0x80;
    checksum(sim.data, 8);
    jh_frame frame = {.active = 5};
    assert(jh_poll(bus, &info, JH_MODE_UNKNOWN, &temp, &frame, NULL) == JH_UNSUPPORTED);
    assert(sim.calls == 0 && frame.active == 5);
    assert(jh_poll(bus, &info, JH_MODE_COORDINATE, &temp, &frame, NULL) == JH_OK);
    assert(sim.calls == 1 && !frame.active);
    info.point_bytes = 10;
    assert(jh_poll(bus, &info, JH_MODE_COORDINATE, &temp, &frame, NULL) == JH_UNSUPPORTED &&
           sim.calls == 1);
}

static void raw_reads(void) {
    jh_info info = {.frame_address = 0x12345000, .frame_header = 16};
    memset(&sim, 0, sizeof(sim));
    sim.address = info.frame_address;
    sim.initial = 16;
    sim.full = JH_THP_LIMIT;
    sim.data[0] = 0x80;
    write16(sim.data + 3, JH_THP_LIMIT);
    checksum(sim.data, 16);
    sim.data[JH_THP_LIMIT - 1] = 0x72;
    jh_bus bus = {receive, &sim};
    jh_view raw = {0};
    assert(jh_poll(bus, &info, JH_MODE_THP, &temp, NULL, &raw) == JH_OK && sim.calls == 2);
    assert(raw.data == temp.rx + JH_PREFIX && raw.size == 9100 && raw.data[9099] == 0x72);
    raw = (jh_view){0};
    sim.calls = 0;
    sim.change = 1;
    assert(jh_poll(bus, &info, JH_MODE_THP, &temp, NULL, &raw) == JH_CHANGED && !raw.size);
    for (unsigned i = 1; i <= 2; i++) {
        sim.calls = 0;
        sim.fail = i;
        assert(jh_poll(bus, &info, JH_MODE_THP, &temp, NULL, &raw) == JH_IO && !raw.data &&
               sim.calls == i);
    }
    sim.fail = 0;
    sim.calls = 0;
    write16(sim.data + 3, 9101);
    checksum(sim.data, 16);
    assert(jh_poll(bus, &info, JH_MODE_THP, &temp, NULL, &raw) == JH_LENGTH && sim.calls == 1);
    sim.calls = 0;
    info.frame_address = UINT32_MAX - 3;
    assert(jh_poll(bus, &info, JH_MODE_THP, &temp, NULL, &raw) == JH_BAD_ARGUMENT && !sim.calls);
}
void info_tests(void) {
    metadata();
    raw_reads();
}
