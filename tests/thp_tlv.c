// SPDX-License-Identifier: MIT
// Replay one immutable controller payload through the O80 locator and the public Boot 140 reader.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "jh_tlv.h"
#ifdef NDEBUG
#error Assertions required
#endif
#ifdef JH_BOOT140
#include "JinghuGoodixCore.h"
static GTP_STATE peer;
static GTP_FRAME peer_out;
static unsigned reads, clears;
#endif

static uint8_t buf[JH_THP_LIMIT], seq;
static jh_view frame = {buf, 0};
static jh_thp state, saved;
static jh_frame output;
static unsigned matched, rejected;
enum { CELLS_BYTES = JH_CELLS * 2, SUB_LEN = 12 + CELLS_BYTES + 22 };

static void put(size_t off, unsigned n) {
    assert(off + 2 <= sizeof buf);
    buf[off] = (uint8_t)n;
    buf[off + 1] = (uint8_t)(n >> 8);
}

static void checksum(void) {
    uint32_t sum = 0;
    for (size_t i = 0; i + 4 < frame.size; i += 2)
        sum += buf[i] + (unsigned)buf[i + 1] * 256;
    put(frame.size - 4, sum & 65535);
    put(frame.size - 2, sum >> 16);
}

static void finish(size_t length, unsigned count) {
    assert(length <= sizeof buf);
    frame.size = length;
    buf[0] = 0x80;
    buf[1] = ++seq;
    put(3, (unsigned)length);
    buf[10] = (uint8_t)count;
    unsigned total = 0;
    for (int i = 0; i < 14; ++i) total += buf[i];
    put(14, total);
    checksum();
}

static size_t sample(unsigned prefix, unsigned type, unsigned tail, int down) {
    memset(buf, 0, sizeof buf);
    size_t pos = 16;
    if (prefix) {
        put(pos, prefix);
        put(pos + 2, 0x5a);
        pos += prefix;
    }
    unsigned sub = SUB_LEN + tail + (prefix & 1u);
    put(pos, sub);
    put(pos + 2, type);
    size_t offset = pos + 12;
    for (unsigned i = 0; i < JH_CELLS; ++i) {
        unsigned row = i / JH_COLS, col = i % JH_COLS;
        unsigned pressed = down && row >= 23 && row <= 25 && col >= 33 && col <= 35;
        put(offset + 2*i, 9800 + (i % 29) - 720 * pressed);
    }
    finish(pos + sub + 4, 1 + !!prefix);
    return offset;
}

static void reject(jh_view view, jh_status error) {
    saved = state;
    jh_frame before = output;
    assert(jh_thp_feed_tlv(&state, view, &output) == error);
    assert(!memcmp(&saved, &state, sizeof state));
    assert(!memcmp(&before, &output, sizeof output));
    ++rejected;
}

#ifdef JH_BOOT140
static int exchange(void *context, const uint8_t *tx, uint8_t *rx, size_t size) {
    assert(context == buf && tx[1] == 0 && tx[2] == 0 && tx[3] == 0 && tx[4] == 1);
    if (tx[0] == 0xf0) {
        assert(!rx && size == 6 && tx[5] == 0);
        ++clears;
    } else {
        assert(tx[0] == 0xf1 && rx && (size == 8 + 16 || size == frame.size + 8));
        memcpy(rx + 8, buf, size - 8);
        ++reads;
    }
    return 0;
}

static int reference(void) {
    memset(&peer_out, 0, sizeof peer_out);
    return gtp_thp_read_and_process(&peer, &peer_out, 0);
}
#endif

static void compare(size_t offset) {
    const uint8_t *matrix = NULL;
    assert(jh_mutual_matrix(frame, &matrix) == JH_OK && matrix == buf + offset);
#ifdef JH_BOOT140
    int rc = reference();
    if (rc < 0 || rc == 2 || peer.thp.mutual_off != offset)
        fprintf(stderr, "frame %u: rc=%d peer=%u expected=%u\n", matched, rc, (unsigned)peer.thp.mutual_off, (unsigned)offset);
    assert(rc >= 0 && rc != 2 && peer.thp.mutual_off == offset);
    assert(!memcmp(peer.thp.raw_mat, matrix, CELLS_BYTES));
#endif
    assert(jh_thp_feed_tlv(&state, frame, &output) == JH_OK);
    ++matched;
}

static void pen_only(void) {
    memset(buf, 0, sizeof buf);
    put(16, 1034);
    put(18, 0x5a);
    finish(1054, 1);
#ifdef JH_BOOT140
    assert(reference() == 2);
#endif
    reject(frame, JH_UNSUPPORTED);
}

static void malformed(void) {
    size_t pos = sample(170, 10, 0, 0);
    for (size_t i = 0; i < frame.size; ++i) {
        jh_view short_frame = {buf, i};
        reject(short_frame, i < 16 ? JH_SHORT : JH_LENGTH);
    }
    buf[14] ^= 1;
    reject(frame, JH_CHECKSUM);
    finish(frame.size, 0);
    reject(frame, JH_COUNT);
    finish(frame.size, 17);
    reject(frame, JH_COUNT);
    finish(frame.size, 2);
    buf[pos] ^= 1;
    reject(frame, JH_CHECKSUM);
    buf[pos] ^= 1;
    buf[frame.size - 1] ^= 1;
    reject(frame, JH_CHECKSUM);
    put(16, 3);
    checksum();
    reject(frame, JH_LENGTH);
    put(16, 65535);
    checksum();
    reject(frame, JH_LENGTH);
    put(16, 170);
    put(pos - 12, 12 + CELLS_BYTES - 1);
    checksum();
    reject(frame, JH_SHORT);
    put(pos - 12, SUB_LEN);
    finish(frame.size, 3);
    reject(frame, JH_SHORT);
    size_t end = frame.size - 4;
    put(end, 4);
    put(end + 2, 11);
    finish(end + 8, 3);
    reject(frame, JH_COUNT);
    put(end, 5);
    checksum();
    reject(frame, JH_LENGTH);
    sample(170, 10, 1, 0);
    reject(frame, JH_LENGTH);
    sample(170, 10, 0, 0);
    put(pos, 0);
    checksum();
    reject(frame, JH_UNSUPPORTED);
    put(pos, 65535);
    checksum();
    reject(frame, JH_UNSUPPORTED);
    for (unsigned i = 0; i < JH_CELLS; ++i) put(pos + 2*i, 9800);
    checksum();
    reject(frame, JH_UNSUPPORTED);
}

int main(void) {
#ifdef JH_BOOT140
    peer.bus.xfer = exchange;
    peer.bus.ctx = buf;
    peer.info.frame_data_addr = 1;
    peer.info.max_x = 21360;
    peer.info.max_y = 32000;
    gtp_thp_init(&peer.thp, JH_ROWS, JH_COLS);
    peer.thp.tlv_ready = peer.thp.use_full_frame = 1;
#endif
    const unsigned prefixes[] = {0, 158, 170, 171, 1034};
    for (unsigned i = 0; i < JH_CALIBRATION; ++i) {
        compare(sample(prefixes[i % 5], 10 + i % 2, (i % 3) * 2, 0));
        assert(!output.active && state.calibrated == i + 1);
    }
    for (unsigned i = 0; i < 30; ++i) {
        compare(sample(prefixes[i % 5], 10 + i / 15, (i / 5 % 3) * 2, 1));
        if (i >= 1) assert(output.active == 1);
    }
    compare(sample(1242, 10, 0, 1));
    assert(frame.size == 9048 && output.active == 1);
#ifdef JH_BOOT140
    assert(peer_out.touch_num == 1);
#endif
    pen_only();
    assert(output.active == 1);
    malformed();
    assert(output.active == 1);
    compare(sample(170, 10, 2, 0));
    compare(sample(0, 11, 0, 0));
    assert(output.active == 0);
#ifdef JH_BOOT140
    assert(reads == 2 * (matched + 1) && clears == matched + 1);
    printf("PASS Boot 140 THP: %u matrices byte-identical, pen-only skipped, %u mock reads\n", matched, reads);
#endif
    printf("PASS O80 TLV: %u valid matrices, %u rejections without state changes\n", matched, rejected);
}
