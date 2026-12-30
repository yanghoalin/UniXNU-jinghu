// SPDX-License-Identifier: MIT
#pragma once

namespace jinghu {

// The caller serializes the diagnostic attempt, keeps the built-in classes
// resident, and owns exactly one allocation reference on success.
enum class BindResult : unsigned {
    started,
    invalid_slot,
    already_bound,
    missing_node,
    not_published,
    provider_busy,
    unregistered_class,
    wrong_hierarchy,
    allocation_failed,
    wrong_instance,
    init_failed,
    protection_unknown,
    attach_failed,
    start_failed,
};

template <class Registry>
static BindResult start_block(Registry &registry, typename Registry::Service *provider,
                              typename Registry::Service **owner) {
    if (!provider || !registry.published(provider) || provider->isInactive())
        return BindResult::not_published;
    if (provider->getClient()) return BindResult::provider_busy;

    auto *parent = registry.registered("IOBlockStorageDevice");
    auto *child = registry.registered("XringUfsBlock");
    if (!child || !parent) return BindResult::unregistered_class;
    if (parent != registry.block_class() || child->getSuperClass() != parent ||
        parent->getSuperClass() != registry.service_class())
        return BindResult::wrong_hierarchy;

    auto *device = registry.allocate_block();
    if (!device) return BindResult::allocation_failed;
    BindResult failure;
    if (device->getMetaClass() != child) {
        failure = BindResult::wrong_instance;
    } else if (!device->init()) {
        failure = BindResult::init_failed;
    } else if (!registry.read_only(device)) {
        failure = BindResult::protection_unknown;
    } else if (!device->attach(provider)) {
        failure = BindResult::attach_failed;
    } else if (!device->start(provider)) {
        // IOService::startCandidate detaches after a failed start. The
        // upstream block's free() owns the remaining resource cleanup.
        device->detach(provider);
        failure = BindResult::start_failed;
    } else {
        // XringUfsBlock::start already calls registerService().
        *owner = device;
        return BindResult::started;
    }
    device->release();
    return failure;
}

template <class Registry>
static BindResult bind_ufs(Registry &registry, typename Registry::Service **owner) {
    if (!owner) return BindResult::invalid_slot;
    if (*owner) return BindResult::already_bound;
    auto *entry = registry.find("/arm-io/ufshc");
    if (!entry) return BindResult::missing_node;
    const auto result = start_block(registry, registry.platform_device(entry), owner);
    entry->release();
    return result;
}

} // namespace jinghu
