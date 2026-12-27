"""Read O80 configuration and firmware headers, without selecting or flashing a variant."""

from pathlib import Path
from struct import iter_unpack, unpack_from

from .validation import require

# Xiaomi dijun-v-oss, O80 goodix_ts_core.h. These are historical IDs only.
LEGACY_IDS = {0x658BD1E7, 0x658CE230}
PREFIX = "goodix_cfg_group_jinghu_csot"


def field(data):
    return data.split(b"\0", 1)[0].decode("ascii")


def config_info(buf):
    require(len(buf) >= 18, "Short config")
    length, checksum, version, count = unpack_from("<IB4sB", buf)
    require(length == len(buf) and checksum == sum(buf[5:]) % 256, "Config size / checksum")
    require(count == 1, "Expected one O80 configuration")
    offset = unpack_from("<H", buf, 16)[0]
    require(offset >= 18 and offset + 121 + 34 <= length, "Config package bounds")
    size, ic, kind, sensor, pid = unpack_from("<I15sBB8s", buf, offset)
    require(size == length - offset and size - 121 <= 4096, "Config package size")
    # Packed metadata = 56 bytes of constants, 14 x 4 register bytes and 9 reserved bytes.
    blob = buf[offset + 121 :]
    require(blob[20:23] == b"O80", "Unexpected touch project")
    config_id = unpack_from("<I", blob, 30)[0]
    return {
        "ic": field(ic),
        "pid": field(pid),
        "type": kind,
        "sensor": sensor,
        "config_id": hex(config_id),
        "old_header_match": config_id in LEGACY_IDS,
        "config_bytes": len(blob),
        "bundle_version": field(version),
    }


def firmware_info(buf):
    require(len(buf) >= 512 and len(buf) % 2 == 0, "Firmware length")
    size, checksum, ic, _, pid, _, count, _, _, bus = unpack_from("<II6s3s8s4sBBBB", buf)
    require(len(buf) == size + 8, "Firmware length field")
    require(
        checksum == sum(pair[0] for pair in iter_unpack("<H", buf[8:])) % (1 << 32), "Firmware checksum"
    )
    require(0 < count <= 47, "O80 firmware table size")
    lengths = [unpack_from("<I", buf, 43 + 10 * i)[0] for i in range(count)]
    require(all(lengths) and sum(lengths) + 512 == len(buf), "Firmware section lengths")
    # A legacy file-header field disagrees with the O80 SPI device tree.
    # Record both observations. Never select a physical bus from this data.
    return {
        "pid": field(pid),
        "ic": field(ic),
        "sections": count,
        "bytes": len(buf),
        "legacy_bus_byte": bus,
        "legacy_interpretation": "SPI" if bus & 1 else "I2C",
        "device_tree_bus": "SPI",
        "bus_label_conflict": not bool(bus & 1),
    }


def inspect(folder: Path):
    fw = firmware_info((folder / "goodix_firmware_jinghu_csot.bin").read_bytes())
    configs = [config_info((folder / (PREFIX + suffix + ".bin")).read_bytes()) for suffix in ("", "_1")]
    require(
        all(
            c["pid"] == fw["pid"] == "7997F" and c["type"] == 1 and c["ic"].upper() == fw["ic"]
            for c in configs
        ),
        "O80 configuration and firmware mismatch",
    )
    require(len({c["config_id"] for c in configs}) == 2, "The two variants must be distinct")
    return {
        "firmware": fw,
        "configs": configs,
        "device_config_id": None,
        "raw_mode_on_device": None,
        "configuration_writes": False,
    }
