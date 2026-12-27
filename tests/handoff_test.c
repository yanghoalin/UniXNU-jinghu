// Host-only interface test. Handoff and EFI services point to local arrays.
// The firmware driver's storage publication function is replaced by a counter.
#include <PiDxe.h>
#include <Guid/Fdt.h>
#include <Library/HobLib.h>
#include <assert.h>
#include <libfdt.h>
#include <stdio.h>
#include <string.h>

#ifdef NDEBUG
#error Tests require assertions
#endif
#define DEBUG(x) ((void)0)
#define CopyMem(a, b, n) memcpy((a), (b), (n))
#define FdtCheckHeader fdt_check_header
#define FdtTotalSize fdt_totalsize
typedef struct fdt_header FDT_HEADER;
EFI_GUID gFdtTableGuid = FDT_TABLE_GUID;
static EFI_CONFIGURATION_TABLE table;
static UINT64 source[2048], target[2048], synthetic_handoff[2];
static struct {
    EFI_HOB_GUID_TYPE head;
    UINT64 argument;
} record;
static int present, requests;
static UINT64 ReadUnaligned64(const UINT64 *input) {
    UINT64 value;
    memcpy(&value, input, 8);
    return value;
}
static void PublishInitrd(void *fdt) {
    assert(fdt == target && !fdt_check_header(fdt));
    requests++;
}
static EFI_STATUS EFIAPI allocate(EFI_ALLOCATE_TYPE kind, EFI_MEMORY_TYPE type, UINTN count,
                                  EFI_PHYSICAL_ADDRESS *dest) {
    assert(kind == AllocateAnyPages && type == EfiBootServicesData && count <= sizeof(target) / 4096);
    *dest = (UINTN)target;
    return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI install(EFI_GUID *id, VOID *data) {
    assert(!memcmp(id, &gFdtTableGuid, sizeof(*id)) && data == target);
    table.VendorGuid = *id;
    table.VendorTable = data;
    return EFI_SUCCESS;
}
static EFI_BOOT_SERVICES services = {.AllocatePages = allocate, .InstallConfigurationTable = install};
static EFI_BOOT_SERVICES *gBS = &services;

#include "handoff_subset.h"

VOID *EFIAPI GetFirstGuidHob(const EFI_GUID *id) {
    assert(id && !memcmp(id, &mUniXnuEntryArgHobGuid, sizeof(*id)));
    return present ? &record.head : NULL;
}

int main(int argc, char **argv) {
    assert(argc == 2);
    FILE *file = fopen(argv[1], "rb");
    assert(file);
    size_t n = fread(source, 1, sizeof(source), file);
    fclose(file);
    assert(n < sizeof(source) && !fdt_check_full(source, n));
    EFI_SYSTEM_TABLE sys = {
        .BootServices = &services, .ConfigurationTable = &table, .NumberOfTableEntries = 1};
    synthetic_handoff[1] = (UINTN)source;
    assert(O1FdtDxeInitialize(NULL, &sys) == EFI_NOT_FOUND);
    synthetic_handoff[0] = O1_FDT_HANDOFF_MAGIC;
    assert(O1FdtDxeInitialize(NULL, &sys) == EFI_SUCCESS);
    assert(table.VendorTable == target && !memcmp(target, source, n));
    assert(UniXNURamDiskDxeEntry(NULL, &sys) == EFI_SUCCESS && !requests);
    present = 1;
    record.head.Header.HobLength = sizeof(record.head) + 4;
    assert(UniXNURamDiskDxeEntry(NULL, &sys) == EFI_COMPROMISED_DATA && !requests);
    record.head.Header.HobLength = sizeof(record.head) + 8;
    record.argument = (UINTN)target + 1;
    assert(UniXNURamDiskDxeEntry(NULL, &sys) == EFI_SUCCESS && !requests);
    record.argument = (UINTN)target;
    assert(UniXNURamDiskDxeEntry(NULL, &sys) == EFI_SUCCESS && requests == 1);
    puts("PASS table alone returns success without publish; matching synthetic HOB invokes the stub "
         "once");
    return 0;
}
