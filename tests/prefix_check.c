// SPDX-License-Identifier: MIT
// Read only the generated DTB. No platform memory is accessed.
#include "topology.h"
#include <stdio.h>

static _Alignas(8) unsigned char tree[JH_FDT_LIMIT];

int main(int argc, char **argv) {
    if (argc != 2)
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
    printf("%llu %zu %zu %zu\n", (unsigned long long)(valid ? prefix.end : 0),
           map.fixed, map.header_reserved, map.dynamic);
    return 0;
}
