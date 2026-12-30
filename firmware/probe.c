// SPDX-License-Identifier: MIT
// Diagnostic EFI application. No storage, variables, reset, ExitBootServices,
// mode set or raw physical address accesses. No installation or boot logic.
#include <Uefi.h>
#include <Guid/Fdt.h>
#include <Protocol/GraphicsOutput.h>
#include "window.h"
#include "topology.h"
#include "BootVideo.h"

// This standalone EFI program has no EDK II library dependency. The pinned
// DarwinBoot validator uses ZeroMem to clear six words of caller-owned memory.
VOID *EFIAPI ZeroMem(VOID *buffer, UINTN length) {
    volatile UINT8 *p = (volatile UINT8 *)buffer;
    for (UINTN i = 0; i < length; ++i)
        p[i] = 0;
    return buffer;
}

static UINT64 map_space[16384];
static jh_region scratch[2048];
static jh_topology topology;
static EFI_GUID gop_id = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
static EFI_GUID fdt_id = FDT_TABLE_GUID;
static const char *const labels[] = {"GOP width", "GOP height", "GOP stride in pixels",
                                     "GOP pixel format", "GOP buffer bytes"};

static int equal_guid(const EFI_GUID *a, const EFI_GUID *b) {
    const UINT8 *x = (const UINT8 *)a, *y = (const UINT8 *)b;
    for (UINTN i = 0; i < sizeof(*a); i++)
        if (x[i] != y[i])
            return 0;
    return 1;
}

static void line(EFI_SYSTEM_TABLE *s, const char *key, UINT64 n) {
    CHAR16 msg[80];
    UINTN i = 0;
    for (; key[i] && i < 55; i++)
        msg[i] = (CHAR16)key[i];
    msg[i++] = ' ';
    msg[i++] = '0';
    msg[i++] = 'x';
    for (int shift = 60; shift >= 0; shift -= 4)
        msg[i++] = (CHAR16) "0123456789abcdef"[(n >> shift) & 15];
    msg[i++] = '\r';
    msg[i++] = '\n';
    msg[i] = 0;
    s->ConOut->OutputString(s->ConOut, msg);
}

static EFI_STATUS memory(EFI_SYSTEM_TABLE *s, const void *tree) {
    UINTN len = sizeof(map_space), key = 0, stride = 0;
    UINT32 version = 0;
    EFI_STATUS status = s->BootServices->GetMemoryMap(&len, (EFI_MEMORY_DESCRIPTOR *)map_space, &key,
                                                      &stride, &version);
    if (EFI_ERROR(status))
        return status;
    if (stride < sizeof(EFI_MEMORY_DESCRIPTOR) || stride % 8 || len > sizeof(map_space) ||
        len % stride || len / stride > 2048 || !len || version != EFI_MEMORY_DESCRIPTOR_VERSION)
        return EFI_COMPROMISED_DATA;
    UINT64 remaining = 0;
    for (UINTN i = 0; i < len / stride; i++) {
        const EFI_MEMORY_DESCRIPTOR *d =
            (const EFI_MEMORY_DESCRIPTOR *)((UINT8 *)map_space + i * stride);
        if (d->NumberOfPages > ((MAX_UINT64 - d->PhysicalStart) >> 12))
            return EFI_COMPROMISED_DATA;
        scratch[i] =
            (jh_region){d->PhysicalStart, d->PhysicalStart + (d->NumberOfPages << 12),
                        d->Type == EfiConventionalMemory && !(d->Attribute & EFI_MEMORY_RUNTIME)};
        // O1FdtDxe installs a page-allocated copy in EfiBootServicesData.
        // Bound all reads to that descriptor and the firmware's 2 MiB limit.
        UINT64 address = (UINT64)(UINTN)tree;
        if (tree && d->Type == EfiBootServicesData && !(d->Attribute & EFI_MEMORY_RUNTIME) &&
            !(address & 4095) && address >= scratch[i].start && address < scratch[i].end)
            remaining = scratch[i].end - address;
    }
    jh_window w;
    jh_region bank1 = {0x100000000ULL, 0x300000000ULL, 0};
    if (!jh_largest(scratch, len / stride, bank1, 0, &w))
        return EFI_COMPROMISED_DATA;
    line(s, "Bank1 free start", w.start);
    line(s, "Bank1 free bytes (zero bias)", w.length);
    line(s, "Bank1 aligned runs", w.runs);
    int valid = remaining && jh_describe(tree, (size_t)remaining, &topology);
    line(s, "O80 FDT accepted", valid);
    if (valid) {
        line(s, "FDT RAM total", topology.total);
        line(s, "FDT banks", topology.bank_count);
        for (size_t i = 0; i < topology.bank_count; i++) {
            line(s, "Bank start", topology.banks[i].start);
            line(s, "Bank end exclusive", topology.banks[i].end);
        }
        line(s, "FDT fixed extents incl. initrd", topology.fixed);
        line(s, "FDT dynamic requests", topology.dynamic);
        line(s, "Initrd size from chosen", topology.initrd_bytes);
        jh_region prefix = {0};
        jh_window joint = {0};
        int bounded = jh_main_prefix(&topology, &prefix);
        if (bounded && !jh_largest(scratch, len / stride, prefix, JH_O80_SAMPLE_BIAS, &joint))
            return EFI_COMPROMISED_DATA;
        line(s, "FDT header reservations", topology.header_reserved);
        line(s, "Main prefix end (0 if unavailable)", prefix.end);
        line(s, "Sample XNU bias (not read from device)", JH_O80_SAMPLE_BIAS);
        line(s, "EFI and fixed FDT start (sample bias)", joint.start);
        line(s, "EFI and fixed FDT bytes (sample bias)", joint.length);
        line(s, "3 GiB sample only (dynamic unresolved)",
             joint.length >= 0xc0000000ULL && jh_listed(&topology, joint.start, 0xc0000000ULL));
    }
    return EFI_SUCCESS;
}

EFI_STATUS EFIAPI JHProbe(EFI_HANDLE image, EFI_SYSTEM_TABLE *s) {
    (void)image;
    if (!s || !s->BootServices || !s->ConOut || !s->ConOut->OutputString ||
        !s->BootServices->GetMemoryMap || !s->BootServices->LocateProtocol ||
        (s->NumberOfTableEntries && !s->ConfigurationTable))
        return EFI_INVALID_PARAMETER;
    if (s->NumberOfTableEntries > 4096)
        return EFI_COMPROMISED_DATA;
    UINT64 found = 0;
    const void *tree = NULL;
    for (UINTN i = 0; i < s->NumberOfTableEntries; i++) {
        EFI_CONFIGURATION_TABLE *c = &s->ConfigurationTable[i];
        if (equal_guid(&c->VendorGuid, &fdt_id) && c->VendorTable) {
            tree = c->VendorTable;
            found++;
        }
    }
    line(s, "Jinghu: FDT table present", found);
#if defined(__aarch64__)
    UINT64 hz;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(hz));
    line(s, "Counter Hz", hz);
#endif
    EFI_GRAPHICS_OUTPUT_PROTOCOL *gop = NULL;
    EFI_STATUS status = EFI_NOT_FOUND;
    if (s->BootServices->HandleProtocol && s->ConsoleOutHandle)
        status = s->BootServices->HandleProtocol(s->ConsoleOutHandle, &gop_id, (VOID **)&gop);
    if (EFI_ERROR(status))
        status = s->BootServices->LocateProtocol(&gop_id, NULL, (VOID **)&gop);
    if (!EFI_ERROR(status) && gop && gop->Mode && gop->Mode->Info &&
        gop->Mode->SizeOfInfo >= sizeof(EFI_GRAPHICS_OUTPUT_MODE_INFORMATION)) {
        const EFI_GRAPHICS_OUTPUT_MODE_INFORMATION *info = gop->Mode->Info;
        const UINT64 values[] = {info->HorizontalResolution, info->VerticalResolution,
                                 info->PixelsPerScanLine, info->PixelFormat,
                                 gop->Mode->FrameBufferSize};
        for (UINTN i = 0; i < sizeof(labels) / sizeof(labels[0]); ++i)
            line(s, labels[i], values[i]);
        UINT64 video[6];
        EFI_STATUS valid = DarwinBootVideoFromGop(gop, video);
        line(s, "DarwinBoot video status", valid);
        if (!EFI_ERROR(valid)) {
            line(s, "GOP base", video[0]);
            line(s, "GOP inside static logo reservation",
                 video[0] >= 0x24200000ULL && video[0] < 0x34200000ULL &&
                     gop->Mode->FrameBufferSize <= 0x34200000ULL - video[0]);
        }
    } else
        line(s, "GOP unavailable", 1);
    status = memory(s, found == 1 ? tree : NULL);
    line(s, "Memory map status", status);
    return status;
}
