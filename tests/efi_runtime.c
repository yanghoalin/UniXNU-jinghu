// SPDX-License-Identifier: MIT
// C runtime for the UniXNU configuration tests. No real protocols, volumes or boot actions.
#include "Internal.h"
#include <assert.h>
#include <ctype.h>
#include <stdlib.h>
#include <string.h>
#ifdef NDEBUG
#error Host checks require assertions
#endif

// One arena per simulated invocation. Track frees, and release the retained
// configuration when discarding the simulated firmware environment.
static void *blocks[1024];
void discard_arena(void) {
    for (size_t i = 0; i < ARRAY_SIZE(blocks); i++) {
        free(blocks[i]);
        blocks[i] = NULL;
    }
}
void *AllocatePool(UINTN n) {
    for (size_t i = 0; i < ARRAY_SIZE(blocks); i++)
        if (!blocks[i]) {
            blocks[i] = malloc(n ? n : 1);
            assert(blocks[i]);
            return blocks[i];
        }
    abort();
}
void FreePool(void *p) {
    assert(p);
    for (size_t i = 0; i < ARRAY_SIZE(blocks); i++)
        if (blocks[i] == p) {
            free(p);
            blocks[i] = NULL;
            return;
        }
    abort();
}
void *AllocateZeroPool(UINTN n) {
    return memset(AllocatePool(n), 0, n);
}
void *AllocateCopyPool(UINTN n, const void *p) {
    return memcpy(AllocatePool(n), p, n);
}
void *ReallocatePool(UINTN old, UINTN n, void *p) {
    void *next = AllocateZeroPool(n);
    if (p) {
        memcpy(next, p, old < n ? old : n);
        FreePool(p);
    }
    return next;
}
void *CopyMem(void *d, const void *s, UINTN n) {
    return memmove(d, s, n);
}
void *ZeroMem(void *p, UINTN n) {
    return memset(p, 0, n);
}
UINT64 RShiftU64(UINT64 n, UINTN count) {
    assert(count < 64);
    return n >> count;
}
UINTN AsciiStrLen(const CHAR8 *s) {
    return strlen(s);
}
UINTN AsciiStrSize(const CHAR8 *s) {
    return strlen(s) + 1;
}
INTN AsciiStrCmp(const CHAR8 *a, const CHAR8 *b) {
    return strcmp(a, b);
}
INTN AsciiStrnCmp(const CHAR8 *a, const CHAR8 *b, UINTN n) {
    return strncmp(a, b, n);
}
INTN AsciiStriCmp(const CHAR8 *a, const CHAR8 *b) {
    for (;; a++, b++) {
        int x = tolower((unsigned char)*a), y = tolower((unsigned char)*b);
        if (x != y || !x)
            return x - y;
    }
}
RETURN_STATUS AsciiStrCpyS(CHAR8 *dest, UINTN n, const CHAR8 *s) {
    if (strlen(s) >= n)
        return RETURN_BUFFER_TOO_SMALL;
    memcpy(dest, s, strlen(s) + 1);
    return RETURN_SUCCESS;
}
UINTN StrLen(const CHAR16 *s) {
    UINTN n = 0;
    while (s[n])
        n++;
    return n;
}
UINTN StrSize(const CHAR16 *s) {
    return (StrLen(s) + 1) * sizeof(CHAR16);
}
INTN StrnCmp(const CHAR16 *a, const CHAR16 *b, UINTN n) {
    for (UINTN i = 0; i < n; i++)
        if (a[i] != b[i] || !a[i])
            return (int)a[i] - (int)b[i];
    return 0;
}
INTN StrCmp(const CHAR16 *a, const CHAR16 *b) {
    return StrnCmp(a, b, MAX_UINTN);
}
RETURN_STATUS StrCpyS(CHAR16 *dest, UINTN n, const CHAR16 *s) {
    if (StrLen(s) >= n)
        return RETURN_BUFFER_TOO_SMALL;
    memcpy(dest, s, StrSize(s));
    return RETURN_SUCCESS;
}
RETURN_STATUS StrCatS(CHAR16 *dest, UINTN n, const CHAR16 *s) {
    UINTN pos = StrLen(dest);
    assert(pos < n);
    return StrCpyS(dest + pos, n - pos, s);
}
// Only presence of the error and selected entry matter in these tests.
// The diagnostic format is preserved literally; there is no EFI console.
void UniXNULog(const CHAR8 *fmt, ...) {}
UINTN AsciiSPrint(CHAR8 *d, UINTN n, const CHAR8 *fmt, ...) {
    assert(AsciiStrCpyS(d, n, fmt) == RETURN_SUCCESS);
    return strlen(d);
}
UINTN AsciiVSPrint(CHAR8 *d, UINTN n, const CHAR8 *fmt, VA_LIST args) {
    return AsciiSPrint(d, n, fmt);
}
UINTN UnicodeSPrint(CHAR16 *d, UINTN n, const CHAR16 *fmt, ...) {
    assert(StrCpyS(d, n / 2, fmt) == RETURN_SUCCESS);
    return StrLen(d);
}
// Forbidden paths. Any attempt to load drivers, resolve images, or inspect
// hardware causes the test to fail immediately.
EFI_SYSTEM_TABLE *gST;
EFI_GUID gEfiFirmwareVolume2ProtocolGuid;
CHAR16 *StrStr(const CHAR16 *a, const CHAR16 *b) {
    abort();
}
RETURN_STATUS AsciiStrToGuid(const CHAR8 *s, GUID *g) {
    abort();
}
void QuickSort(void *buf, const UINTN n, const UINTN size, BASE_SORT_COMPARE cmp, void *swap) {
    abort();
}
const CHAR8 *UniXNUFirmwareCompatible(UINTN *n) {
    abort();
}
CHAR16 *ConvertDevicePathToText(const EFI_DEVICE_PATH_PROTOCOL *p, BOOLEAN a, BOOLEAN b) {
    abort();
}
EFI_DEVICE_PATH_PROTOCOL *AppendDevicePathNode(const EFI_DEVICE_PATH_PROTOCOL *a,
                                               const EFI_DEVICE_PATH_PROTOCOL *b) {
    abort();
}
EFI_DEVICE_PATH_PROTOCOL *DevicePathFromHandle(EFI_HANDLE h) {
    abort();
}
EFI_DEVICE_PATH_PROTOCOL *FileDevicePath(EFI_HANDLE h, const CHAR16 *s) {
    abort();
}
void EfiInitializeFwVolDevicepathNode(MEDIA_FW_VOL_FILEPATH_DEVICE_PATH *p, const EFI_GUID *g) {
    abort();
}
