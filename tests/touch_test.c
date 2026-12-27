// SPDX-License-Identifier: MIT
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "jh_touch.h"
#include "XringSpi9Core.h"
#ifdef NDEBUG
#error Do not disable the test assertions
#endif

typedef uint8_t packet[JH_FRAME_LIMIT];
static void put16(uint8_t *p, unsigned x) {
    p[0] = (uint8_t)x;
    p[1] = (uint8_t)(x >> 8);
}
static void seal(uint8_t *p, size_t n) {
    unsigned sum = 0;
    for (size_t i = 0; i < n; i++)
        sum += p[i];
    put16(p + n, sum);
}
static void make_points(uint8_t *p, unsigned n) {
    memset(p, 0, JH_FRAME_LIMIT);
    p[0] = 0x80;
    p[2] = (uint8_t)n;
    seal(p, 6);
    for (unsigned i = 0; i < n; i++) {
        uint8_t *pt = p + 8 + 8 * i;
        pt[0] = (uint8_t)(((9 - i) << 4) | 2);
        put16(pt + 2, i * 2000);
        put16(pt + 4, 31999 - i * 101);
        put16(pt + 6, 20 + i);
    }
    if (n)
        seal(p + 8, n * 8);
}
static void expect_reject(const uint8_t *bytes, size_t n, jh_status error) {
    jh_frame f;
    memset(&f, 0x55, sizeof(f));
    uint8_t before[sizeof(f)];
    memcpy(before, &f, sizeof(f));
    assert(jh_decode(bytes, n, &f) == error);
    assert(!memcmp(before, &f, sizeof(f)));
}
static void finger_snapshots(void) {
    // Independently specified one-finger packet: slot 3 at (1234, 5678), width 9.
    const uint8_t point[] = {0x80, 0, 1, 0, 0, 0, 0x81, 0, 0x32, 0, 0xd2, 4, 0x2e, 0x16, 9, 0, 0x55, 1};
    jh_frame f = {0};
    assert(jh_decode(point, sizeof(point), &f) == JH_OK);
    assert(f.active == 8 && f.finger[3].raw.x == 1234 && f.finger[3].raw.y == 5678 &&
           f.finger[3].width == 9);
    packet p;
    jh_frame prev = {0};
    for (unsigned n = 0; n <= 10; n++) {
        make_points(p, n);
        size_t bytes = n ? 10 + 8 * n : 8;
        for (size_t cut = 0; cut < bytes; cut++)
            expect_reject(p, cut, JH_SHORT);
        assert(jh_decode(p, bytes, &f) == JH_OK);
        assert(f.active == ((1023u << (10 - n)) & 1023u));
        assert(f.kind == JH_FINGERS);
        jh_delta diff = jh_changes(&prev, &f);
        assert(!diff.up && diff.held == prev.active);
        assert(diff.down == (n ? (1u << (10 - n)) : 0u));
        for (unsigned j = 0; j < n; j++) {
            assert(f.finger[9 - j].raw.y == 31999 - j * 101);
            assert(f.finger[9 - j].raw.x == j * 2000);
        }
        prev = f;
    }
    make_points(p, 2);
    assert(jh_decode(p, 26, &f) == JH_OK);
    assert(jh_changes(&prev, &f).up == 255);
    prev = f;
    make_points(p, 0);
    assert(jh_decode(p, 8, &f) == JH_OK && !f.active);
    assert(jh_changes(&prev, &f).up == 768);
}
static void rejection(void) {
    packet p;
    make_points(p, 10);
    for (size_t i = 0; i < sizeof(p); ++i) {
        p[i] ^= 1;
        // A flipped first tag turns the ten-contact frame into an impossible pen report.
        expect_reject(p, sizeof(p), i == 8 ? JH_COUNT : JH_CHECKSUM);
        p[i] ^= 1;
    }
    make_points(p, 2);
    p[16] = p[8];
    seal(p + 8, 16);
    expect_reject(p, sizeof(p), JH_SLOT);
    p[16] = 0xa2;
    seal(p + 8, 16);
    expect_reject(p, sizeof(p), JH_SLOT);
    p[16] = 0x13;
    seal(p + 8, 16);
    expect_reject(p, sizeof(p), JH_UNSUPPORTED);
    make_points(p, 1);
    put16(p + 10, 21360);
    seal(p + 8, 8);
    expect_reject(p, sizeof(p), JH_COORDINATE);
    make_points(p, 1);
    put16(p + 12, 32000);
    seal(p + 8, 8);
    expect_reject(p, sizeof(p), JH_COORDINATE);
    p[2] = 11;
    seal(p, 6);
    expect_reject(p, sizeof(p), JH_COUNT);
    p[0] = 0xc0;
    seal(p, 6);
    expect_reject(p, sizeof(p), JH_UNSUPPORTED);
    expect_reject(NULL, 0, JH_BAD_ARGUMENT);
    assert(jh_decode(p, 8, NULL) == JH_BAD_ARGUMENT);
}
static void stylus(void) {
    packet p;
    jh_frame f = {0}, prev = {0};
    make_points(p, 1);
    assert(jh_decode(p, sizeof(p), &prev) == JH_OK);
    p[3] = 6;
    seal(p, 6);
    p[8] = 3;
    put16(p + 14, 8192);
    put16(p + 16, (uint16_t)-1250);
    put16(p + 18, 4200);
    seal(p + 8, 16);
    for (unsigned i = 0; i < 26; i++)
        expect_reject(p, i, JH_SHORT);
    assert(jh_decode(p, 26, &f) == JH_OK && f.kind == JH_PEN && f.active == 0);
    assert(f.pen.buttons == 3 && f.pen.tilt_x_100 == -1250 && f.pen.tilt_y_100 == 4200);
    assert(f.pen.pressure == 8192 && jh_changes(&prev, &f).up == 512);
    p[8] = 1;
    put16(p + 14, 0);
    seal(p + 8, 16);
    assert(jh_decode(p, 26, &f) == JH_OK && f.kind == JH_HOVER);
    assert(jh_changes(&f, &prev).pen_end);
    put16(p + 14, 8193);
    seal(p + 8, 16);
    expect_reject(p, 26, JH_COORDINATE);
    p[2] = 3;
    seal(p, 6);
    expect_reject(p, sizeof(p), JH_COUNT);
}
static void transforms(void) {
    jh_xy out;
    for (unsigned i = 0; i < 32000; i++) {
        jh_xy in = {(uint16_t)(i % 21360), (uint16_t)i};
        jh_xy a, b, c, d;
        assert(jh_pixel(in, JH_0, &a) == JH_OK && a.x == in.x / 10 && a.y == in.y / 10);
        assert(jh_pixel(in, JH_90, &b) == JH_OK && b.x == 3199 - a.y && b.y == a.x);
        assert(jh_pixel(in, JH_180, &c) == JH_OK && c.x == 2135 - a.x && c.y == 3199 - a.y);
        assert(jh_pixel(in, JH_270, &d) == JH_OK && d.y == 2135 - a.x && d.x == a.y);
    }
    assert(jh_pixel((jh_xy){21360, 0}, JH_0, &out) == JH_COORDINATE);
    assert(jh_pixel((jh_xy){0, 32000}, JH_0, &out) == JH_COORDINATE);
    assert(jh_pixel((jh_xy){0, 0}, (jh_rotation)4, &out) == JH_BAD_ARGUMENT);
}
static void thp(void) {
    uint8_t h[16] = {0x80};
    size_t size = 0;
    for (unsigned n = 0; n < 65536; n++) {
        put16(h + 3, n);
        seal(h, 14);
        jh_status s = jh_thp_length(h, sizeof(h), &size);
        if (n < 16 || n > 9100)
            assert(s == JH_LENGTH);
        else
            assert(s == JH_OK && size == n);
    }
    assert(jh_thp_length(h, 15, &size) == JH_SHORT);
    h[1] ^= 1;
    assert(jh_thp_length(h, 16, &size) == JH_CHECKSUM);
}

// Model the DW SPI FIFO in software and exercise the actual upstream polled SPI9 core.
typedef struct {
    packet response;
    uint8_t tx[128];
    unsigned pushed, popped, offset, selected, transfers, fail;
} fifo;
static void select_line(void *ctx, int active) {
    fifo *f = ctx;
    if (active) {
        assert(!f->selected);
        f->selected = 1;
        f->pushed = 0;
        f->popped = 0;
        f->offset = f->transfers ? 26 : 0;
        f->transfers++;
    } else {
        assert(f->selected && f->popped == f->pushed);
        assert(f->tx[0] == 0xf1 && f->tx[1] == 0x12 && f->tx[2] == 0x34);
        assert(f->tx[3] == 0x56 && f->tx[4] == 0x70 + f->offset);
        for (unsigned i = 5; i < 8; i++)
            assert(f->tx[i] == 0xff);
        f->selected = 0;
    }
}
static void write_reg(void *ctx, uint32_t reg, uint32_t v) {
    fifo *f = ctx;
    assert(f->selected && reg == XRING_DW_SPI_DR && f->pushed < sizeof(f->tx));
    f->tx[f->pushed++] = (uint8_t)v;
}
static uint32_t read_reg(void *ctx, uint32_t reg) {
    fifo *f = ctx;
    if (reg == XRING_DW_SPI_SR)
        return XRING_SPI_SR_TFNF | XRING_SPI_SR_TFE | (f->pushed != f->popped ? XRING_SPI_SR_RFNE : 0u);
    assert(reg == XRING_DW_SPI_DR && f->selected && f->popped < f->pushed);
    unsigned index = f->popped++;
    if (index < 8)
        return 0;
    assert(f->offset + index - 8 < sizeof(f->response));
    return f->response[f->offset + index - 8];
}
static int exchange(void *ctx, const uint8_t *tx, uint8_t *rx, size_t len) {
    struct XringSpi9 *spi = ctx;
    fifo *f = spi->ops.ctx;
    if (f->fail == f->transfers + 1)
        return -1;
    return xring_spi9_xfer(spi, tx, rx, len);
}
static void spi(void) {
    fifo fake = {0};
    struct XringSpi9 dev = {
        .ops = {read_reg, write_reg, select_line, NULL, &fake}, .fifo_len = 32, .initialized = 1};
    jh_bus bus = {exchange, &dev};
    jh_frame frame = {0};
    for (unsigned n = 0; n <= 10; n++) {
        fake.transfers = 0;
        make_points(fake.response, n);
        assert(jh_poll_coordinate(bus, 0x12345670, &frame) == JH_OK);
        assert(fake.transfers == (n > 2 ? 2u : 1u) && !fake.selected);
        assert(frame.active == ((1023u << (10 - n)) & 1023u));
    }
    for (unsigned fail = 1; fail <= 2; fail++) {
        fake.fail = fail;
        fake.transfers = 0;
        assert(jh_poll_coordinate(bus, 0x12345670, &frame) == JH_IO && frame.active == 1023);
    }
    fake.fail = 0;
    fake.transfers = 0;
    fake.response[1] ^= 1;
    assert(jh_poll_coordinate(bus, 0x12345670, &frame) == JH_CHECKSUM && fake.transfers == 1);
    assert(jh_poll_coordinate(bus, UINT32_MAX - 10, &frame) == JH_BAD_ARGUMENT);
    assert(jh_poll_coordinate(bus, 0, &frame) == JH_BAD_ARGUMENT);
}
void info_tests(void);
int main(void) {
    info_tests();
    finger_snapshots();
    rejection();
    stylus();
    transforms();
    thp();
    spi();
    puts("PASS IC metadata, unknown mode rejection, THP two-pass read, coordinate snapshots, stylus, "
         "rotation and O1 SPI9 FIFO");
    return 0;
}
