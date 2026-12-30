// SPDX-License-Identifier: MIT
#ifndef JH_TOPOLOGY_H
#define JH_TOPOLOGY_H
#include "window.h"
enum { JH_BANKS = 8, JH_UNAVAILABLE = 128, JH_FDT_LIMIT = 2 * 1024 * 1024 };
typedef struct {
    jh_region banks[JH_BANKS], reserved[JH_UNAVAILABLE];
    size_t bank_count, fixed, dynamic, header_reserved;
    uint64_t total, initrd_bytes;
} jh_topology;
// Scratch belongs to the caller; partial results on failure are unusable.
int jh_describe(const void *dtb, size_t available, jh_topology *scratch);
// Checks only the ranges explicitly described by this FDT. It says nothing
// about placement of dynamic regions or availability from the EFI allocator.
int jh_listed(const jh_topology *tree, uint64_t start, uint64_t bytes);
// O80's contiguous main region, bounded by explicit reservations including
// the FDT reservation table. Unplaced dynamic regions still need separate proof.
int jh_main_prefix(const jh_topology *tree, jh_region *result);
#endif
