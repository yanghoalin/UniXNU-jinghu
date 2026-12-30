// SPDX-License-Identifier: MIT
// Compare all destination bytes, row tails and guards using ordinary host RAM.
#include "jh_stage.h"
#ifdef JH_COMPARE_STAGE6B
#include "ViolinHalfFb.h"
#else
#include "NativeHalfCodes.h"
#endif
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>

#ifdef NDEBUG
#error Assertions required
#endif

static uint8_t codes[JH_CODES];
static constexpr uint8_t guard = 0x39;
using Buffer = std::vector<uint8_t>;

struct Scenario {
    const Buffer &screen;
    int omit = -1;
    bool duplicate = false;
    bool cancel = false;
    bool extra = false;
    int calls = 0;
    int workers = JH_BANDS;
};

static int run(void *ctx, jh_job *job) {
    Scenario &s = *static_cast<Scenario *>(ctx);
    ++s.calls;
    std::thread threads[JH_BANDS];
    const int skip = s.omit, workers = s.workers;
    assert(workers == 2 || workers == JH_BANDS);
    for (int worker = 0; worker < workers; ++worker)
        threads[worker] = std::thread([=]() {
            for (int i = JH_BANDS - 1 - worker; i >= 0; i -= workers)
                if (i != skip)
                    assert(jh_render_band(job, i));
        });
    for (auto &t : threads)
        if (t.joinable())
            t.join();
    if (s.duplicate)
        assert(!jh_render_band(job, 0));
    if (s.extra)
        assert(!jh_render_band(job, JH_BANDS));
    assert(std::all_of(s.screen.begin(), s.screen.end(), [](uint8_t b) { return b == guard; }));
    return !s.cancel;
}

static void check(unsigned w, unsigned h, size_t stride) {
    size_t sp = w * 8 + 16, scratch = w * 4 + 12, row = w * 4;
    Buffer source(sp * h + 8, 0xbe), stage(scratch * h + 8, guard), screen(stride * h + 8, guard);
    Buffer expected(screen);
    uint8_t reference[JH_CODES];
    for (unsigned i = 0; i < JH_CODES; ++i)
        reference[i] = native_half::code(i, true);
    for (unsigned y = 0; y < h; ++y) {
        for (unsigned x = 0; x < w; ++x) {
            auto p = source.data() + 1 + sp * y + 8 * x;
            auto q = expected.data() + 3 + stride * y + 4 * x;
            for (int c = 0; c < 3; ++c) {
                uint16_t value = uint16_t((y * w + x) * 17 + c * 3191);
                p[c * 2] = uint8_t(value);
                p[c * 2 + 1] = uint8_t(value >> 8);
                q[2 - c] = reference[value];
            }
            q[3] = 255;
        }
    }
    jh_render r{w, h, source.data() + 1, sp, sp * (h - 1) + w * 8, codes,
                {stage.data() + 2, scratch, scratch * (h - 1) + row},
                {screen.data() + 3, stride, stride * (h - 1) + row}};
    const auto invalid = [&](jh_render copy) {
        Scenario s{screen};
        assert(!jh_stage_frame(&copy, run, &s) && s.calls == 0);
    };
    auto v = r;
    v.source_length--; invalid(v);
    v = r; v.staging.length--; invalid(v);
    v = r; v.destination.length--; invalid(v);
    v = r; v.source_pitch = SIZE_MAX; invalid(v);
    v = r; v.destination.pitch = row - 1; invalid(v);
    v = r; v.staging.data = v.destination.data + 1; invalid(v);
    v = r; v.codes = v.destination.data; invalid(v);
    v = r; v.destination.data = source.data() + 2; invalid(v);
    v = r; --v.width; invalid(v);
    for (int omit = 0; omit < JH_BANDS; ++omit) {
        Scenario missing{screen, omit};
        assert(!jh_stage_frame(&r, run, &missing));
    }
    Scenario duplicate{screen, -1, true}, cancelled{screen, -1, false, true};
    Scenario extra{screen, -1, false, false, true}, success{screen};
    assert(!jh_stage_frame(&r, run, &duplicate));
    assert(!jh_stage_frame(&r, run, &cancelled));
    assert(!jh_stage_frame(&r, run, &extra));
    Scenario pair{screen};
    pair.workers = 2;
    for (int omit = 0; omit < JH_BANDS; ++omit) {
        pair.omit = omit;
        assert(!jh_stage_frame(&r, run, &pair));
    }
    pair.omit = -1;
    std::fill(stage.begin(), stage.end(), guard);
    assert(jh_stage_frame(&r, run, &pair) && screen == expected);
    std::fill(screen.begin(), screen.end(), guard);
    std::fill(stage.begin(), stage.end(), guard);
    assert(jh_stage_frame(&r, run, &success) && success.calls == 1);
    assert(screen == expected && stage[0] == guard && stage[1] == guard);
    for (unsigned y = 0; y < h; ++y)
        for (size_t x = row; x < scratch; ++x)
            assert(stage[2 + scratch * y + x] == guard);
#ifdef JH_COMPARE_STAGE6B
    Buffer peer(row * h, guard), target(screen.size(), guard);
    assert(violin6a::band(peer.data(),row,peer.size(),r.rgba16,sp,r.source_length,w,h,0,h,codes));
    bool ok = violin6b::present(target.data()+3,stride,r.destination.length,
                                peer.data(),peer.size(),w,h,true);
    assert(ok == (w == 3200));
    if (ok)
        assert(target == screen);
    else
        assert(std::all_of(target.begin(), target.end(), [](uint8_t b){ return b == guard; }));
#endif
    std::printf("PASS %ux%u stride=%zu byte comparison, incomplete jobs and padding\n", w, h, stride);
}

int main() {
    uint16_t invalid[255] = {};
    assert(!jh_make_codes(codes, invalid));
    assert(jh_make_codes(codes, native_half::kEncoded));
    for (unsigned i = 0; i < JH_CODES; ++i)
        assert(codes[i] == native_half::code(i, true));
    assert(!jh_render_band(nullptr, 0));
    check(3200, 2136, 3200 * 4);
    check(2136, 3200, 2144 * 4);
    std::puts("PASS 65536 encoded channel values, 2 and 4 workers, four bands");
}
