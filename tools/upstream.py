"""Single entry point for the locally pinned UniXNU Python modules."""

import sys

from .sources import CORE

sys.path.insert(0, str(CORE / "scripts"))
from unixnu import cli, config, devicetree, kernel
from unixnu.devicetree import read_fdt, registers

__all__ = ("cli", "config", "devicetree", "kernel", "read_fdt", "registers")
