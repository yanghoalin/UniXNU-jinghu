// SPDX-License-Identifier: MIT
// Exercise actual UniXNU config loading on two in-memory EFI file systems.
#include "Internal.h"
#include <Guid/FileInfo.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#ifdef NDEBUG
#error Host checks require assertions
#endif

extern void discard_arena(void);
extern void replay_xnu(EFI_HANDLE, UNIXNU_CONFIG *, EFI_HANDLE, const char *);
EFI_GUID gEfiFileInfoGuid = EFI_FILE_INFO_ID;
EFI_GUID gEfiLoadedImageProtocolGuid = EFI_LOADED_IMAGE_PROTOCOL_GUID;
EFI_GUID gEfiSimpleFileSystemProtocolGuid = EFI_SIMPLE_FILE_SYSTEM_PROTOCOL_GUID;

static const char valid[] =
    "version = 1\n[boot]\ntimeout = 43\n"
    "[[entry]]\nid = \"jinghu-check\"\ntitle = \"Exit test\"\ntype = \"action\"\naction = \"exit\"\n";
static const char malformed[] = "version = [\n";
typedef struct {
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL fs;
    EFI_FILE_PROTOCOL root, config;
    const char *data;
    unsigned reads, opens, closes;
    int io_error;
} mock_volume;
static mock_volume media[2];
static EFI_LOADED_IMAGE_PROTOCOL self;
static int fv;
static unsigned scans;
static int has_origin;
static EFI_STATUS EFIAPI close_file(EFI_FILE_PROTOCOL *file) {
    for (size_t i = 0; i < 2; i++)
        if (file == &media[i].config || file == &media[i].root) {
            media[i].closes++;
            return EFI_SUCCESS;
        }
    assert(0);
    return EFI_NOT_FOUND;
}
static EFI_STATUS EFIAPI open_file(EFI_FILE_PROTOCOL *root, EFI_FILE_PROTOCOL **out, CHAR16 *path,
                                   UINT64 mode, UINT64 attr) {
    assert(mode == EFI_FILE_MODE_READ && attr == 0);
    for (size_t i = 0; i < 2; i++)
        if (root == &media[i].root) {
            if (!StrCmp(path, L"\\EFI\\BOOT\\BOOTAA64.EFI"))
                return EFI_NOT_FOUND;
            assert(!StrCmp(path, L"\\EFI\\UniXNU\\unixnu.toml"));
            if (!media[i].data)
                return EFI_NOT_FOUND;
            media[i].opens++;
            *out = &media[i].config;
            return EFI_SUCCESS;
        }
    assert(0);
    return EFI_NOT_FOUND;
}
static EFI_STATUS EFIAPI open_volume(EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *fs, EFI_FILE_PROTOCOL **out) {
    for (size_t i = 0; i < 2; i++)
        if (fs == &media[i].fs) {
            media[i].opens++;
            *out = &media[i].root;
            return EFI_SUCCESS;
        }
    assert(0);
    return EFI_NOT_FOUND;
}
static mock_volume *owner(EFI_FILE_PROTOCOL *file) {
    for (size_t i = 0; i < 2; i++)
        if (file == &media[i].config)
            return media + i;
    assert(0);
    return NULL;
}
static EFI_STATUS EFIAPI info(EFI_FILE_PROTOCOL *file, EFI_GUID *kind, UINTN *n, VOID *buf) {
    assert(kind == &gEfiFileInfoGuid);
    if (!buf || *n < sizeof(EFI_FILE_INFO)) {
        *n = sizeof(EFI_FILE_INFO);
        return EFI_BUFFER_TOO_SMALL;
    }
    EFI_FILE_INFO *value = buf;
    memset(value, 0, sizeof(*value));
    value->FileSize = strlen(owner(file)->data);
    value->Size = sizeof(*value);
    *n = value->Size;
    return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI read_file(EFI_FILE_PROTOCOL *file, UINTN *n, VOID *buf) {
    mock_volume *vol = owner(file);
    vol->reads++;
    if (vol->io_error)
        return EFI_DEVICE_ERROR;
    assert(*n == strlen(vol->data));
    memcpy(buf, vol->data, *n);
    return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI handle(EFI_HANDLE h, EFI_GUID *id, VOID **out) {
    if (h == &self && id == &gEfiLoadedImageProtocolGuid) {
        if (!has_origin)
            return EFI_NOT_FOUND;
        *out = &self;
        return EFI_SUCCESS;
    }
    assert(id == &gEfiSimpleFileSystemProtocolGuid);
    if (h == &fv)
        return EFI_UNSUPPORTED;
    for (size_t i = 0; i < 2; i++)
        if (h == media + i) {
            *out = &media[i].fs;
            return EFI_SUCCESS;
        }
    assert(0);
    return EFI_NOT_FOUND;
}
static EFI_STATUS EFIAPI list(EFI_LOCATE_SEARCH_TYPE type, EFI_GUID *kind, VOID *key, UINTN *n,
                              EFI_HANDLE **out) {
    assert(type == ByProtocol && kind == &gEfiSimpleFileSystemProtocolGuid && !key);
    EFI_HANDLE handles[] = {media, media + 1};
    *n = ARRAY_SIZE(handles);
    *out = AllocateCopyPool(sizeof(handles), handles);
    scans++;
    return EFI_SUCCESS;
}
static EFI_BOOT_SERVICES services = {.LocateHandleBuffer = list, .HandleProtocol = handle};
EFI_BOOT_SERVICES *gBS = &services;
static void setup(int origin, const char *first, const char *second, int read_error) {
    memset(media, 0, sizeof(media));
    for (size_t i = 0; i < 2; i++) {
        media[i].fs.OpenVolume = open_volume;
        media[i].root.Open = open_file;
        media[i].root.Close = media[i].config.Close = close_file;
        media[i].config.GetInfo = info;
        media[i].config.Read = read_file;
    }
    media[0].data = first;
    media[1].data = second;
    media[0].io_error = read_error;
    has_origin = origin >= 0;
    self.DeviceHandle = has_origin ? media + origin : NULL;
    scans = 0;
}
static void check_closed(void) {
    for (size_t i = 0; i < 2; i++)
        assert(media[i].opens == media[i].closes);
    discard_arena();
}
static void scenario(int origin, const char *first, const char *second, int read_error, int expect,
                     int invalid) {
    setup(origin, first, second, read_error);
    UNIXNU_CONFIG config;
    UniXNUConfigLoad(&self, &config);
    assert(!!config.Error[0] == invalid);
    assert(!config.SliceCount && !config.DriverCount && !config.PatchCount && !config.KitsLoaded);
    if (expect >= 0) {
        assert(config.Volume == media + expect && config.EntryCount == 1 && config.Timeout == 43);
        UNIXNU_ENTRY *item = config.Entries + config.DefaultIndex;
        assert(item->Volume == config.Volume && item->Type == UniXNUEntryAction &&
               item->Action == UniXNUActionExit);
        assert(!strcmp(item->Id, "jinghu-check"));
        assert(scans == (unsigned)(origin != expect));
        if (origin == expect)
            assert(!media[1 - expect].reads);
    } else {
        assert(!config.Volume && config.EntryCount &&
               config.Entries[config.DefaultIndex].Action == UniXNUActionExit);
        if (invalid)
            assert(media[0].reads == 1 && !media[1].reads);
    }
    check_closed();
}
static void firmware_entry(const char *text, const char *args) {
    setup(0, NULL, text, 0);
    self.DeviceHandle = &fv;
    UNIXNU_CONFIG config;
    UniXNUConfigLoad(&self, &config);
    assert(scans == 1 && !media[0].reads && media[1].reads == 1);
    replay_xnu(&self, &config, media + 1, args);
    check_closed();
}
int main(int argc, char **argv) {
    assert(argc == 3);
    scenario(1, valid, valid, 0, 1, 0);
    scenario(0, NULL, valid, 0, 1, 0);
    scenario(-1, NULL, valid, 0, 1, 0);
    scenario(-1, valid, valid, 0, 0, 0);
    scenario(-1, valid, valid, 1, 1, 0);
    scenario(0, malformed, valid, 0, -1, 1);
    scenario(-1, NULL, NULL, 0, -1, 0);
    firmware_entry(argv[1], argv[2]);
    puts("PASS 7 EFI configuration cases and 5 XNU dispatch cases using a test callback");
    return 0;
}
