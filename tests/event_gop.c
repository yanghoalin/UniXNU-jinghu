// SPDX-License-Identifier: MIT
// Host-only Mu scheduling replay. Events are local, all register operations
// record counts, and the synthetic clock advances only under test control.
#include <Uefi.h>
#include <Library/UefiLib.h>
#include <Library/BaseLib.h>
#include <Protocol/Runtime.h>
#include <Protocol/Timer.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#ifdef NDEBUG
#error Assertions required
#endif
#undef DEBUG
#undef ASSERT
#undef ASSERT_LOCKED
#undef CR
#define DEBUG(args) ((void)0)
#define ASSERT(expr) assert(expr)
#define ASSERT_LOCKED(lock) assert((lock)->Lock == EfiLockAcquired)
#define CR(item, type, field, sig) ((type *)((char *)(item) - offsetof(type, field)))
#include <stddef.h>

static int enabled;
static void CoreSetInterruptState(BOOLEAN value) { enabled = value; }
VOID CoreDispatchEventNotifies(EFI_TPL level);
EFI_GUID gIdleLoopEventGuid;
static EFI_TIMER_ARCH_PROTOCOL *gTimer;

INTN EFIAPI HighBitSet64(UINT64 mask) {
    INTN result = -1;
    while (mask) { mask >>= 1; ++result; }
    return result;
}
BOOLEAN EFIAPI IsListEmpty(const LIST_ENTRY *head) {
    return head->ForwardLink == head;
}
LIST_ENTRY *EFIAPI InsertTailList(LIST_ENTRY *head, LIST_ENTRY *item) {
    item->ForwardLink = head;
    item->BackLink = head->BackLink;
    head->BackLink->ForwardLink = item;
    head->BackLink = item;
    return head;
}
LIST_ENTRY *EFIAPI RemoveEntryList(const LIST_ENTRY *item) {
    item->BackLink->ForwardLink = item->ForwardLink;
    item->ForwardLink->BackLink = item->BackLink;
    return item->ForwardLink;
}
BOOLEAN EFIAPI CompareGuid(const GUID *a, const GUID *b) {
    return !memcmp(a, b, sizeof(*a));
}
BOOLEAN EFIAPI IsZeroGuid(const GUID *v) {
    const GUID zero = {0};
    return CompareGuid(v, &zero);
}
#include "mu_events.h"

static unsigned checks, refreshes, submissions, exits, accesses;
static EFI_BOOT_SERVICES services = {.SetTimer = CoreSetTimer};
static EFI_BOOT_SERVICES *gBS = &services;
static const UINT64 mock_handoff = 0;
#define FixedPcdGet64(name) 0ULL
static UINT32 MmioRead32(UINTN address);
static VOID MmioWrite32(UINTN address, UINT32 value);
static void ArmDataSynchronizationBarrier(void) {}
static void MicroSecondDelay(UINTN duration) { assert(!"unexpected DPU timeout"); }
#include "o1_callbacks.h"

static UINT32 MmioRead32(UINTN address) {
    ++accesses;
    assert(!exits && gEfiCurrentTpl == TPL_CALLBACK);
    return address == DPU_INTR_OFF + 0x24 ? FRAME_CFG | FRAME_EOF : 0;
}
static VOID MmioWrite32(UINTN address, UINT32 value) {
    ++accesses;
    assert(!exits && gEfiCurrentTpl == TPL_CALLBACK);
    if (address == DPU_SCENE0_CTL_OFF + 8) ++submissions;
}

static void EFIAPI check_timer(EFI_EVENT event, VOID *context) {
    assert(gEfiCurrentTpl == TPL_HIGH_LEVEL - 1);
    ++checks;
    CoreCheckTimers(event, context);
}
static void EFIAPI refresh(EFI_EVENT event, VOID *context) {
    assert(gEfiCurrentTpl == TPL_CALLBACK);
    ++refreshes;
    O1GopRefresh(event, context);
}
static void EFIAPI on_exit(EFI_EVENT event, VOID *context) {
    assert(gEfiCurrentTpl == TPL_NOTIFY && exits == 0);
    O1GopOnExitBootServices(event, context);
    ++exits;
}

static IEVENT check, redraw, quit;
static void setup(void) {
    assert(gEfiCurrentTpl == TPL_APPLICATION && !gEventPending && IsListEmpty(&mEfiTimerList));
    for (unsigned i = 0; i <= TPL_HIGH_LEVEL; ++i)
        gEventQueue[i].BackLink = gEventQueue[i].ForwardLink = &gEventQueue[i];
    checks = refreshes = submissions = exits = accesses = 0;
    mCommandMode = TRUE;
    mBusy = FALSE;
    mDirty = TRUE;
    check = (IEVENT){.Signature = EVENT_SIGNATURE, .Type = EVT_NOTIFY_SIGNAL,
                     .NotifyTpl = TPL_HIGH_LEVEL - 1, .NotifyFunction = check_timer};
    redraw = (IEVENT){.Signature = EVENT_SIGNATURE, .Type = EVT_TIMER | EVT_NOTIFY_SIGNAL,
                      .NotifyTpl = TPL_CALLBACK, .NotifyFunction = refresh};
    quit = (IEVENT){.Signature = EVENT_SIGNATURE, .Type = EVT_NOTIFY_SIGNAL,
                    .NotifyTpl = TPL_NOTIFY, .NotifyFunction = on_exit,
                    .EventGroup = {.Data1 = 1}, .ExFlag = EVT_EXFLAG_EVENT_GROUP};
    assert(IsListEmpty(&gEventSignalQueue));
    InsertTailList(&gEventSignalQueue, &quit.SignalLink);
    mEfiCheckTimerEvent = &check;
    mRefreshEvent = &redraw;
    assert(CoreSetTimer(&redraw, TimerPeriodic, JH_PERIOD) == EFI_SUCCESS);
}
static void tick(UINT64 duration) {
    EFI_TPL old = CoreRaiseTpl(TPL_HIGH_LEVEL);
    assert(!enabled);
    CoreTimerTick(duration);
    CoreRestoreTpl(old);
    assert(enabled && gEfiCurrentTpl == old);
}
static void finish(void) {
    unsigned prior = accesses;
    if (!exits) CoreNotifySignalList(&quit.EventGroup);
    assert(exits == 1 && !mCommandMode && IsListEmpty(&mEfiTimerList));
    tick(2 * JH_PERIOD);
    assert(accesses == prior && !gEventPending && gEfiCurrentTpl == TPL_APPLICATION);
    RemoveEntryList(&quit.SignalLink);
}
static void priority(EFI_TPL level) {
    setup();
    EFI_TPL base = CoreRaiseTpl(level);
    tick(JH_PERIOD - 1);
    assert(!refreshes && !checks);
    tick(1);
    unsigned immediate = level == TPL_APPLICATION;
    assert(checks == 1 && submissions == immediate && refreshes == immediate);
    assert(gEventPending == (immediate ? 0 : (1u << TPL_CALLBACK)));
    printf("TPL %u immediate=%u pending=%u\n", (unsigned)level, immediate, !immediate);
    CoreRestoreTpl(base);
    assert(submissions == 1 && refreshes == 1 && !mDirty);
    finish();
}
static void delayed(int quitting) {
    setup();
    EFI_TPL base = CoreRaiseTpl(TPL_NOTIFY);
    for (unsigned i = 0; i < 3; ++i) tick(JH_PERIOD);
    assert(checks == 3 && !refreshes && redraw.SignalCount == 1);
    if (quitting) {
        CoreNotifySignalList(&quit.EventGroup);
        assert(!exits && gEventPending == ((1u << TPL_NOTIFY) | (1u << TPL_CALLBACK)));
    }
    CoreRestoreTpl(base);
    assert(refreshes == 1 && !gEventPending);
    if (quitting) assert(exits == 1 && submissions == 0 && accesses == 0);
    else assert(!exits && submissions == 1);
    finish();
}

#include "exit_retry.h"

int main(void) {
    priority(TPL_APPLICATION);
    priority(TPL_CALLBACK);
    priority(TPL_NOTIFY);
    delayed(0);
    delayed(1);
    puts("PASS Mu event queue: three priorities, coalescing and exit before pending refresh");
    check_retries();
    return 0;
}
