// SPDX-License-Identifier: MIT
// Host process only. No physical memory access, firmware calls or jumps.
#include <stdio.h>
#include <stdlib.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include "parser.h"
#define VOID void
#define STATIC_ASSERT _Static_assert
#define OFFSET_OF offsetof
#define SIZE_16KB 0x4000ULL
#define BLOCK_SIZE 0x2000000ULL
#define ALIGN_VALUE(a,b) (((a)+(b)-1)&~((b)-1))
#define CopyMem memcpy
typedef uint16_t UINT16;
typedef char CHAR8;
#include "BootArgs.h"
#include "place.h"

enum { guard = 64, sentinel = 0xA5 };

static int intact(const UINT8 *p) {
    for (size_t i = 0; i < guard; i++)
        if (p[i] != sentinel)
            return 0;
    return 1;
}

static int replay(UINT8 *Image, UINTN ImageSize, UINT8 *Tree, UINTN TreeSize, UINT64 WindowSize) {
    KERNEL Kernel;
    LAYOUT layout;
    if (ParseKernel(Image, ImageSize, &Kernel) != EFI_SUCCESS || Kernel.Base % SIZE_16KB)
        return 3;

    // Give PlaceImage a virtual address with the same low 25 bits as the kernel.
    // Only allocate the used prefix. The nominal window is never reserved here.
    UINTN span = Kernel.End - Kernel.Base;
    UINTN limit = span + TreeSize + 3 * SIZE_16KB;
    UINT8 *buffer = malloc(limit + BLOCK_SIZE + 2 * guard);
    if (!buffer)
        return 4;
    UINTN first = (UINTN)(buffer + guard);
    UINT64 Address = first + ((Kernel.Base - first) & (BLOCK_SIZE - 1));
    PlaceImage(Address, &Kernel, TreeSize, 0, 0, 0, 0, &layout);
    UINT64 Used = layout.Used, ArgsAddress = layout.Args, TreeAddress = layout.Tree;
    if (Used > limit || Used + BLOCK_SIZE > WindowSize ||
        ArgsAddress < Address + span || ArgsAddress + sizeof(DARWIN_BOOT_ARGS) > TreeAddress ||
        TreeAddress + TreeSize > Address + Used) {
        free(buffer);
        return 5;
    }
    UINT8 *bytes = (UINT8 *)(UINTN)Address;
    memset(bytes - guard, sentinel, Used + 2 * guard);
    UINT64 Video[6] = {0};
    CHAR8 CommandLine[1024] = "-v";
    DARWIN_BOOT_ARGS *Args;
    UINTN Index;
    // Exact source slice from ZeroMem through the final copy of the tree.
#include "copy.h"
    UINT64 fields[] = {Address, Address + Kernel.Entry - Kernel.Base, Kernel.Count};
    int ok = intact(bytes - guard) && intact(bytes + Used) &&
             fwrite(fields, sizeof(fields), 1, stdout) == 1 &&
             fwrite(bytes, 1, Used, stdout) == Used;
    free(buffer);
    return ok ? 0 : 6;
}

int main(void) {
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    UINT64 fields[3];
    if (fread(fields, sizeof(fields), 1, stdin) != 1 ||
        !fields[0] || fields[0] > WINDOW_SIZE || !fields[1] || fields[1] >= 65536)
        return 1;
    size_t total = fields[0] + fields[1];
    UINT8 *data = malloc(total);
    if (!data)
        return 2;
    int status = 1;
    if (fread(data, 1, total, stdin) == total && fgetc(stdin) == EOF)
        status = replay(data, fields[0], data + fields[0], fields[1], fields[2]);
    free(data);
    return status;
}
