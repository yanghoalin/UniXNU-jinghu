// SPDX-License-Identifier: MIT
// Compare equal groups within one source snapshot. No timing, scanout, device or previous-frame state.
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
#include "blocks6i.hpp"
#include "ViolinHalfFb.h"
#include "jh_stage.h"
#ifdef NDEBUG
#error Assertions required
#endif

using Bytes = std::vector<uint8_t>;
static uint8_t local_codes[JH_CODES], peer_codes[JH_CODES];
static constexpr unsigned guard = 19;
static constexpr uint8_t sentinel = 0x5a;
enum class Pattern { flat, gradient, alpha, mixed };

static int bands(void *, jh_job *job) {
    for (unsigned i = JH_BANDS; i-- > 0;)
        if (!jh_render_band(job, i)) return 0;
    return 1;
}

static uint64_t colour(Pattern pattern, unsigned x, unsigned y) {
    // Keep adjacent blocks different on gradient lines, including half-float NaNs and infinities.
    unsigned column = pattern == Pattern::gradient || (pattern == Pattern::mixed && (y & 1)) ? x : 0;
    uint64_t n = (y * 911u + column * 37u) & 0xffffu;
    uint64_t pixel = n | ((n ^ 0x7c00u) << 16) | ((n ^ 0xb800u) << 32);
    if (pattern == Pattern::alpha && x % 4 == 3) pixel |= UINT64_C(1) << 63;
    return pixel;
}

template<unsigned K>
static void compare(const jh_render &r, const Bytes &local, Pattern pattern) {
    Bytes other(local.size(), sentinel);
    unsigned calls = 0;
    blocks::convert<K>(other.data()+guard, r.staging.pitch, r.rgba16, r.source_pitch,
                       r.width, r.height, [&](const uint8_t *p) {
        ++calls;
        return violin6a::pixel(p, peer_codes);
    });
    unsigned uniform = pattern == Pattern::flat ? r.height : pattern == Pattern::mixed ? r.height / 2 : 0;
    unsigned expected = uniform * (r.width / K + r.width % K) + (r.height - uniform) * r.width;
    assert(calls == expected && other == local);
    if (K == 16 && pattern == Pattern::flat)
        std::printf("PASS uniform %ux%u K=16 evaluations=%u pixels=%u\n",
                    r.width,r.height,calls,r.width*r.height);
}

static void orientation(unsigned w, unsigned h) {
    const unsigned src_step = 8*w+5, dst_step = 4*w+7;
    Bytes src(src_step*h+2*guard,sentinel), local(dst_step*h+2*guard,sentinel), target(local);
    const jh_render frame = {
        w,h,src.data()+guard,src_step,src_step*h,local_codes,
        {local.data()+guard,dst_step,dst_step*h},{target.data()+guard,dst_step,dst_step*h}
    };
    for (Pattern pattern : {Pattern::flat,Pattern::gradient,Pattern::alpha,Pattern::mixed}) {
        for (unsigned y=0; y<h; ++y)
            for (unsigned x=0; x<w; ++x) {
                uint64_t value=colour(pattern,x,y);
                std::memcpy(src.data()+guard+y*src_step+8*x,&value,sizeof value);
            }
        const Bytes original(src);
        std::fill(local.begin(),local.end(),sentinel);
        assert(jh_prepare_frame(&frame,bands,nullptr));
        compare<4>(frame,local,pattern);
        compare<8>(frame,local,pattern);
        compare<16>(frame,local,pattern);
        assert(src==original && std::all_of(target.begin(), target.end(), [](uint8_t x){return x==sentinel;}));
        for (unsigned y=0; y<h; ++y)
            for (unsigned i=4*w; i<dst_step; ++i) assert(local[guard+y*dst_step+i]==sentinel);
    }
}

int main() {
    violin6a::initCodes(peer_codes);
    assert(jh_make_codes(local_codes,native_half::kEncoded));
    assert(!std::memcmp(local_codes,peer_codes,JH_CODES));
    orientation(3200,2136);
    orientation(2136,3200);
    std::puts("PASS 24 O80/violin full-frame comparisons, K=4/8/16, padding and source intact");
}
