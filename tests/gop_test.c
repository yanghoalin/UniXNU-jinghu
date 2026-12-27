// The pinned callbacks are read into a host-only build directory. All register
// operations are mocks. No firmware image includes this test.
#include <Uefi.h>
#include <assert.h>
#include <stdio.h>
#ifdef NDEBUG
#error Tests require assertions
#endif

static unsigned cancels, submissions, idle_starts, delays, scenario, observations;
static UINT32 interrupt_mask = 0x66000000U;
static EFI_STATUS EFIAPI cancel(EFI_EVENT evt, EFI_TIMER_DELAY type, UINT64 ticks) {
    assert(evt && type == TimerCancel && !ticks);
    cancels++;
    return EFI_SUCCESS;
}
static EFI_BOOT_SERVICES fake_services = {.SetTimer = cancel};
static EFI_BOOT_SERVICES *gBS = &fake_services;
static const UINT64 mock_handoff = 0;
#define FixedPcdGet64(x) 0ULL
static UINT32 MmioRead32(UINTN address);
static VOID MmioWrite32(UINTN address, UINT32 value);
static VOID ArmDataSynchronizationBarrier(void) {}
static VOID MicroSecondDelay(UINTN ticks) {
    assert(ticks == 1000);
    delays++;
}
#include "o1_callbacks.h"

static UINT32 MmioRead32(UINTN address) {
    if (address == DPU_INTR_OFF)
        return interrupt_mask;
    if (address == DPU_SCENE0_CTL_OFF + 4 || address == DPU_SCENE0_CTL_OFF + 8)
        return 0;
    if (address == DPU_SCENE0_DBG0_OFF)
        return DPU_SCENE_IDLE_VAL;
    assert(address == DPU_INTR_OFF + 0x24);
    ++observations;
    if (scenario == 0)
        return observations == 1 ? FRAME_CFG : FRAME_EOF;
    if (scenario == 1)
        return FRAME_UNDERFLOW;
    if (scenario == 2 && idle_starts)
        return FRAME_CFG | FRAME_EOF;
    return 0;
}

static VOID MmioWrite32(UINTN address, UINT32 value) {
    switch (address) {
    case DPU_INTR_OFF:
        interrupt_mask = value;
        break;
    case DPU_INTR_OFF + 0x24:
        assert(value == FRAME_MASK);
        break;
    case DPU_SCENE0_CTL_OFF + 4:
        assert(value == 1);
        break;
    case DPU_SCENE0_CTL_OFF + 8:
        assert(value == 1);
        submissions++;
        break;
    case DPU_SCENE0_START_OFF:
        assert(value == 1);
        idle_starts++;
        break;
    default:
        assert(0 && "Unexpected register operation");
    }
}

int main(void) {
    mRefreshEvent = (EFI_EVENT)&fake_services;
    O1GopRefresh(NULL, NULL);
    assert(!submissions);
    mCommandMode = TRUE;
    mDirty = TRUE;
    O1GopRefresh(NULL, NULL);
    assert(submissions == 1 && !mBusy && !mDirty && observations == 2 && delays == 1);
    assert(!mConsecutiveFailures && interrupt_mask == 0x66000000U);
    mBusy = TRUE;
    O1GopRefresh(NULL, NULL);
    assert(submissions == 1);
    mBusy = FALSE;
    scenario = 1;
    O1GopRefresh(NULL, NULL);
    assert(mConsecutiveFailures == 1 && submissions == 2 && !mBusy);
    scenario = 2;
    O1GopRefresh(NULL, NULL);
    assert(idle_starts == 1 && !mConsecutiveFailures && submissions == 3);
    scenario = 3;
    delays = 0;
    for (int i = 0; i < 5; i++)
        O1GopRefresh(NULL, NULL);
    assert(mConsecutiveFailures == 4 && submissions == 7 && delays == 200);
    assert(interrupt_mask == 0x66000000U);
    mConsecutiveFailures = 0;
    scenario = 0;
    observations = 0;
    O1GopRefresh(NULL, NULL);
    assert(submissions == 8 && mCommandMode);
    O1GopOnExitBootServices(NULL, NULL);
    assert(cancels == 1 && !mCommandMode);
    O1GopRefresh(NULL, NULL);
    assert(submissions == 8);
    puts("PASS O1 command refresh, idle retry, underflow, timeout cutoff, timer cancellation and no "
         "post-exit submission");
    return 0;
}
