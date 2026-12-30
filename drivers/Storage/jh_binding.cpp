// SPDX-License-Identifier: MIT
// Opt-in diagnostic link only. No boot hook, implicit registration or fallback provider.
#include <IOKit/IODeviceTreeSupport.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <IOKit/storage/IOBlockStorageDevice.h>
#include <libkern/c++/OSSymbol.h>
#include "XringUfsBlock.h"
#include "jh_binding.h"

namespace {
struct BuiltinRegistry {
    using Service = IOService;

    IORegistryEntry *find(const char *path) const {
        return IORegistryEntry::fromPath(path, gIODTPlane);
    }
    IOService *platform_device(IORegistryEntry *entry) const {
        return OSDynamicCast(IOPlatformDevice, entry);
    }
    bool published(IOService *provider) const {
        return provider->inPlane(gIOServicePlane);
    }
    const OSMetaClass *registered(const char *name) const {
        const OSSymbol *symbol = OSSymbol::withCString(name);
        if (!symbol) return nullptr;
        const auto *type = OSMetaClass::getMetaClassWithName(symbol);
        symbol->release();
        return type;
    }
    const OSMetaClass *block_class() const { return OSTypeID(IOBlockStorageDevice); }
    const OSMetaClass *service_class() const { return OSTypeID(IOService); }
    IOService *allocate_block() const { return xring_ufs_block_allocate(); }
    bool read_only(IOService *service) const {
        IOBlockStorageDevice *block = OSDynamicCast(IOBlockStorageDevice, service);
        bool protected_media = false;
        return block && block->reportWriteProtection(&protected_media) == kIOReturnSuccess &&
               protected_media;
    }
};
} // namespace

extern "C" unsigned jh_ufs_bind(IOService **owner) {
    BuiltinRegistry registry;
    return static_cast<unsigned>(jinghu::bind_ufs(registry, owner));
}
