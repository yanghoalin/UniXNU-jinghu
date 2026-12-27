"""Host compiler and test executable helpers, shared across driver and firmware checks."""

import subprocess
from pathlib import Path

from .sources import CORE, FDT_DIR, REPOS, ROOT

EDK = REPOS / "edk2/MdePkg/Include"
DLOAD = CORE / "drivers/DarwinBoot/DarwinBootPkg/Driver"
STRICT = ["gcc", "-Wall", "-Wextra", "-Werror", "-O2"]
FDT_UNITS = [FDT_DIR / name for name in ("fdt.c", "fdt_ro.c", "fdt_check.c")]


def execute(argv, env=None):
    proc = subprocess.run(
        argv,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=90,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError(f"{Path(argv[0]).name} ({proc.returncode})\n{proc.stdout}{proc.stderr}")
    return proc.stdout.strip()


def build_run(out, name, compiler, sources, includes, arguments=(), env=None):
    exe = out / (name + ".exe")
    flags = [x for path in includes for x in ("-I", path)]
    execute([*compiler, *flags, *sources, "-o", exe])
    return execute([exe, *arguments], env)
