"""Read fixed public O80 sources as Git blobs, independently of checkout line endings."""

import subprocess
from hashlib import sha256

from .sources import REPOS, fetch_source, verify
from .validation import require

NAME = "ayyy7128-UniXNU-jinghu"
REVISION = "ca403ec3a7b808e993f474332539dc1958875a9a"
SPEC = {"git": "https://github.com/ayyy7128/UniXNU-jinghu.git", "commit": REVISION}
PEER = REPOS / NAME
TOUCH_CORE = "71e3fafcbf529312db1556ae1bd738d87bd66ff1845e6d70b157dc2578aee121"


def prepare(fetch=False):
    if fetch:
        REPOS.mkdir(parents=True, exist_ok=True)
        fetch_source(NAME, SPEC)
    verify(PEER, REVISION)


def blob(repo, name, digest=None, revision="HEAD"):
    data = subprocess.check_output(
        ["git", "-C", repo, "cat-file", "blob", f"{revision}:{name}"], timeout=30
    )
    if digest:
        require(sha256(data).hexdigest() == digest, f"Unexpected source: {name}")
    return data


def source(name, digest=None):
    return blob(PEER, name, digest, REVISION)
