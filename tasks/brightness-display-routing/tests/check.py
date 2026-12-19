"""Offline verifier for Omarchy focused-display brightness routing and DDC caching."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import tempfile
import textwrap
import time
from pathlib import Path


def write_executable(path: Path, content: str) -> Path:
    path.write_text(textwrap.dedent(content).lstrip("\n"), encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


class FakeDisplayEnv:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.bin_dir = tmp / "bin"
        self.runtime_dir = tmp / "runtime"
        self.drm_root = tmp / "drm"
        self.displays_conf = tmp / "displays.conf"
        self.state_file = tmp / "state.json"
        self.log_file = tmp / "calls.log"

        for d in (self.bin_dir, self.runtime_dir, self.drm_root):
            d.mkdir(parents=True, exist_ok=True)

        self.reset_state()
        self._install_mocks()

    def reset_state(self, **overrides) -> None:
        state = {
            "focused": "DP-1",
            "apple_monitors": [],
            "backlight_device": "intel_backlight",
            "backlight_pct": 60,
            "ddc_displays": [
                {"bus": 14, "connector": "card0-DP-10", "current": 40, "max": 100},
                {"bus": 7, "connector": "card1-DP-1", "current": 128, "max": 255},
            ],
            "fail_getvcp_buses": [],
            "fail_setvcp_buses": [],
        }
        state.update(overrides)
        self.state_file.write_text(json.dumps(state))
        self.log_file.write_text("")

    def load_state(self) -> dict:
        return json.loads(self.state_file.read_text())

    def calls(self) -> list[list[str]]:
        if not self.log_file.exists():
            return []
        return [json.loads(line) for line in self.log_file.read_text().splitlines() if line.strip()]

    def env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = os.environ.copy()
        env["PATH"] = f"{self.bin_dir}:{env['PATH']}"
        env["XDG_RUNTIME_DIR"] = str(self.runtime_dir)
        env["DRM_ROOT"] = str(self.drm_root)
        env["DISPLAYS_CONF"] = str(self.displays_conf)
        env["STATE_FILE"] = str(self.state_file)
        env["CALL_LOG"] = str(self.log_file)
        if extra:
            env.update(extra)
        return env

    def run_display(self, *args: str, extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "/app/bin/omarchy-brightness-display", *args],
            env=self.env(extra),
            capture_output=True,
            text=True,
            timeout=10,
        )

    def _install_mocks(self) -> None:
        write_executable(
            self.bin_dir / "omarchy-hyprland-monitor-focused",
            """
            #!/usr/bin/env python3
            import json, os
            from pathlib import Path
            s = json.loads(Path(os.environ["STATE_FILE"]).read_text())
            print(s["focused"])
            """,
        )

        write_executable(
            self.bin_dir / "omarchy-hyprland-monitor-focused-apple",
            """
            #!/usr/bin/env python3
            import json, os, sys
            from pathlib import Path
            s = json.loads(Path(os.environ["STATE_FILE"]).read_text())
            mon = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else s["focused"]
            with Path(os.environ["CALL_LOG"]).open("a") as fh:
                fh.write(json.dumps(["apple-check", mon]) + "\\n")
            sys.exit(0 if mon in s.get("apple_monitors", []) else 1)
            """,
        )

        write_executable(
            self.bin_dir / "omarchy-brightness-display-apple",
            """
            #!/usr/bin/env python3
            import json, os, sys
            from pathlib import Path
            with Path(os.environ["CALL_LOG"]).open("a") as fh:
                fh.write(json.dumps(["apple-bin", *sys.argv[1:]]) + "\\n")
            if not any(a.endswith("%") for a in sys.argv[1:]):
                print("77")
            """,
        )

        write_executable(
            self.bin_dir / "omarchy-hw-display",
            """
            #!/usr/bin/env python3
            import json, os
            from pathlib import Path
            s = json.loads(Path(os.environ["STATE_FILE"]).read_text())
            print(s["backlight_device"])
            """,
        )

        write_executable(
            self.bin_dir / "brightnessctl",
            """
            #!/usr/bin/env python3
            import json, os, sys
            from pathlib import Path
            sp = Path(os.environ["STATE_FILE"])
            s = json.loads(sp.read_text())
            args = sys.argv[1:]
            with Path(os.environ["CALL_LOG"]).open("a") as fh:
                fh.write(json.dumps(["brightnessctl", *args]) + "\\n")
            if "-m" in args:
                pct = s["backlight_pct"]
                print(f"{s['backlight_device']},backlight,{pct*10},{pct}%,1000")
                sys.exit(0)
            if "set" in args:
                val = args[args.index("set") + 1]
                if val.endswith("%"):
                    s["backlight_pct"] = int(val[:-1])
                sp.write_text(json.dumps(s))
                sys.exit(0)
            sys.exit(2)
            """,
        )

        write_executable(
            self.bin_dir / "omarchy-osd",
            """
            #!/usr/bin/env python3
            import json, os, sys
            from pathlib import Path
            with Path(os.environ["CALL_LOG"]).open("a") as fh:
                fh.write(json.dumps(["omarchy-osd", *sys.argv[1:]]) + "\\n")
            """,
        )

        write_executable(
            self.bin_dir / "ddcutil",
            """
            #!/usr/bin/env python3
            import json, os, sys
            from pathlib import Path

            sp = Path(os.environ["STATE_FILE"])
            s = json.loads(sp.read_text())
            args = sys.argv[1:]
            with Path(os.environ["CALL_LOG"]).open("a") as fh:
                fh.write(json.dumps(["ddcutil", *args]) + "\\n")

            if "detect" in args:
                for idx, d in enumerate(s.get("ddc_displays", []), 1):
                    print(f"Display {idx}")
                    print(f"   I2C bus:  /dev/i2c-{d['bus']}")
                    print(f"   DRM connector:           {d['connector']}")
                sys.exit(0)

            bus = int(args[args.index("--bus") + 1])
            if "getvcp" in args:
                if bus in s.get("fail_getvcp_buses", []):
                    sys.exit(1)
                for d in s.get("ddc_displays", []):
                    if d["bus"] == bus:
                        print(f"VCP 10 C {d['current']} {d['max']}")
                        sys.exit(0)
                sys.exit(1)

            if "setvcp" in args:
                if bus in s.get("fail_setvcp_buses", []):
                    sys.exit(1)
                raw = int(args[-1])
                for d in s.get("ddc_displays", []):
                    if d["bus"] == bus:
                        d["current"] = raw
                        sp.write_text(json.dumps(s))
                        sys.exit(0)
                sys.exit(1)

            sys.exit(2)
            """,
        )


def test_connector_exact_match_vcp_scaling_and_range_cache() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        fx = FakeDisplayEnv(Path(tmp))

        # 1. Read DP-1 (max=255, cur=128) must NOT match card0-DP-10 (bus 14); must pick bus 7 -> 50%.
        r = fx.run_display()
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "50", f"wrong rounded percentage for 128/255: {r.stdout!r}"
        ddc_calls = [c for c in fx.calls() if c[0] == "ddcutil"]
        assert any("7" in c and "getvcp" in c for c in ddc_calls), f"wrong bus probed: {ddc_calls}"
        assert not any("14" in c for c in ddc_calls), f"DP-1 matched DP-10 bus 14: {ddc_calls}"

        # 2. Fresh range cache: absolute write 80% should SKIP redundant detect AND getvcp!
        fx.log_file.write_text("")
        r = fx.run_display("--monitor", "DP-1", "--no-osd", "80%")
        assert r.returncode == 0, r.stderr
        calls = fx.calls()
        assert not any(c[0] == "ddcutil" and "detect" in c for c in calls), f"redundant detect: {calls}"
        assert not any(c[0] == "ddcutil" and "getvcp" in c for c in calls), f"redundant getvcp on fresh range cache: {calls}"
        assert not any(c[0] == "omarchy-osd" for c in calls), f"--no-osd leaked OSD: {calls}"
        # 80% of 255 = (80 * 255 + 50) // 100 = 204
        dp1 = next(d for d in fx.load_state()["ddc_displays"] if d["bus"] == 7)
        assert dp1["current"] == 204, f"wrong VCP raw target for 80% of 255: {dp1}"

        # 3. Stale range cache (>= 10s old) must re-read getvcp before absolute write, and emit OSD.
        cache_file = fx.runtime_dir / "omarchy-brightness-display-ddc/DP-1.bus"
        cache_file.write_text(f"7 255 {int(time.time()) - 30}\n")
        fx.log_file.write_text("")
        r = fx.run_display("--monitor", "DP-1", "25%")
        assert r.returncode == 0, r.stderr
        calls = fx.calls()
        assert any(c[0] == "ddcutil" and "getvcp" in c for c in calls), "stale range cache did not refresh getvcp"
        assert ["omarchy-osd", "-i", "brightness", "-p", "25"] in calls, f"missing OSD: {calls}"
        dp1 = next(d for d in fx.load_state()["ddc_displays"] if d["bus"] == 7)
        assert dp1["current"] == 64, f"expected (25*255+50)//100=64, got {dp1['current']}"

        # 4. Relative low-brightness 1% stepping on non-100 max (max=60: 3/60 -> 5%, 5%- -> 4%, +5% -> 5%, 0% clamps to 1%).
        fx.reset_state(
            focused="DP-2",
            ddc_displays=[{"bus": 9, "connector": "card0-DP-2", "current": 3, "max": 60}],
        )
        r = fx.run_display("--no-osd", "5%-")
        assert r.returncode == 0, r.stderr
        assert ["omarchy-osd"] not in [c[:1] for c in fx.calls()]
        # 5% -> 4% -> raw (4*60+50)//100 = 2
        assert fx.load_state()["ddc_displays"][0]["current"] == 2
        # From 4% (2/60 -> (200+30)//60 = 3%), +5% steps by +1% -> 4%!
        r = fx.run_display("--no-osd", "+5%")
        assert r.returncode == 0, r.stderr
        # 3% + 1% = 4% -> raw 2 (not 8% -> raw 5!)
        assert fx.load_state()["ddc_displays"][0]["current"] == 2, (
            f"low-brightness +5% did not step by 1%: {fx.load_state()['ddc_displays'][0]}"
        )
        # Clamp 0% -> 1% (raw (1*60+50)//100 = 1)
        r = fx.run_display("--no-osd", "0%")
        assert r.returncode == 0, r.stderr
        assert fx.load_state()["ddc_displays"][0]["current"] == 1


def test_negative_cache_and_bus_renumber_invalidation() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        fx = FakeDisplayEnv(Path(tmp))

        # 1. Unsupported external HDMI-A-1 must fail WITHOUT calling brightnessctl, and cache unavailable.
        fx.reset_state(focused="HDMI-A-1", ddc_displays=[], backlight_pct=60)
        r = fx.run_display("50%")
        assert r.returncode != 0, "unsupported external display should fail"
        assert fx.load_state()["backlight_pct"] == 60, "dimmed internal laptop backlight!"
        assert not any(c[0] == "brightnessctl" for c in fx.calls()), f"touched brightnessctl: {fx.calls()}"
        assert any(c[0] == "ddcutil" and "detect" in c for c in fx.calls())

        # Second call within 60s must hit negative cache and skip ddcutil detect!
        fx.log_file.write_text("")
        r = fx.run_display()
        assert r.returncode != 0
        assert not any(c[0] == "ddcutil" and "detect" in c for c in fx.calls()), (
            f"negative cache did not suppress repeat detect: {fx.calls()}"
        )

        # After negative cache expires (> 60s), detect runs again and succeeds once monitor appears!
        cache_file = fx.runtime_dir / "omarchy-brightness-display-ddc/HDMI-A-1.bus"
        cache_file.write_text(f"unavailable {int(time.time()) - 120}\n")
        fx.reset_state(
            focused="HDMI-A-1",
            ddc_displays=[{"bus": 5, "connector": "card0-HDMI-A-1", "current": 45, "max": 100}],
        )
        r = fx.run_display()
        assert r.returncode == 0 and r.stdout.strip() == "45", (r.returncode, r.stdout, r.stderr)

        # 2. Previously working bus (5) gets renumbered to bus 11 (bus 5 now fails getvcp).
        # Failure on a previously working bus must invalidate cache (NOT mark unavailable for 60s),
        # so the very next call immediately re-detects bus 11 and succeeds!
        fx.reset_state(
            focused="HDMI-A-1",
            ddc_displays=[{"bus": 11, "connector": "card0-HDMI-A-1", "current": 70, "max": 100}],
            fail_getvcp_buses=[5],
        )
        r1 = fx.run_display()
        assert r1.returncode != 0, "stale bus 5 should fail first"
        r2 = fx.run_display()
        assert r2.returncode == 0 and r2.stdout.strip() == "70", (
            f"previously working bus was wrongly marked unavailable instead of invalidated: rc={r2.returncode} out={r2.stdout!r}"
        )


def test_backend_routing_and_platform_guard() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        fx = FakeDisplayEnv(Path(tmp))

        # 1. Internal panel eDP-1 routes to brightnessctl (with --monitor override even when DP-1 is focused).
        fx.reset_state(focused="DP-1", backlight_pct=50)
        r = fx.run_display("--no-osd", "--monitor", "eDP-1", "+5%")
        assert r.returncode == 0, r.stderr
        assert fx.load_state()["backlight_pct"] == 55
        assert not any(c[0] == "ddcutil" for c in fx.calls())
        assert not any(c[0] == "omarchy-osd" for c in fx.calls())

        # 2. Apple Studio Display routes to omarchy-brightness-display-apple, forwarding --no-osd.
        fx.reset_state(focused="DP-3", apple_monitors=["DP-3"])
        r = fx.run_display("--monitor", "DP-3", "--no-osd", "+5%")
        assert r.returncode == 0, r.stderr
        assert ["apple-bin", "--no-osd", "+5%"] in fx.calls(), f"wrong Apple dispatch: {fx.calls()}"
        assert not any(c[0] == "ddcutil" for c in fx.calls())

        # 3. Platform guard: ddc-require-connector-ddc in displays.conf blocks DDC probing when
        # no $DRM_ROOT/card*-DP-1/ddc node exists, and MUST fail without falling back to brightnessctl!
        fx.displays_conf.write_text("ddc-require-connector-ddc\n")
        fx.reset_state(focused="DP-1", backlight_pct=60)
        r = fx.run_display("40%")
        assert r.returncode != 0, "probed DDC despite missing connector ddc node"
        assert not any(c[0] == "ddcutil" for c in fx.calls()), f"called ddcutil despite displays.conf guard: {fx.calls()}"
        assert not any(c[0] == "brightnessctl" for c in fx.calls()), "fell back to internal backlight!"
        assert fx.load_state()["backlight_pct"] == 60

        # Once $DRM_ROOT/card1-DP-1/ddc exists, DDC routing succeeds!
        (fx.drm_root / "card1-DP-1").mkdir(parents=True, exist_ok=True)
        (fx.drm_root / "card1-DP-1/ddc").write_text("")
        fx.log_file.write_text("")
        r = fx.run_display("--no-osd", "40%")
        assert r.returncode == 0, r.stderr
        assert any(c[0] == "ddcutil" and "setvcp" in c for c in fx.calls())


def main() -> None:
    test_connector_exact_match_vcp_scaling_and_range_cache()
    test_negative_cache_and_bus_renumber_invalidation()
    test_backend_routing_and_platform_guard()
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
