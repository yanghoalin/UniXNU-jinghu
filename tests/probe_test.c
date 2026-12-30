// SPDX-License-Identifier: MIT
// Host harness: the protocol table exposes only three permitted operations.
#include <Uefi.h>
#include <Guid/Fdt.h>
#include <Protocol/GraphicsOutput.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "window.h"
#include "topology.h"
#include "WindowSize.h"
#ifdef NDEBUG
#error Do not disable the test assertions
#endif
EFI_STATUS EFIAPI JHProbe(EFI_HANDLE image, EFI_SYSTEM_TABLE *s);

static unsigned mode, lines;
static unsigned char storage[JH_FDT_LIMIT + 4096];
static unsigned char *dtb;
static char report[48][80];
static EFI_GRAPHICS_OUTPUT_MODE_INFORMATION info = {.HorizontalResolution = 3200,
                                                    .VerticalResolution = 2136,
                                                    .PixelsPerScanLine = 3200,
                                                    .PixelFormat =
                                                        PixelBlueGreenRedReserved8BitPerColor};
static EFI_GRAPHICS_OUTPUT_PROTOCOL_MODE current = {.Info = &info,
                                                    .SizeOfInfo = sizeof(info),
                                                    .FrameBufferBase = 0x24200000ULL,
                                                    .FrameBufferSize = 3200 * 2136 * 4};
static EFI_GRAPHICS_OUTPUT_PROTOCOL output = {.Mode = &current};

static EFI_STATUS EFIAPI print_line(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self, CHAR16 *s) {
    (void)self;
    assert(lines < 48);
    unsigned i = 0;
    for (; s[i]; i++) {
        assert(i < 79 && s[i] < 128);
        report[lines][i] = (char)s[i];
    }
    report[lines++][i] = 0;
    return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI locate(EFI_GUID *id, void *reg, void **p) {
    EFI_GUID expected = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
    assert(!memcmp(id, &expected, sizeof(expected)) && reg == NULL);
    if (mode == 1)
        return EFI_NOT_FOUND;
    *p = &output;
    return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI read_map(UINTN *bytes, EFI_MEMORY_DESCRIPTOR *map, UINTN *key, UINTN *stride,
                                  UINT32 *version) {
    *stride = sizeof(*map) + 8;
    *key = 5;
    *version = EFI_MEMORY_DESCRIPTOR_VERSION;
    assert(*bytes >= 4 * (*stride));
    *bytes = 4 * (*stride);
    const EFI_MEMORY_DESCRIPTOR entries[] = {
        {.Type = EfiConventionalMemory, .PhysicalStart = 0x180000000ULL, .NumberOfPages = 0x100000},
        {.Type = EfiReservedMemoryType, .PhysicalStart = 0x100000000ULL, .NumberOfPages = 0xc000},
        {.Type = EfiConventionalMemory, .PhysicalStart = 0x10c000000ULL, .NumberOfPages = 0x74000},
        {.Type = EfiConventionalMemory,
         .PhysicalStart = 0x280000000ULL,
         .NumberOfPages = 0x7fffe,
         .Attribute = EFI_MEMORY_RUNTIME}};
    for (unsigned i = 0; i < 4; i++)
        memcpy((UINT8 *)map + i * (*stride), &entries[i], sizeof(*map));
    if (mode >= 8) {
        EFI_MEMORY_DESCRIPTOR extra = {.Type = mode == 9 ? EfiConventionalMemory : EfiBootServicesData,
                                       .PhysicalStart = (UINT64)(UINTN)dtb,
                                       .NumberOfPages = JH_FDT_LIMIT >> 12};
        if (mode == 10)
            extra.Attribute = EFI_MEMORY_RUNTIME;
        memcpy((UINT8 *)map + *bytes, &extra, sizeof(extra));
        *bytes += *stride;
    }
    if (mode == 2)
        *stride = 0;
    if (mode == 3)
        return EFI_BUFFER_TOO_SMALL;
    if (mode == 4)
        map->NumberOfPages = MAX_UINT64;
    if (mode == 5)
        map->PhysicalStart = 0x170000000ULL;
    if (mode == 6)
        (*version)++;
    if (mode == 7)
        (*bytes)--;
    return EFI_SUCCESS;
}

static void check_application(void) {
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL console = {.OutputString = print_line};
    EFI_BOOT_SERVICES services = {.GetMemoryMap = read_map, .LocateProtocol = locate};
    EFI_CONFIGURATION_TABLE table = {.VendorGuid = FDT_TABLE_GUID, .VendorTable = &table};
    EFI_SYSTEM_TABLE sys = {.ConOut = &console,
                            .BootServices = &services,
                            .NumberOfTableEntries = 1,
                            .ConfigurationTable = &table};
    assert(JHProbe(NULL, NULL) == EFI_INVALID_PARAMETER);
    assert(JHProbe(NULL, &sys) == EFI_SUCCESS);
    assert(lines == 14 && strstr(report[0], "0000000000000001"));
    assert(strstr(report[12], "O80 FDT accepted 0x0000000000000000"));
    assert(strstr(report[1], "0000000000000c80") && strstr(report[2], "0000000000000858"));
    assert(strstr(report[6], "0000000000000000"));
    assert(strstr(report[7], "0000000024200000") && strstr(report[8], "0000000000000001"));
    assert(strstr(report[9], "000000010c000000"));
    assert(strstr(report[10], "0000000174000000"));
    // Portrait, explicitly padded to a whole number of 64-byte scan lines.
    info.HorizontalResolution = 2136;
    info.VerticalResolution = 3200;
    info.PixelsPerScanLine = 2144;
    current.FrameBufferSize = 2144 * 3200 * 4;
    lines = 0;
    assert(JHProbe(NULL, &sys) == EFI_SUCCESS && lines == 14);
    assert(strstr(report[6], "0000000000000000") && strstr(report[8], "0000000000000001"));
    current.FrameBufferBase = 0x20000000ULL;
    lines = 0;
    assert(JHProbe(NULL, &sys) == EFI_SUCCESS && lines == 14);
    assert(strstr(report[6], "0000000000000000") && strstr(report[8], "0000000000000000"));
    EFI_GRAPHICS_OUTPUT_MODE_INFORMATION valid_info = info;
    EFI_GRAPHICS_OUTPUT_PROTOCOL_MODE valid_mode = current;
    for (int bad = 0; bad < 6; bad++) {
        info = valid_info;
        current = valid_mode;
        lines = 0;
        if (bad == 0)
            info.PixelFormat = PixelBltOnly;
        if (bad == 1)
            info.PixelsPerScanLine = 2135;
        if (bad == 2)
            current.FrameBufferSize--;
        if (bad == 3)
            current.FrameBufferBase = 0;
        if (bad == 4)
            current.FrameBufferBase = MAX_UINT64 - 3;
        if (bad == 5)
            current.FrameBufferBase++;
        assert(JHProbe(NULL, &sys) == EFI_SUCCESS && lines == 12);
        assert(strstr(report[6], "DarwinBoot video status 0x8"));
    }
    info = valid_info;
    current = valid_mode;
    sys.NumberOfTableEntries = 0;
    for (mode = 1; mode <= 7; mode++) {
        lines = 0;
        EFI_STATUS status = JHProbe(NULL, &sys);
        if (mode == 1) {
            assert(status == EFI_SUCCESS && strstr(report[0], "0000000000000000"));
            assert(strstr(report[1], "GOP unavailable"));
        } else
            assert(status == (mode == 3 ? EFI_BUFFER_TOO_SMALL : EFI_COMPROMISED_DATA));
    }
}
static void check_runs(void) {
    const jh_region limits = {0x100000000ULL, 0x300000000ULL, 0};
    jh_region regs[] = {{0x200000000ULL, 0x300000000ULL, 1},
                        {0x1ff000000ULL, 0x200000000ULL, 0},
                        {0x110001000ULL, 0x1ff000000ULL, 1},
                        {0x800000000ULL, 0x840000000ULL, 1}};
    jh_window w;
    assert(jh_largest(regs, 4, limits, 0, &w));
    assert(w.runs == 2 && w.start == 0x200000000ULL && w.length == 0x100000000ULL);
    assert(jh_largest(regs, 1, limits, 0, &w) && w.start == 0x112000000ULL);
    assert(jh_largest(regs, 1, limits, JH_O80_SAMPLE_BIAS, &w) && w.start == 0x113004000ULL);
    assert(!jh_largest(regs, 1, limits, 0x2000000, &w));
    assert(!jh_largest(regs, 1, limits, 1, &w));
    regs[0].end++;
    assert(!jh_largest(regs, 1, limits, 0, &w));
    assert(!jh_largest(regs, 2049, limits, 0, &w));
    assert(!jh_largest(NULL, 1, limits, 0, &w));
    assert(DarwinWindowSizeValid(0xc0000000ULL));
    assert(!DarwinWindowSizeValid(0x1f3ffe000ULL));
}
static void tree_test(const char *path, int factory) {
    dtb = (unsigned char *)(((uintptr_t)storage + 4095) & ~(uintptr_t)4095);
    FILE *file = fopen(path, "rb");
    assert(file);
    size_t n = fread(dtb, 1, JH_FDT_LIMIT, file);
    assert(n > 40 && n < JH_FDT_LIMIT && feof(file));
    fclose(file);
    jh_topology out;
    assert(!jh_describe(dtb, 39, &out));
    assert(!jh_describe(dtb, n - 1, &out));
    assert(!jh_describe(dtb + 1, n - 1, &out));
    dtb[0] ^= 1;
    assert(!jh_describe(dtb, n, &out));
    dtb[0] ^= 1;
    assert(jh_describe(dtb, n, &out));
    assert(out.bank_count == 3 && out.banks[1].start == 0x100000000ULL);
    jh_region prefix;
    assert(jh_main_prefix(&out, &prefix) && prefix.start == 0x10c000000ULL);
    assert(prefix.end == (factory ? 0x1ffffe000ULL : 0x140000000ULL));
    assert(!jh_listed(&out, 0x24200000, 4096) && !jh_listed(&out, MAX_UINT64 - 1, 8));
    if (factory) {
        assert(out.total == 0x200000000ULL && out.fixed == 26 && out.dynamic == 10 &&
               !out.initrd_bytes);
        assert(jh_listed(&out, 0x110000000ULL, 0xc0000000ULL));
    } else {
        assert(out.total == 0x300000000ULL && out.fixed == 4 && out.dynamic == 1);
        assert(out.initrd_bytes == 0x2000000 && out.header_reserved == 1);
        assert(!jh_listed(&out, 0x110000000ULL, 0xc0000000ULL));
        assert(!jh_listed(&out, 0x05000000ULL, 0x1000));
        assert(!jh_listed(&out, 0x0a000000ULL, 0x1000));
        assert(jh_listed(&out, 0x220000000ULL, 0x1000));
    }
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL console = {.OutputString = print_line};
    EFI_BOOT_SERVICES services = {.GetMemoryMap = read_map, .LocateProtocol = locate};
    EFI_CONFIGURATION_TABLE table[2] = {{.VendorGuid = FDT_TABLE_GUID, .VendorTable = dtb},
                                        {.VendorGuid = FDT_TABLE_GUID, .VendorTable = dtb}};
    EFI_SYSTEM_TABLE sys = {.ConOut = &console,
                            .BootServices = &services,
                            .NumberOfTableEntries = 1,
                            .ConfigurationTable = table};
    for (mode = 8; mode <= 11; mode++) {
        lines = 0;
        sys.NumberOfTableEntries = mode == 11 ? 2 : 1;
        assert(JHProbe(NULL, &sys) == EFI_SUCCESS);
        if (mode == 8) {
            assert(strstr(report[12], "O80 FDT accepted 0x0000000000000001"));
            assert(strstr(report[13], factory ? "0000000200000000" : "0000000300000000"));
            assert(strstr(report[lines - 5], "0000000001004000"));
            assert(strstr(report[lines - 4], "000000010d004000"));
            assert(strstr(report[lines - 3], factory ? "00000000f2ffa000" : "0000000032ffc000"));
            assert(strstr(report[lines - 2], factory ? "0000000000000001" : "0000000000000000"));
        } else
            assert(strstr(report[12], "O80 FDT accepted 0x0000000000000000"));
    }
}

int main(int argc, char **argv) {
    assert(argc == 2 || argc == 3);
    check_application();
    check_runs();
    tree_test(argv[1], 0);
    if (argc == 3)
        tree_test(argv[2], 1);
    puts("PASS EFI service mocks, map bounds, runtime exclusions, DarwinBoot video (3 valid / 6 "
         "rejected) and window limits");
    return 0;
}
