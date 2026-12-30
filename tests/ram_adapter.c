// SPDX-License-Identifier: MIT
// Host adapter for the pure FDT parser. No firmware handoff or device access.
#include <stdio.h>
#include "ram_types.h"
#include "O1DynamicRam.h"

static UINT8 Tree[O1_FDT_MAX_SIZE];

int main(int argc, char **argv) {
    if (argc != 2)
        return 2;

    FILE *input = fopen(argv[1], "rb");
    if (input == NULL)
        return 2;

    size_t size = fread(Tree, 1, sizeof(Tree), input);
    int read_ok = fgetc(input) == EOF && !ferror(input);
    fclose(input);
    if (!read_ok || size < 40 || O1ReadBe32(Tree + 4) != size)
        return 2;

    UINT64 end, total, bank;
    if (!O1ParseRamFromFdt(Tree, &end, &total, &bank))
        return 1;

    printf("%llu %llu %llu\n", (unsigned long long)total, (unsigned long long)bank,
           (unsigned long long)end);
    return 0;
}
