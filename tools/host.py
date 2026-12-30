"""Host compiler and test executable helpers, shared across driver and firmware checks."""

import argparse
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .sources import CORE, FDT_DIR, REPOS, ROOT
from .validation import require

EDK = REPOS / "edk2/MdePkg/Include"
DLOAD = CORE / "drivers/DarwinBoot/DarwinBootPkg/Driver"
STRICT = ["gcc", "-Wall", "-Wextra", "-Werror", "-O2"]
FDT_UNITS = [FDT_DIR / name for name in ("fdt.c", "fdt_ro.c", "fdt_check.c")]
SANITIZERS = (
    "-g",
    "-O1",
    "-fno-omit-frame-pointer",
    "-fsanitize=address,undefined",
    "-fno-sanitize-recover=all",
    "-no-pie",
)


def run_replay(description, runner):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--sanitize", action="store_true", help="Run with ASan and UBSan on Linux")
    flags = SANITIZERS if parser.parse_args().sanitize else ()
    with TemporaryDirectory() as temp:
        host = runner(Path(temp), flags)["host"]
    print(host if isinstance(host, str) else "\n".join(host))


def pinned_text(path, digest):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    require(sha256(data).hexdigest() == digest, f"Unreviewed source: {path.name}")
    return data.decode("utf8")


def region(src, begin, end):
    require(src.count(begin) == 1 and src.count(end) == 1, f"Ambiguous source region: {begin}")
    start = src.index(begin)
    return src[start : src.index(end, start)]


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
