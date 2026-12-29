"""Evaluate UniXNU's source-level configuration and keep build/release disabled."""

import contextlib
import io
import json
import tomllib

from . import stage_os
from .sources import BOARD_REPOS, CORE, REPOS, ROOT, SOC, pins
from .upstream import cli, config, devicetree, kernel
from .validation import require


def context_factory(out, references):
    stage_os.stage(CORE, out / "os")
    flags = ["-D", str(ROOT), "--out", str(out / "unixnu"), "--local-module", f"soc:xring-o1={SOC}"]
    for name in sorted(references):
        flags.extend(["--local-module", f"refer:{name}={REPOS / name}"])

    def context(command, *args):
        return cli.Context(cli.parser().parse_args([command, *args, *flags]))

    cli.cmd_defconfig(context("defconfig", "jinghu_macos_defconfig"))
    return context


def configure(out):
    context = context_factory(out, pins().keys() - BOARD_REPOS)
    ctx = context("status", "--json")
    with contextlib.redirect_stdout(io.StringIO()) as captured:
        cli.cmd_status(ctx)
    status = json.loads(captured.getvalue())
    (out / "status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
    require(
        ctx.example and status["name"] == "jinghu" and status["configured"], "Offline configuration"
    )
    require(config.active_page_size(ctx) == 16384, "XNU page size")
    require(
        ctx.modules["driver", "ArmCpu"].path.resolve() == (SOC / "drivers/ArmCpu").resolve(),
        "Wrong CPU source",
    )
    local = tomllib.loads((ROOT / "board.toml").read_text(encoding="utf-8"))
    require(
        not any(x in local for x in ("root", "userdata")), "No local partition assignments permitted"
    )
    require(
        all(set(win) <= {"name", "component", "optional"} for win in ctx.board["userdata"]["windows"]),
        "Unexpected volume coordinates",
    )
    try:
        ctx.refuse_example()
    except cli.Error as err:
        require("EXAMPLE" in str(err), "Unexpected build guard error")
    else:
        raise ValueError("Offline profile must refuse image builds")
    # Input-file preflight only. No assembled tree, SDK or kernel is produced.
    ctx.tree = ctx.root
    kernel.preflight(ctx)
    fdt = devicetree.compile_hardware(ctx)
    return status, fdt


def reference_profile(path, profile):
    """Compare declared inputs only; a component name is not evidence that it links."""
    doc = tomllib.loads((path / "board.toml").read_text(encoding="utf-8"))
    override = doc.get("os_overrides", {}).get(profile, {})
    kernel_plan = doc["kernel"] | override.get("kernel", {})
    components = override.get("components", doc["components"])["include"]
    require(
        kernel_plan["defconfig"] == doc["package"]["defconfig"][profile], "Reference OS not selected"
    )
    require(len(components) == len(set(components)), "Duplicate reference component")
    return {
        "defconfig": kernel_plan["defconfig"],
        "components": components,
        "declared_component_count": len(components),
        "declared_archive_count": len(kernel_plan["archives"]),
        "patch_series": kernel_plan["patch_series"],
    }


def compare_profiles(status):
    profile = status["board"]["board"]["os_profile"]
    boards = {"sheng_v1": REPOS / "UniXNU-sheng-v1", "violin": REPOS / "UniXNU-violin", "jinghu": ROOT}
    refs = {name: reference_profile(folder, profile) for name, folder in boards.items()}
    common = set.intersection(*(set(row["components"]) for row in refs.values()))
    selected = {item["id"] for item in status["components"]}
    require(common == selected == set(refs["jinghu"]["components"]), "Component intersection changed")
    return {"profile": profile, "declared_only": True, "common_names": sorted(common), "boards": refs}


def summary(status):
    loaded = {m["name"]: m["revision"] for m in status["modules"] if m["kind"] in ("driver", "kit")}
    catalog = {s["id"]: s["revision"] for s in status["components"]}
    return {
        "profile": status["board"]["board"]["os_profile"],
        "name": status["name"],
        "example_guard": True,
        "xnu_page_size": 16384,
        "components": [s["id"] for s in status["components"]],
        "component_revisions_used": loaded,
        "catalog_revisions_for_comparison": catalog,
        "cpu_source": "UniXNU-xring-o1-common/drivers/ArmCpu",
        "reference_comparison": compare_profiles(status),
    }
