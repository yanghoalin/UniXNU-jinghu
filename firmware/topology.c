// SPDX-License-Identifier: MIT
#include "topology.h"
#include <libfdt.h>

static uint64_t wide(const fdt32_t *v) {
    return ((uint64_t)fdt32_ld(v) << 32) | fdt32_ld(v + 1);
}

static int text_equals(const void *tree, int node, const char *key, const char *want) {
    int length = 0;
    const char *actual = fdt_getprop(tree, node, key, &length);
    if (!actual || length < 1)
        return 0;
    for (int i = 0; i < length; i++) {
        if (actual[i] != want[i])
            return 0;
        if (!want[i])
            return i == length - 1;
    }
    return 0;
}

static int add(jh_topology *out, uint64_t base, uint64_t size, int memory) {
    if (!size || size > UINT64_MAX - base)
        return 0;
    jh_region extent = {base, base + size, 0};
    if (memory) {
        if (out->bank_count >= JH_BANKS || out->total > UINT64_MAX - size)
            return 0;
        for (size_t i = 0; i < out->bank_count; i++) {
            if (base < out->banks[i].end && extent.end > out->banks[i].start)
                return 0;
        }
        out->banks[out->bank_count++] = extent;
        out->total += size;
    } else {
        if (out->fixed >= JH_UNAVAILABLE)
            return 0;
        out->reserved[out->fixed++] = extent;
    }
    return 1;
}

static int ranges(const void *tree, int node, int memory, jh_topology *out) {
    int length = 0;
    const fdt32_t *reg = fdt_getprop(tree, node, "reg", &length);
    if (!memory && !reg && length == -FDT_ERR_NOTFOUND) {
        const fdt32_t *size = fdt_getprop(tree, node, "size", &length);
        if (!size || length != 8 || !wide(size))
            return 0;
        out->dynamic++;
        return 1;
    }
    if (!reg || length < 16 || length % 16)
        return 0;
    for (int i = 0; i < length / 4; i += 4) {
        if (!add(out, wide(reg + i), wide(reg + i + 2), memory))
            return 0;
    }
    return 1;
}

static int format_ok(const void *tree, int node) {
    int n = 0;
    const fdt32_t *a = fdt_getprop(tree, node, "#address-cells", &n);
    if (!a || n != 4 || fdt32_ld(a) != 2)
        return 0;
    const fdt32_t *s = fdt_getprop(tree, node, "#size-cells", &n);
    return s && n == 4 && fdt32_ld(s) == 2;
}

static int initrd(const void *tree, jh_topology *out) {
    int node = fdt_path_offset(tree, "/chosen");
    if (node < 0)
        return node == -FDT_ERR_NOTFOUND;
    int n = 0, m = 0;
    const fdt32_t *lo = fdt_getprop(tree, node, "linux,initrd-start", &n);
    const fdt32_t *hi = fdt_getprop(tree, node, "linux,initrd-end", &m);
    if (!lo && !hi)
        return n == -FDT_ERR_NOTFOUND && m == -FDT_ERR_NOTFOUND;
    if (!lo || !hi || n != m || (n != 4 && n != 8))
        return 0;
    uint64_t start = n == 4 ? fdt32_ld(lo) : wide(lo), end = m == 4 ? fdt32_ld(hi) : wide(hi);
    if (!start || start >= end)
        return 0;
    out->initrd_bytes = end - start;
    // The data itself is not accessed.
    return add(out, start, end - start, 0);
}

int jh_describe(const void *tree, size_t n, jh_topology *out) {
    if (!out || !tree || ((uintptr_t)tree & 7) || n < 40)
        return 0;
    if (n > JH_FDT_LIMIT)
        n = JH_FDT_LIMIT;
    if (fdt_check_full(tree, n) || fdt_node_check_compatible(tree, 0, "XiaoMi,Xring_o1-o80-pad") ||
        !format_ok(tree, 0))
        return 0;
    out->bank_count = out->fixed = out->dynamic = out->header_reserved = 0;
    out->total = out->initrd_bytes = 0;
    int node;
    fdt_for_each_subnode(node, tree, 0) {
        if (text_equals(tree, node, "device_type", "memory") &&
            !text_equals(tree, node, "status", "disabled") && !ranges(tree, node, 1, out))
            return 0;
    }
    if (node != -FDT_ERR_NOTFOUND || !out->bank_count)
        return 0;
    int root = fdt_path_offset(tree, "/reserved-memory");
    if (root < 0 || !format_ok(tree, root))
        return 0;
    int length = 0;
    if (!fdt_getprop(tree, root, "ranges", &length) || length)
        return 0;
    fdt_for_each_subnode(node, tree, root) {
        if (!text_equals(tree, node, "status", "disabled") && !ranges(tree, node, 0, out))
            return 0;
    }
    if (node != -FDT_ERR_NOTFOUND)
        return 0;
    int entries = fdt_num_mem_rsv(tree);
    if (entries < 0 || entries > JH_UNAVAILABLE)
        return 0;
    for (int i = 0; i < entries; i++) {
        uint64_t address, size;
        if (fdt_get_mem_rsv(tree, i, &address, &size) || !add(out, address, size, 0))
            return 0;
        out->header_reserved++;
    }
    return initrd(tree, out);
}

int jh_listed(const jh_topology *info, uint64_t base, uint64_t length) {
    if (!info || !length || length > UINT64_MAX - base || info->bank_count > JH_BANKS ||
        info->fixed > JH_UNAVAILABLE)
        return 0;
    uint64_t end = base + length;
    for (size_t i = 0; i < info->fixed; i++) {
        if (base < info->reserved[i].end && end > info->reserved[i].start)
            return 0;
    }
    for (size_t i = 0; i < info->bank_count; i++) {
        if (base >= info->banks[i].start && end <= info->banks[i].end)
            return 1;
    }
    return 0;
}

int jh_main_prefix(const jh_topology *tree, jh_region *result) {
    const uint64_t bank = 0x100000000ULL, start = 0x10c000000ULL;
    const uint64_t guard = 0x2000ULL, minimum = 0x10000000ULL;
    if (!tree || !result || tree->bank_count > JH_BANKS || tree->fixed > JH_UNAVAILABLE)
        return 0;
    uint64_t end = 0;
    for (size_t i = 0; i < tree->bank_count; i++) {
        const jh_region r = tree->banks[i];
        if (r.start != bank)
            continue;
        if (end || r.end < bank + 0x40000000ULL || r.end > bank + 0x400000000ULL)
            return 0;
        end = r.end - guard;
    }
    if (!end)
        return 0;
    for (size_t i = 0; i < tree->fixed; i++) {
        const jh_region r = tree->reserved[i];
        if (r.start >= r.end)
            return 0;
        if (r.end <= start || r.start >= end)
            continue;
        if (r.start <= start)
            return 0;
        end = r.start;
    }
    end &= ~0xfffULL;
    if (end <= start + minimum || !jh_listed(tree, start, end - start))
        return 0;
    *result = (jh_region){start, end, 0};
    return 1;
}
