// SPDX-License-Identifier: MIT
// Exercise upstream Boot.c up to its protocol call. No hardware or kernel execution.
#include "Internal.h"
#include <Guid/Fdt.h>
#include <assert.h>
#include <string.h>
#include <stdlib.h>

#ifdef NDEBUG
#error Host checks require assertions
#endif

EFI_GUID gUniXNULoaderProtocolGuid;
EFI_GUID gFdtTableGuid;
EFI_RUNTIME_SERVICES *gRT;

static EFI_HANDLE expected_volume;
static const char *expected_args;
static unsigned calls, lookups;
static UNIXNU_LOADER_PROTOCOL loader;
static BOOLEAN present;

static EFI_STATUS EFIAPI intercept(UNIXNU_LOADER_PROTOCOL *self,
                                    const UNIXNU_LOADER_BOOT_REQUEST *request) {
    assert(self == &loader && request && request->Volume == expected_volume);
    assert(!StrCmp(request->KernelPath, L"\\EFI\\UniXNU\\Payloads\\kernel.macho"));
    assert(request->BootArgs && StrLen(request->BootArgs) == strlen(expected_args));
    for (size_t i = 0; expected_args[i]; i++)
        assert(request->BootArgs[i] == (unsigned char)expected_args[i]);
    assert(!request->DeviceTree && !request->DeviceTreeSize);
    assert(!request->Ramdisk && !request->RamdiskSize);
    assert(!request->Kexts && !request->KextCount);
    calls++;
    return EFI_NOT_STARTED;
}

static EFI_STATUS EFIAPI locate(EFI_GUID *guid, VOID *key, VOID **result) {
    assert(guid == &gUniXNULoaderProtocolGuid && !key);
    lookups++;
    if (!present)
        return EFI_NOT_FOUND;
    *result = &loader;
    return EFI_SUCCESS;
}

void replay_xnu(EFI_HANDLE image, UNIXNU_CONFIG *config, EFI_HANDLE volume, const char *args) {
    assert(!config->Error[0] && config->Volume == volume && config->EntryCount == 1);
    assert(config->DefaultIndex == 0 && config->Entries[0].Type == UniXNUEntryXnu);
    assert(!strcmp(config->Entries[0].Id, "xnu"));
    expected_volume = volume;
    expected_args = args;
    gBS->LocateProtocol = locate;
    const struct {
        BOOLEAN installed;
        UINT32 revision;
        UNIXNU_LOADER_BOOT callback;
        EFI_STATUS expected;
    } cases[] = {
        {FALSE, UNIXNU_LOADER_REVISION, intercept, EFI_UNSUPPORTED},
        {TRUE, 0xDEAD, intercept, EFI_UNSUPPORTED},
        {TRUE, UNIXNU_LOADER_REVISION, NULL, EFI_UNSUPPORTED},
        {TRUE, UNIXNU_LOADER_REVISION_1, intercept, EFI_NOT_STARTED},
        {TRUE, UNIXNU_LOADER_REVISION, intercept, EFI_NOT_STARTED},
    };
    for (size_t i = 0; i < ARRAY_SIZE(cases); i++) {
        calls = lookups = 0;
        present = cases[i].installed;
        loader.Revision = cases[i].revision;
        loader.Boot = cases[i].callback;
        assert(UniXNUBootEntry(image, config, config->Entries) == cases[i].expected);
        assert(lookups == 1 && calls == (cases[i].expected == EFI_NOT_STARTED));
    }
    gBS->LocateProtocol = NULL;
}

// Boundaries of this fixture. An entry requiring injection or initrd publication must fail.
EFI_STATUS EFIAPI EfiGetSystemConfigurationTable(EFI_GUID *guid, VOID **table) {
    assert(guid == &gFdtTableGuid);
    *table = NULL;
    return EFI_NOT_FOUND;
}

EFI_STATUS UniXNUSetEntryVariables(UNIXNU_ENTRY *entry) {
    assert(!entry->VariableCount);
    return EFI_SUCCESS;
}

EFI_STATUS UniXNUPrepareDeviceTree(UNIXNU_CONFIG *config, UNIXNU_ENTRY *entry,
                                    VOID **dt, UINTN *size) {
    assert(!config->PatchCount && !entry->Dtb && !entry->PatchCount);
    *dt = NULL;
    *size = 0;
    return EFI_SUCCESS;
}

EFI_STATUS UniXNUInstallInitrd(VOID *data, UINTN size, EFI_HANDLE *handle) {
    abort();
}
void UniXNUUninstallInitrd(EFI_HANDLE handle) {
    assert(!handle);
}

UINT32 EFIAPI ReadUnaligned32(const VOID *ptr) {
    UINT32 value;
    memcpy(&value, ptr, sizeof(value));
    return value;
}
