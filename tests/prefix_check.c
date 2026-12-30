// SPDX-License-Identifier: MIT
// Read only the generated DTB. No platform memory is accessed.
#include "topology.h"
#include <stdio.h>
#include <string.h>

static _Alignas(8) unsigned char tree[JH_FDT_LIMIT];

int main(int argc, char **argv) {
    int summary = argc == 3 && strcmp(argv[2], "--summary") == 0;
    if (argc != 2 && !summary)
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
