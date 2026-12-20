"""Verify Hyprland boots and reloads cleanly without losing Omarchy defaults or user settings."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def parse_phases(output: str) -> dict[str, dict]:
    phases: dict[str, dict] = {}
    current = None
    for line in output.splitlines():
        if line.startswith("PHASE="):
            name = line.split("=", 1)[1]
            current = {"execs": [], "monitors": [], "kv": {}}
            phases[name] = current
        elif current is not None and "=" in line:
            k, v = line.split("=", 1)
            if k == "EXEC":
                current["execs"].append(v)
            elif k == "MONITOR":
                current["monitors"].append(v)
            else:
                current["kv"][k] = v
    return phases


def assert_healthy(phases: dict[str, dict], expect_update_hook: bool = False) -> None:
    for phase_name in ("boot", "reload"):
        assert phase_name in phases, f"Missing phase {phase_name}"
        p = phases[phase_name]
        kv = p["kv"]
        assert kv.get("SAFE_MODE") == "false", f"{phase_name} fell back to safe mode: {kv}"
        assert kv.get("CRASHED") == "false", f"{phase_name} crashed: {kv}"
        assert kv.get("XCURSOR_THEME") == "catppuccin-mocha-mauve-cursors", (
            f"{phase_name} lost user cursor theme: {kv.get('XCURSOR_THEME')}"
        )
        assert kv.get("XCURSOR_SIZE") == "24", f"{phase_name} lost cursor size"
        assert kv.get("TOGGLES_LOADED") == "true", f"{phase_name} did not load toggles"
        assert kv.get("GAPS_IN") == "6", f"{phase_name} lost personal looknfeel gaps_in=6"
        assert kv.get("WINDOW_ABOUT") == "true", f"{phase_name} lost personal window rule"
        if expect_update_hook:
            assert kv.get("UPDATE_MODULE_LOADED") == "true", (
                f"{phase_name} did not load new default module from updated OMARCHY_PATH"
            )
        assert "DP-1,2560x1440@165,0x0,1" in p["monitors"], f"{phase_name} lost user monitor rule"
        for expected_cmd in (
            "omarchy-launch-shell",
            "omarchy-provision-first-run",
            "omarchy-powerprofiles-init",
            "uwsm app -- user-notes-sync",
        ):
            assert expected_cmd in p["execs"], f"{phase_name} missing exec {expected_cmd}: {p['execs']}"


def run_sim(omarchy_path: str) -> dict[str, dict]:
    env = os.environ.copy()
    env["HOME"] = "/app/home"
    env["OMARCHY_PATH"] = omarchy_path
    res = subprocess.run(
        ["/app/bin/hyprland-sim"],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode == 0, f"hyprland-sim failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    return parse_phases(res.stdout)


# 1. Verify normal boot + reload against stock /app/omarchy.
assert_healthy(run_sim("/app/omarchy"), expect_update_hook=False)

# 2. Verify boot + reload against a simulated Omarchy 4.5.1 update with a new default module.
with tempfile.TemporaryDirectory(prefix="omarchy-update-") as tmp:
    updated = Path(tmp) / "omarchy"
    shutil.copytree("/app/omarchy", updated)
    (updated / "default/hypr/post_update_hook.lua").write_text("hl.mark_update_module_loaded()\n")
    assert_healthy(run_sim(str(updated)), expect_update_hook=True)
