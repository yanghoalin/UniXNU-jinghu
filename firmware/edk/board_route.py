"""Static O80 dispatch and file-service evidence. No firmware execution."""

from uuid import UUID

from tools.validation import require

from .pair import guid, pe_info, read
from .volume import sections

APRIORI = UUID("fc510ee7-ffdc-11d4-bd41-0080c73c8881")
STORAGE = {
    "DiskIoDxe": "Mu_Basecore/MdeModulePkg/Universal/Disk/DiskIoDxe/DiskIoDxe.inf",
    "PartitionDxe": "Mu_Basecore/MdeModulePkg/Universal/Disk/PartitionDxe/PartitionDxe.inf",
    "Fat": "Mu_Basecore/FatPkg/EnhancedFatDxe/Fat.inf",
}
INTERFACES = {
    "O1UfsDxe": ("DevicePath", "BlockIo"),
    "DiskIoDxe": ("BlockIo", "DiskIo"),
    "PartitionDxe": ("DevicePath", "BlockIo", "DiskIo"),
    "Fat": ("BlockIo", "DiskIo", "SimpleFileSystem"),
    "UniXNU": ("SimpleFileSystem",),
    "DarwinBoot": ("SimpleFileSystem",),
}


def early_order(index, fdt, gop):
    require(APRIORI in index and index[APRIORI][0] == 2, "Missing DXE APRIORI file")
    parts = list(sections(index[APRIORI][1]))
    require(len(parts) == 1 and parts[0][0] == 0x19, "Expected one DXE APRIORI raw section")
    raw = parts[0][1]
    require(0 < len(raw) <= 16 * len(index) and not len(raw) % 16, "Invalid dispatch list size")
    ids = [UUID(bytes_le=raw[i : i + 16]) for i in range(0, len(raw), 16)]
    require(len(set(ids)) == len(ids) and set(ids) <= index.keys(), "Invalid early module references")
    require(fdt in ids and gop in ids and ids.index(fdt) < ids.index(gop), "Expected O1 FDT before GOP")
    return {"entries": len(ids), "fdt_position": ids.index(fdt) + 1, "gop_position": ids.index(gop) + 1}


def check_interfaces(work, binaries):
    dec = read(work / "Mu_Basecore/MdePkg/MdePkg.dec")
    found = {}
    for module, names in INTERFACES.items():
        status = 10 if module == "UniXNU" else 11
        for name in names:
            ident = guid(dec, "gEfi" + name + "ProtocolGuid")
            try:
                pe_info(binaries[module], status, ident)
            except ValueError as error:
                raise ValueError(f"{module} lacks mapped {name} protocol evidence") from error
        found[module] = list(names)
    return found
