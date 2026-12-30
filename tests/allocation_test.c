// Run DarwinBoot's actual GetMap, RunEnd and AllocateWindow routines with
// in-memory EFI descriptors. Nothing is allocated at a physical address.
#include <Uefi.h>
#include <assert.h>
#include <string.h>
#include <stdio.h>
#include "window.h"

#ifdef NDEBUG
#error Tests require assertions
#endif
static EFI_MEMORY_DESCRIPTOR map[8], buffer[512];
static UINTN count, requests, attempts, diagnostics;
static int refuse_first, used;
static UINT64 requested[8];

static void region(UINT32 type, UINT64 lo, UINT64 hi) {
    assert(count < 8 && hi > lo && !((lo | hi) & 4095));
    map[count++] =
        (EFI_MEMORY_DESCRIPTOR){.Type = type, .PhysicalStart = lo, .NumberOfPages = (hi - lo) >> 12};
}
static VOID *AllocatePool(UINTN size) {
    assert(!used && size <= sizeof(buffer));
    used = 1;
    return buffer;
}
static VOID FreePool(VOID *ptr) {
    assert(used && ptr == buffer);
    used = 0;
}
static EFI_STATUS EFIAPI get_map(UINTN *bytes, EFI_MEMORY_DESCRIPTOR *out, UINTN *key, UINTN *stride,
                                 UINT32 *version) {
    *key = 20;
    *stride = sizeof(*map) + 8;
    *version = EFI_MEMORY_DESCRIPTOR_VERSION;
    UINTN size = count * (*stride);
    if (!out || *bytes < size) {
        *bytes = size;
        return EFI_BUFFER_TOO_SMALL;
    }
    *bytes = size;
    for (UINTN i = 0; i < count; i++)
        memcpy((UINT8 *)out + i * (*stride), map + i, sizeof(*map));
    return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI pages(EFI_ALLOCATE_TYPE how, EFI_MEMORY_TYPE type, UINTN n,
                               EFI_PHYSICAL_ADDRESS *pa) {
    assert(how == AllocateAddress && type == EfiLoaderCode && n == requests / 4096);
    assert(attempts < 8 && !(*pa & 4095));
    requested[attempts++] = *pa;
    if (refuse_first && attempts == 1)
        return EFI_OUT_OF_RESOURCES;
    return EFI_SUCCESS;
}
static EFI_BOOT_SERVICES services = {.GetMemoryMap = get_map, .AllocatePages = pages};
static EFI_BOOT_SERVICES *gBS = &services;
static void UnicodeSPrint(CHAR16 *s, UINTN size, const CHAR16 *fmt, ...) {
    assert(s && fmt && size >= 2);
    s[0] = 0;
}
static void DiagDraw(const CHAR16 *s, UINTN row) {
    assert(s && row < 8);
    diagnostics++;
}
#include "allocation_subset.h"

static void reset(void) {
    count = attempts = diagnostics = 0;
    refuse_first = 0;
}
static UINT64 simulate(UINT64 bias, UINT64 size, int ok) {
    attempts = diagnostics = 0;
    KERNEL kernel = {.Base = 0xfffffe0000000000ULL + bias};
    EFI_PHYSICAL_ADDRESS answer = 0;
    requests = size;
    EFI_STATUS status = AllocateWindow(&kernel, size, &answer);
    assert(!used);
    if (ok)
        assert(status == EFI_SUCCESS && answer && !diagnostics);
    else
        assert(status == EFI_OUT_OF_RESOURCES && !answer && diagnostics);
    return answer;
}

// Compare capacity, not the first address picked. DarwinBoot tries descriptors
// in firmware order while the diagnostic reports the largest sorted interval.
static int compare_capacity(UINT64 bias) {
    jh_region scratch[8];
    const jh_region limits = {MAIN_START, MAIN_END, 0};
    for (UINTN i = 0; i < count; ++i) {
        UINT64 lo = map[i].PhysicalStart;
        scratch[i] = (jh_region){lo, lo + (map[i].NumberOfPages << 12),
                                  map[i].Type == EfiConventionalMemory};
    }
    jh_window best;
    assert(jh_largest(scratch, count, limits, bias, &best));
    int fits = best.length >= REQUEST;
    UINT64 chosen = simulate(bias, REQUEST, fits);
    if (fits)
        assert((chosen & JH_BLOCK_MASK) == bias);
    return fits;
}

static unsigned compare_layouts(void) {
    unsigned changes = 0;
    for (unsigned bits = 0; bits < 256; ++bits) {
        for (unsigned reverse = 0; reverse <= 1; ++reverse) {
            for (unsigned skew = 0; skew <= 1; ++skew) {
                reset();
                for (unsigned i = 0; i < 8; ++i) {
                    unsigned slot = reverse ? 7 - i : i;
                    UINT64 lo = 0x110000000ULL + slot * 0x20000000ULL + skew * 4096;
                    region((bits & (1u << slot)) ? EfiConventionalMemory : EfiReservedMemoryType,
                           lo, lo + 0x20000000ULL);
                }
                int zero = compare_capacity(0);
                int sample = compare_capacity(JH_O80_SAMPLE_BIAS);
                assert(zero || !sample);
                if (zero != sample)
                    ++changes;
                compare_capacity(0x4000);
                compare_capacity(0x1ffc000);
            }
        }
    }
    return changes;
}

int main(void) {
    // One free descriptor, modelled on the 12 GiB community firmware table.
    reset();
    region(EfiConventionalMemory, MAIN_START, MAIN_END);
    assert(simulate(0, REQUEST, 1) == MAIN_START);
    assert(simulate(JH_O80_SAMPLE_BIAS, REQUEST, 1) == 0x10d004000ULL);
    assert(simulate(0x4000, REQUEST, 1) == MAIN_START + 0x4000);
    assert(simulate(0x1ffc000, REQUEST, 1) == MAIN_START + 0x1ffc000);
    simulate(0, 0x200000000ULL, 0);
    // Adjacent spans may be coalesced even when the map is unordered.
    reset();
    region(EfiConventionalMemory, 0x170000000ULL, 0x1d0000000ULL);
    region(EfiConventionalMemory, 0x110000000ULL, 0x170000000ULL);
    assert(simulate(0, REQUEST, 1) == 0x110000000ULL);
    simulate(JH_O80_SAMPLE_BIAS, REQUEST, 0);
    simulate(0x4000, REQUEST, 0);
    // Four KiB reserved in the middle prevents the otherwise valid allocation.
    reset();
    region(EfiConventionalMemory, 0x110000000ULL, 0x170000000ULL);
    region(EfiReservedMemoryType, 0x170000000ULL, 0x170001000ULL);
    region(EfiConventionalMemory, 0x170001000ULL, 0x1e0000000ULL);
    simulate(0, REQUEST, 0);
    assert(!attempts);
    // A later conventional span can be picked even beyond the static DTS end.
    region(EfiConventionalMemory, 0x200001000ULL, MAIN_END);
    assert(simulate(0, REQUEST, 1) == 0x202000000ULL);
    // Failure at the first candidate must try a second free span.
    reset();
    refuse_first = 1;
    region(EfiConventionalMemory, MAIN_START, 0x1f0000000ULL);
    region(EfiConventionalMemory, 0x200000000ULL, MAIN_END);
    assert(simulate(0, REQUEST, 1) == 0x200000000ULL);
    assert(attempts == 2 && requested[0] == MAIN_START);
    // Earlier banks are considered in descriptor order, not in ADT order.
    reset();
    region(EfiConventionalMemory, 0x800000000ULL, 0x900000000ULL);
    region(EfiConventionalMemory, MAIN_START, MAIN_END);
    assert(simulate(0, REQUEST, 1) == 0x800000000ULL);
    unsigned changes = compare_layouts();
    assert(changes);
    printf("PASS 12 targeted allocations and 4096 capacity comparisons, "
           "%u of 1024 maps lose the zero-bias fit at the sample bias\n", changes);
    return 0;
}
