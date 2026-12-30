// SPDX-License-Identifier: MIT
// Run the same ordering and ownership policy as the native adapter with
// injected failures. IOService and metaclass lookups are host doubles.
#include "ufs_publish.h"
#include "jh_binding.h"

using Result = jinghu::BindResult;
enum class Fault {
    none, wrong_type, unpublished, inactive, busy, parent_absent, child_absent,
    different_base, wrong_parent, wrong_top, allocation, instance, init,
    writable, attach, start
};

struct Meta {
    const Meta *base = nullptr;
    const Meta *getSuperClass() const { return base; }
};

struct Registry {
    ArmDTPlatform &platform;
    Fault fault;
    Meta top{}, base{&top}, child{&base}, different{&top};
    std::string trace;
    struct Service : Ref {
        Registry &r;
        bool attached = false;
        explicit Service(Registry &owner) : r(owner) {}
        bool isInactive() const { return r.fault == Fault::inactive; }
        Service *getClient() { return r.fault == Fault::busy ? &r.device : nullptr; }
        const Meta *getMetaClass() const { return r.fault == Fault::instance ? &r.different : &r.child; }
        bool init() { r.trace += "init "; return r.fault != Fault::init; }
        bool attach(Service *node) {
            assert(node == &r.provider && !attached);
            r.trace += "attach ";
            if (r.fault == Fault::attach) return false;
            attached = true;
            return true;
        }
        bool start(Service *node) {
            assert(node == &r.provider && attached);
            r.trace += "start ";
            return r.fault != Fault::start;
        }
        void detach(Service *node) {
            assert(node == &r.provider && attached);
            r.trace += "detach ";
            attached = false;
        }
        void release() {
            assert(!attached);
            r.trace += "release";
            Ref::release();
        }
    } provider{*this}, device{*this};

    Registry(ArmDTPlatform &p, Fault f) : platform(p), fault(f) {
        if (fault == Fault::wrong_parent) child.base = &different;
        if (fault == Fault::wrong_top) base.base = nullptr;
    }
    IOService *find(const char *path) {
        assert(!strcmp(path, "/arm-io/ufshc"));
        if (platform.mode == Publish::offline) return nullptr;
        platform.storage.retain();
        return &platform.storage;
    }
    Service *platform_device(IOService *p) {
        assert(p == &platform.storage);
        return fault == Fault::wrong_type ? nullptr : &provider;
    }
    bool published(Service *p) {
        assert(p == &provider);
        return platform.storage.visible && fault != Fault::unpublished;
    }
    const Meta *registered(const char *name) const {
        if (!strcmp(name, "IOBlockStorageDevice")) {
            if (fault == Fault::parent_absent) return nullptr;
            return fault == Fault::different_base ? &different : &base;
        }
        assert(!strcmp(name, "XringUfsBlock"));
        return fault == Fault::child_absent ? nullptr : &child;
    }
    const Meta *block_class() const { return &base; }
    const Meta *service_class() const { return &top; }
    Service *allocate_block() {
        trace += "allocate ";
        if (fault == Fault::allocation) return nullptr;
        device.retain();
        return &device;
    }
    bool read_only(Service *p) {
        assert(p == &device);
        trace += "protect ";
        return fault != Fault::writable;
    }
};

static void attempt(Publish mode, Fault fault, Result expected, const char *trace) {
    ArmDTPlatform platform(mode);
    platform.verify();
    Registry registry(platform, fault);
    Registry::Service *owner = nullptr;
    assert(jinghu::bind_ufs(registry, &owner) == expected);
    if (expected == Result::started) {
        assert(owner == &registry.device && owner->attached && owner->holds == 1);
        assert(jinghu::bind_ufs(registry, &owner) == Result::already_bound);
        assert(owner == &registry.device);
    } else {
        assert(!owner && !registry.device.attached);
    }
    assert(jinghu::bind_ufs(registry, nullptr) == Result::invalid_slot);
    assert(registry.trace == trace && platform.storage.holds == int(platform.storage.visible));
    if (owner) {
        owner->detach(&registry.provider);
        owner->release();
    }
    assert(registry.device.holds == 0);
}

#include <cstdio>
int main() {
    attempt(Publish::offline, Fault::none, Result::missing_node, "");
    for (auto fault : {Publish::no_bus, Publish::no_iterator, Publish::no_nub, Publish::attach_error})
        attempt(fault, Fault::none, Result::not_published, "");
    const auto run = [](Fault f, Result result, const char *trace = "") {
        attempt(Publish::probe, f, result, trace);
    };
    for (auto f : {Fault::wrong_type, Fault::unpublished, Fault::inactive})
        run(f, Result::not_published);
    run(Fault::busy, Result::provider_busy);
    for (auto f : {Fault::parent_absent, Fault::child_absent})
        run(f, Result::unregistered_class);
    for (auto f : {Fault::different_base, Fault::wrong_parent, Fault::wrong_top})
        run(f, Result::wrong_hierarchy);
    run(Fault::allocation, Result::allocation_failed, "allocate ");
    run(Fault::instance, Result::wrong_instance, "allocate release");
    run(Fault::init, Result::init_failed, "allocate init release");
    run(Fault::writable, Result::protection_unknown, "allocate init protect release");
    run(Fault::attach, Result::attach_failed, "allocate init protect attach release");
    run(Fault::start, Result::start_failed, "allocate init protect attach start detach release");
    run(Fault::none, Result::started, "allocate init protect attach start ");
    puts("PASS UFS binding: 21 publication and binding cases, duplicate and null slots, no physical I/O");
}
