"""Test selected CPU and timebase functions exported from the patched XNU tree."""

import json
import re

from .host import STRICT, build_run
from .sources import ROOT, SOC
from .validation import require


def function(source, name):
    i = source.index("\n" + name + "(")
    head = source.rindex("\n", 0, i) + 1
    end = source.index("\n}", i) + 2
    return source[head:end] + "\n"


def run(out, read, board):
    hardware = json.loads((ROOT / "fixtures/o80.json").read_text(encoding="utf-8"))
    machine = read("osfmk/arm64/machine_routines.c")
    early = read("pexpert/arm/pe_identify_machine.c")
    config = read("pexpert/pexpert/arm64/board_config.h")
    arch = config.split("#ifdef ARM64_BOARD_CONFIG_BCM2837\n", 1)[1].split("#endif", 1)[0]
    maximum = int(re.search(r"#define MAX_CPUS\s+(\d+)", arch).group(1))
    slots = (SOC / "drivers/ArmCpu/ArmCpu.cpp").read_text(encoding="utf-8")
    nslots = int(re.search(r"#define ARMCPU_SMP_SLOTS\s+(\d+)", slots).group(1))
    ids = [hi << 32 | lo for hi, lo in hardware["cpu_ids"]]
    require(len(set(ids)) == len(ids) == 10 and len(ids) <= min(nslots, maximum), "CPU slot count")
    require(all(i <= 0xFFFFFF for i in ids) and "#0xFFFFFF" in read("osfmk/arm64/start.s"), "CPU mask")
    require("timebase-hz=24000000" in board["payload"]["kernel_args"], "Timebase policy")
    detail = machine[
        machine.index("#define TIMEBASE_SCALE_NO_SHIFT 64") : machine.index(
            "\nvoid\nml_set_decrementer("
        )
    ]
    require(
        "timebase_decrementer_to_counter" in detail and "timebase_from_counter" in detail,
        "Timer conversion functions missing",
    )
    header = "static const uint32_t ids[]={" + ",".join(map(str, ids)) + "};\n"
    header += (
        detail + function(early, "native_virtual_timebase") + function(machine, "ml_get_cpu_number")
    )
    (out / "kernel_subset.h").write_text(header, encoding="utf-8")
    message = build_run(
        out, "kernel_logic", [*STRICT, "-std=gnu11"], [ROOT / "tests/kernel_logic.c"], [out]
    )
    require(message.startswith("PASS "), "Kernel function tests failed")
    return {
        "max_cpus": maximum,
        "armcpu_slots": nslots,
        "input_hz_assumed": 38400000,
        "target_hz": 24000000,
        "tested": message,
        "physical_counter_measured": False,
    }
