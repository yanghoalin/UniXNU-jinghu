// SPDX-License-Identifier: MIT
#include <Uefi.h>
#include <Library/RealTimeClockLib.h>
#include <Library/UefiRuntimeServicesTableLib.h>
#include <assert.h>

#ifdef NDEBUG
#error Assertions must be active
#endif

EFI_RUNTIME_SERVICES *gRT;
static EFI_TIME expected;
static EFI_TIME_CAPABILITIES capabilities;
static unsigned calls;

static EFI_STATUS EFIAPI read_time(EFI_TIME *time, EFI_TIME_CAPABILITIES *caps) {
    assert(time == &expected);
    calls++;
    if (!caps)
        return EFI_DEVICE_ERROR;
    assert(caps == &capabilities);
    time->Year = 2026;
    caps->Resolution = 1;
    return EFI_SUCCESS;
}

int main(void) {
    assert(LibGetTime(NULL, NULL) == EFI_INVALID_PARAMETER);
    assert(LibGetTime(&expected, NULL) == EFI_NOT_READY);
    EFI_RUNTIME_SERVICES runtime = {0};
    gRT = &runtime;
    assert(LibGetTime(&expected, NULL) == EFI_NOT_READY);
    gRT->GetTime = LibGetTime;
    assert(LibGetTime(&expected, NULL) == EFI_NOT_READY);
    gRT->GetTime = read_time;
    assert(LibGetTime(&expected, NULL) == EFI_DEVICE_ERROR);
    assert(LibGetTime(&expected, &capabilities) == EFI_SUCCESS);
    assert(expected.Year == 2026 && capabilities.Resolution == 1 && calls == 2);
    assert(LibSetTime(&expected) == EFI_UNSUPPORTED);
    assert(LibSetWakeupTime(TRUE, NULL) == EFI_UNSUPPORTED);
    assert(LibGetWakeupTime(NULL, NULL, NULL) == EFI_UNSUPPORTED);
    assert(LibRtcInitialize(NULL, NULL) == EFI_UNSUPPORTED);
    assert(calls == 2);
    return 0;
}
