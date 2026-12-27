"""Compare the two pinned FDT handoff interfaces without executing firmware."""

import re

from .board import descriptors, inside
from .host import EDK, STRICT, build_run
from .sources import CORE, FDT_DIR, REPOS, ROOT
from .validation import require


def test(out, synthetic, objects):
    o1 = REPOS / "Mu-XringO1/Silicon/Xring/O1Pkg/Drivers/O1FdtDxe/O1FdtDxe.c"
    pei = (
        REPOS
        / "uefi-violin/Platforms/Xiaomi/ViolinPkg/Library/ViolinPlatformPeiLib/ViolinPlatformPeiLib.c"
    )
    driver = CORE / "package/UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.c"
    fdt = o1.read_text(encoding="utf-8")
    code = driver.read_text(encoding="utf-8")
    earlier = pei.read_text(encoding="utf-8")
    require("BuildGuidHob (&mUniXnuEntryArgHobGuid" in earlier, "7S Pro HOB contract")

    def guid(text, key):
        start = text.index("STATIC CONST EFI_GUID " + key)
        return text[start : text.index("};", start) + 2]

    violin = guid(earlier, " mUniXnuEntryArgHobGuid")
    expected = guid(code, "mEntryArgHobGuid")
    section = fdt[fdt.index("#define O1_FDT_HANDOFF_MAGIC") :]
    marker = "(volatile UINT64 *)(UINTN)O1_FDT_HANDOFF_BASE"
    require(section.count(marker) == 1, "O1 handoff model changed")
    section = section.replace(marker, "synthetic_handoff")
    entry = code[code.index("EFI_STATUS\nEFIAPI\nUniXNURamDiskDxeEntry (") :]
    require("GetFirstGuidHob" in entry and "PublishInitrd (" in entry, "Entry point changed")
    # PublishInitrd itself is never run, so neither its mailbox nor any storage is read.
    (out / "handoff_subset.h").write_text(f"{violin}\n{expected}\n{section}\n{entry}", encoding="utf-8")
    result = build_run(
        out,
        "handoff",
        [*STRICT, "-Wno-unused-parameter", "-fno-strict-aliasing", "-std=gnu11", "-fshort-wchar"],
        [ROOT / "tests/handoff_test.c", *objects],
        [EDK, EDK / "X64", out, FDT_DIR],
        [synthetic],
    )
    match = re.search(r"\*Mailbox = .*?(0x[0-9a-fA-F]+)ULL", code)
    mailbox = int(match.group(1), 16)
    region = descriptors()["Low RAM 3"]
    require(inside((mailbox, mailbox + 24), region), "Re-evaluate the legacy mailbox")
    return {
        "test": result,
        "o1_table_only_calls_publish": 0,
        "with_mocked_hob_calls_publish": 1,
        "legacy_mailbox_in_low_ram_3": True,
        "actual_initrd_accessed": False,
    }
