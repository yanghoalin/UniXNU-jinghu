// SPDX-License-Identifier: MIT
// Read only the generated DTB. No platform memory is accessed.
#include "topology.h"
#include <libfdt.h>
#include <stdio.h>
#include <string.h>

static _Alignas(8) unsigned char tree[JH_FDT_LIMIT];

// The detailed mode is opt-in and local. Never print arbitrary property strings.
static int details(const jh_topology *map) {
    for (size_t i = 0; i < map->bank_count; ++i)
        printf("bank %llu %llu\n", (unsigned long long)map->banks[i].start,
               (unsigned long long)map->banks[i].end);
    int parent = fdt_path_offset(tree, "/reserved-memory"), node;
    size_t fixed = 0, dynamic = 0;
    fdt_for_each_subnode(node, tree, parent) {
        int len;
        const char *value = fdt_getprop(tree, node, "status", &len);
        const char *status = "absent";
        if (value) {
            if (len == 9 && !memcmp(value, "disabled", 9)) continue;
            if (len == 5 && !memcmp(value, "okay", 5)) status = "okay";
            else if (len == 3 && !memcmp(value, "ok", 3)) status = "ok";
            else return 4;
        }
        int no_map = fdt_getprop(tree, node, "no-map", NULL) != NULL;
        int reusable = fdt_getprop(tree, node, "reusable", NULL) != NULL;
        // jh_describe validated every active reg tuple in the same order.
        if (!fdt_getprop(tree, node, "reg", &len)) {
            int n;
            const fdt32_t *size = fdt_getprop(tree, node, "size", &n);
            if (!size || n != 8) return 4;
            unsigned long long bytes = ((unsigned long long)fdt32_ld(size) << 32) | fdt32_ld(size + 1);
            printf("pool %llu 0 %s %d %d\n", bytes, status, no_map, reusable);
            ++dynamic;
            continue;
        }
        for (int i = 0; i < len; i += 16) {
            if (fixed >= map->fixed - map->header_reserved) return 4;
            jh_region r = map->reserved[fixed++];
            printf("reg %llu %llu %s %d %d\n", (unsigned long long)r.start,
                   (unsigned long long)r.end, status, no_map, reusable);
        }
    }
    if (fixed + map->header_reserved != map->fixed || dynamic != map->dynamic) return 4;
    for (; fixed < map->fixed; ++fixed)
        printf("header %llu %llu\n", (unsigned long long)map->reserved[fixed].start,
               (unsigned long long)map->reserved[fixed].end);
    return 0;
}

int main(int argc, char **argv) {
    int summary = argc == 3 && strcmp(argv[2], "--summary") == 0;
    int detailed = argc == 3 && strcmp(argv[2], "--details") == 0;
    if (argc != 2 && !summary && !detailed)
        return 2;
    FILE *stream = fopen(argv[1], "rb");
    if (!stream)
        return 2;
    size_t length = fread(tree, 1, sizeof(tree), stream);
    int complete = fgetc(stream) == EOF && !ferror(stream);
    fclose(stream);
    jh_topology map;
    if (!complete || !jh_describe(tree, length, &map))
        return 3;
    if (detailed)
        return details(&map);
    jh_region prefix = {0};
    int valid = jh_main_prefix(&map, &prefix);
    if (summary) {
        // Only sizes and counts. Keep addresses and property strings local.
        printf("%zu %zu %zu %zu", map.fixed, map.header_reserved, map.dynamic, map.bank_count);
        for (size_t i = 0; i < map.bank_count; i++)
            printf(" %llu", (unsigned long long)(map.banks[i].end - map.banks[i].start));
        putchar('\n');
        return 0;
    }
    printf("%llu %zu %zu %zu\n", (unsigned long long)(valid ? prefix.end : 0),
           map.fixed, map.header_reserved, map.dynamic);
    return 0;
}
