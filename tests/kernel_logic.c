// Host stubs for three inputs: clock information, a boot argument and the
// enumerated CPU topology. Timer scaling and CPU lookup come from patched XNU.
#include <stdint.h>
#include <stdio.h>
#include <assert.h>
#include <string.h>
#include <stdbool.h>
#ifdef NDEBUG
#error Tests require assertions
#endif
#define __probable(x) (x)
#define MPIDR_AFF0_MASK 0xffu
#define MPIDR_AFF1_MASK 0xff00u
#define MPIDR_AFF2_MASK 0xff0000u
static struct {
    uint64_t timebase_frequency_hz;
} gPEClockFrequencyInfo;
static struct {
    unsigned num_cpus;
    struct {
        uint32_t phys_id;
    } cpus[16];
} topology_info;
static int PE_parse_boot_argn(const char *name, uint32_t *target, unsigned n) {
    assert(!strcmp(name, "timebase-hz") && n == sizeof(*target));
    *target = 24000000;
    return 1;
}
#include "kernel_subset.h"

static void check_timer(uint64_t value) {
    uint64_t actual = timebase_from_counter(value);
    uint64_t ideal = (uint64_t)(((__uint128_t)value * 5u) / 8u);
    assert(actual == ideal);
    uint32_t dec = (uint32_t)value;
    uint64_t expires = timebase_decrementer_to_counter(dec);
    assert(expires == ((uint64_t)dec * 8u + 4u) / 5u);
    assert(timebase_from_counter(expires) == dec);
    if (dec)
        assert(timebase_from_counter(expires - 1) < dec);
}
int main(void) {
    topology_info.num_cpus = sizeof(ids) / sizeof(ids[0]);
    assert(topology_info.num_cpus == 10);
    for (unsigned i = 0; i < 10; i++)
        topology_info.cpus[i].phys_id = ids[i];
    for (int i = 0; i < 10; i++) {
        assert(ml_get_cpu_number(ids[i]) == i);
        assert(ml_get_cpu_number(ids[i] | 0x81000000u) == i);
        assert(ml_get_cpu_number(ids[i] | 0x10000u) == -1);
    }
    assert(ml_get_cpu_number(0xa00u) == -1 && ml_get_cpu_number(1) == -1);
    assert(!timebase_scaled() && timebase_from_counter(38400000) == 38400000);
    gPEClockFrequencyInfo.timebase_frequency_hz = 38400000;
    native_virtual_timebase();
    assert(timebase_scaled() && gPEClockFrequencyInfo.timebase_frequency_hz == 24000000);
    assert(ml_timebase_scale_num == 5 && ml_timebase_scale_den == 8);
    assert(timebase_from_counter(38400000) == 24000000);
    assert(timebase_decrementer_to_counter(24000000) == 38400000);
    for (uint64_t i = 0; i < 65536; i++) {
        check_timer(i);
        check_timer(UINT64_MAX - i);
        check_timer((i << 48) | (i << 24) | (i << 16) | i);
        check_timer(((uint64_t)INT32_MAX) - i);
    }
    puts("PASS 10 O80 MPIDRs, 32 CPU lookups, 262144 clock and inverse conversions at 5/8");
    return 0;
}
