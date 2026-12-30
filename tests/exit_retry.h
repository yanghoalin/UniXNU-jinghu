// SPDX-License-Identifier: MIT
// Included only by the host GOP event harness. The real transition never runs.
static unsigned map_reads, stops, attempts, before_count, failure_count;
static unsigned invalid_keys, fail_read;
static EFI_STATUS forced;
static BOOLEAN mExitBootServicesCalled, gMemoryMapTerminated;
EFI_GUID gEfiEventExitBootServicesGuid = {.Data1 = 1};
EFI_GUID gEfiEventBeforeExitBootServicesGuid = {.Data1 = 2};
EFI_GUID gEventExitBootServicesFailedGuid = {.Data1 = 3};

static EFI_STATUS EFIAPI stop_clock(EFI_TIMER_ARCH_PROTOCOL *timer, UINT64 period) {
    assert(timer == gTimer && !period && !gMemoryMapTerminated);
    ++stops;
    return EFI_SUCCESS;
}
static EFI_TIMER_ARCH_PROTOCOL clock_stub = {.SetTimerPeriod = stop_clock};

static EFI_STATUS EFIAPI read_map(UINTN *size, EFI_MEMORY_DESCRIPTOR *map, UINTN *key,
                                  UINTN *stride, UINT32 *version) {
    assert(!gMemoryMapTerminated && !exits && *size == 2 * sizeof(*map));
    if (++map_reads == fail_read) return EFI_BUFFER_TOO_SMALL;
    *size = sizeof(*map);
    *stride = sizeof(*map);
    *version = EFI_MEMORY_DESCRIPTOR_VERSION;
    *key = 0x180 + map_reads;
    return EFI_SUCCESS;
}

static EFI_STATUS CoreTerminateMemoryMap(UINTN key) {
    assert(!gMemoryMapTerminated && !exits && gEfiCurrentTpl == TPL_APPLICATION);
    assert(before_count == 1 && mExitBootServicesCalled && mCommandMode);
    assert(key == 0x180 + map_reads && stops == map_reads);
    ++attempts;
    if (attempts <= invalid_keys) return EFI_INVALID_PARAMETER;
    return forced;
}

#include "mu_exit_prefix.h"

static void EFIAPI count_signal(EFI_EVENT event, VOID *context) {
    unsigned *count = context;
    assert(!exits && !gMemoryMapTerminated && gEfiCurrentTpl == TPL_NOTIFY);
    ++*count;
}

typedef enum { WOULD_ENTER, FIRST_MAP_ERROR, HALTED } outcome;

static outcome replay_loader(void) {
    EFI_MEMORY_DESCRIPTOR Map[2] = {0};
    EFI_HANDLE mImage = (EFI_HANDLE)&services;
    UINTN Attempt, MapSize, Key, Stride, Capacity = sizeof(Map);
    UINT32 Version;
    EFI_STATUS Status;
#define CpuDeadLoop() return HALTED
#include "darwin_retry.h"
#undef CpuDeadLoop
    assert(0 && "unreachable");
    return HALTED;
Fail:
    return FIRST_MAP_ERROR;
}

static void trial(unsigned stale, unsigned bad_read, EFI_STATUS final_status,
                  outcome expected, unsigned reads, unsigned calls) {
    setup();
    // Signal-list nodes share the lifetime of the global queue, just like quit.
    // Only copy the notification metadata, never the already linked list node.
    static IEVENT before, failure;
    before = failure = (IEVENT){
        .Signature = EVENT_SIGNATURE, .Type = EVT_NOTIFY_SIGNAL,
        .NotifyTpl = TPL_NOTIFY, .NotifyFunction = count_signal,
        .ExFlag = EVT_EXFLAG_EVENT_GROUP,
    };
    before.EventGroup = gEfiEventBeforeExitBootServicesGuid;
    failure.EventGroup = gEventExitBootServicesFailedGuid;
    before.NotifyContext = &before_count;
    failure.NotifyContext = &failure_count;
    InsertTailList(&gEventSignalQueue, &before.SignalLink);
    InsertTailList(&gEventSignalQueue, &failure.SignalLink);
    mExitBootServicesCalled = gMemoryMapTerminated = FALSE;
    map_reads = attempts = stops = before_count = failure_count = 0;
    invalid_keys = stale;
    fail_read = bad_read;
    forced = final_status;
    services.GetMemoryMap = read_map;
    services.ExitBootServices = CoreExitBootServices;
    gTimer = &clock_stub;
    assert(replay_loader() == expected);
    unsigned success = expected == WOULD_ENTER;
    assert(map_reads == reads && attempts == calls && stops == calls);
    assert(exits == success && gMemoryMapTerminated == success);
    assert(before_count == (calls > 0) && failure_count == calls - success);
    assert((redraw.Timer.Period == 0) == success && !gEventPending);
    assert(!accesses && !refreshes && mCommandMode == !success);
    RemoveEntryList(&before.SignalLink);
    RemoveEntryList(&failure.SignalLink);
    assert(gEventSignalQueue.ForwardLink == &quit.SignalLink &&
           gEventSignalQueue.BackLink == &quit.SignalLink);
    // Discard the simulated timer without synthesizing a successful firmware exit.
    if (!success) assert(CoreSetTimer(&redraw, TimerCancel, 0) == EFI_SUCCESS);
    RemoveEntryList(&quit.SignalLink);
    assert(IsListEmpty(&mEfiTimerList) && IsListEmpty(&gEventSignalQueue));
}

static void check_retries(void) {
    trial(0, 0, EFI_SUCCESS, WOULD_ENTER, 1, 1);
    trial(1, 0, EFI_SUCCESS, WOULD_ENTER, 2, 2);
    trial(2, 0, EFI_SUCCESS, WOULD_ENTER, 3, 3);
    trial(3, 0, EFI_SUCCESS, HALTED, 3, 3);
    trial(0, 0, EFI_DEVICE_ERROR, HALTED, 1, 1);
    trial(0, 1, EFI_SUCCESS, FIRST_MAP_ERROR, 1, 0);
    trial(1, 2, EFI_SUCCESS, HALTED, 2, 1);
    trial(2, 3, EFI_SUCCESS, HALTED, 3, 2);
    trial(1, 0, EFI_DEVICE_ERROR, HALTED, 2, 2);
    puts("PASS DarwinBoot retries: 9 controls, fresh keys, failed, before-exit and exit signals");
}
