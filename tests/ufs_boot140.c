// SPDX-License-Identifier: MIT
// Consume synthetic test records in memory. This test never submits any command.
#include <assert.h>
#include <stdio.h>
#include "JinghuShngPartition.h"
#ifdef NDEBUG
#error Assertions required
#endif

enum { BLOCK = 4096, PRIMARY_SIZE = 6 * BLOCK };
static const uint64_t disk_end = 129089535ULL;

static void read_window(const ShngTailRegion *region) {
    const uint64_t blocks = (64ULL << 30) / BLOCK;
    const ShngManifest image = {.version=2, .count=6, .image_bytes=17ULL << 30};
    ShngDataWindow win;
    assert(shng_data_open(region, &image, blocks, true, &win) == SHNG_OK);
    uint64_t expected = region->tail_first_lba + (17ULL << 30) / BLOCK + 1024;
    assert(win.first_lba == expected && win.last_lba == expected + blocks - 1);
    assert(win.guard.write_max_lba == region->tail_last_lba - 262144);
    const uint64_t positions[] = {0, 1, blocks / 2, blocks - 64, blocks - 1, blocks, UINT64_MAX};
    const uint32_t lengths[] = {0, 1, 2, 64, UINT32_MAX};
    for (size_t i=0; i<sizeof positions/sizeof *positions; ++i)
        for (size_t j=0; j<sizeof lengths/sizeof *lengths; ++j) {
            uint64_t addr=UINT64_MAX, start=positions[i];
            uint32_t count=lengths[j];
            bool valid=count && start<blocks && count<=blocks-start;
            ShngStatus rc=shng_data_translate(&win, start, count, false, &addr);
            assert((rc == SHNG_OK) == valid);
            assert(addr == (valid ? expected + start : UINT64_MAX));
            addr=UINT64_MAX;
            assert(shng_data_translate(&win,start,count,true,&addr) == (count ? SHNG_ERR_RO : SHNG_ERR_ARG));
            assert(addr == UINT64_MAX);
        }
}

int main(int argc, char **argv) {
    assert(argc == 2);
    FILE *file = fopen(argv[1], "rb");
    assert(file);
    uint8_t buf[PRIMARY_SIZE + BLOCK];
    size_t got;
    while ((got = fread(buf, 1, sizeof buf, file)) != 0) {
        assert(got == sizeof buf);
        const uint8_t *primary=buf+BLOCK, *table=buf+2*BLOCK, *backup=buf+PRIMARY_SIZE;
        ShngTailRegion region;
        ShngWriteGuard esp;
        uint64_t size;
        int backup_status=shng_verify_backup_gpt(backup,primary,disk_end);
        int region_status=jinghu_parse_gpt_region(primary,table,4*BLOCK,disk_end,&region);
        int esp_status=jinghu_parse_gpt_esp_partition(primary,table,4*BLOCK,disk_end,&esp,&size);
        int window=backup_status==SHNG_OK && region_status==SHNG_OK &&
                   region.tail_first_lba==105767680ULL && region.tail_last_lba==129089279ULL;
        if (window) read_window(&region);
        printf("%d %d %d %llu %llu %llu %d\n", backup_status,region_status,esp_status,
               (unsigned long long)region.tail_first_lba, (unsigned long long)region.tail_last_lba,
               (unsigned long long)size, window);
    }
    assert(feof(file) && !ferror(file));
    return fclose(file);
}
