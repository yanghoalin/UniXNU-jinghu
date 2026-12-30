// SPDX-License-Identifier: MIT
// Boot-phase consumers only. The runtime RTC driver retains the board's own implementation.
#include <Uefi.h>
#include <Library/RealTimeClockLib.h>
#include <Library/UefiRuntimeServicesTableLib.h>

EFI_STATUS EFIAPI LibGetTime(EFI_TIME *time, EFI_TIME_CAPABILITIES *caps) {
    if (!time)
        return EFI_INVALID_PARAMETER;
    if (!gRT || !gRT->GetTime || gRT->GetTime == LibGetTime)
        return EFI_NOT_READY;
    return gRT->GetTime(time, caps);
}

EFI_STATUS EFIAPI LibGetWakeupTime(BOOLEAN *enabled, BOOLEAN *pending, EFI_TIME *time) {
    (void)enabled;
    (void)pending;
    (void)time;
    return EFI_UNSUPPORTED;
}

EFI_STATUS EFIAPI LibSetTime(EFI_TIME *time) {
    (void)time;
    return EFI_UNSUPPORTED;
}

EFI_STATUS EFIAPI LibSetWakeupTime(BOOLEAN enabled, EFI_TIME *time) {
    (void)enabled;
    (void)time;
    return EFI_UNSUPPORTED;
}

EFI_STATUS EFIAPI LibRtcInitialize(EFI_HANDLE image, EFI_SYSTEM_TABLE *system) {
    (void)image;
    (void)system;
    // Only the existing runtime driver may initialize the clock.
    return EFI_UNSUPPORTED;
}
