// Test entry appended to the upstream harness definitions at build time.
#include <stdio.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
int main(void) {
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
#endif
    static UINT8 bytes[65536];
    size_t n = fread(bytes, 1, sizeof(bytes), stdin);
    UINT64 window = 0, floor = 0;
    UINTN excluded = 0, capacity = 0, inputs = 0;
    if (n == sizeof(bytes) || !parse(bytes, n, &window, &excluded, &capacity, &inputs, &floor)) {
        puts("REJECT");
        return 0;
    }
    if (capacity || floor || excluded != MAX_UINTN || inputs != MAX_UINTN)
        return 2;
    // Synthetic, non-page-sized inputs exercise the real placement arithmetic.
    UINT64 locations[7];
    const UINT64 start = 0x110000000ULL;
    const UINT64 sizes[6] = {SIZE_16KB, n, 1234567, 8191, 0, 0};
    layout_test(start, 0x2000031ULL, n, sizes[2], sizes[3], 0, 0, locations);
    if (locations[0] < start + 0x2000031ULL)
        return 3;
    for (unsigned i = 0; i < 6; ++i) {
        if (locations[i] % SIZE_16KB)
            return 4;
        UINT64 next = i < 5 ? locations[i + 1] : start + locations[6];
        if (next < locations[i] + sizes[i] || next > start + window)
            return 5;
    }
    printf("%llu\n", (unsigned long long)window);
    return 0;
}
