"""Drive the actual Lua workspace mode through recorded Hyprland geometry."""
import json
from math import floor
import os
from pathlib import Path
import pwd
import stat
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, main

PERSON = pwd.getpwnam("desktop")


def lua(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key} = {lua(item)}" for key, item in value.items()) + "}"
    if isinstance(value, list):
        return "{" + ", ".join(map(lua, value)) + "}"
    return json.dumps(value)


def make_monitor(width, height, scale, *, transform=0, x=0, y=0):
    return dict(width=width, height=height, scale=scale, transform=transform, x=x, y=y,
                reserved=dict(left=12, top=26, right=6, bottom=8))


def bounds(monitor):
    width = floor(monitor["width"] / monitor["scale"] + 0.5)
    height = floor(monitor["height"] / monitor["scale"] + 0.5)
    if monitor["transform"] % 2:
        width, height = height, width
    inset = monitor["reserved"]
    return (monitor["x"] + inset["left"], monitor["y"] + inset["top"],
            width - inset["left"] - inset["right"], height - inset["top"] - inset["bottom"])


def window(name, monitor, x, y, width, height, **options):
    return dict(name=name, monitor=monitor, at=dict(x=x, y=y), size=dict(x=width, y=height), **options)


def pair(monitor, *, group=None):
    x, y, width, height = bounds(monitor)
    labels = {"group": group} if group else {}
    return [
        window("left", monitor, x, y, width // 2, height, **labels),
        window("right", monitor, x + width // 2, y, width - width // 2, height, **labels),
    ]


class FloatingWorkspace(TestCase):
    def scene(self, windows, *, titlebars=False, saved=False, reload=False):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            root.chmod(0o755)
            state = root / "state"
            state.mkdir()
            state.chmod(0o755)
            home = root / "home"
            home.mkdir()
            os.chown(home, PERSON.pw_uid, PERSON.pw_gid)
            (state / "omarchy/current/theme").mkdir(parents=True)
            paths = ["omarchy", "omarchy/current", "omarchy/current/theme"]
            for name in paths:
                (state / name).chmod(0o755)
            colors = state / "omarchy/current/theme/colors.toml"
            colors.write_text('foreground = "#eeeeee"\nbackground = "#111111"\naccent = "#ff9900"\n')
            colors.chmod(0o644)
            if saved:
                overrides = state / "omarchy/workspace-layouts"
                overrides.mkdir()
                overrides.chmod(0o755)
                entry = overrides / "1.lua"
                entry.write_text('o.workspace_mode({ workspace = "1", mode = "floating" })\n')
                entry.chmod(0o644)
            scenario = root / "scenario.lua"
            scenario.write_text("return " + lua(dict(windows=windows, saved=saved, reload=reload)))
            scenario.chmod(0o644)
            result = run(
                ["lua", "/app/repro/run.lua", str(scenario)], cwd="/app",
                env={"HOME": str(home), "XDG_STATE_HOME": str(state), "OMARCHY_PATH": "/app",
                     "PATH": "/usr/bin:/bin", "TITLEBARS_INSTALLED": "1" if titlebars else "0",
                     "TITLEBARS_LOADED": "1" if titlebars else "0"},
                user=PERSON.pw_uid, group=PERSON.pw_gid, extra_groups=[],
                capture_output=True, text=True, timeout=5,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            observations = {}
            for line in result.stdout.splitlines():
                stage, name, *values = line.split("\t")
                observations[stage, name] = tuple(map(int, values))
            return observations

    def assert_in_place(self, outputs, tiles, *, titlebar=0, stage="float"):
        for tile in tiles:
            with self.subTest(window=tile["name"]):
                x, y = tile["at"].values()
                width, height = tile["size"].values()
                placed = outputs[stage, tile["name"]]
                self.assertEqual(placed[:5], (x + 10, y + 10 + titlebar,
                                             width - 20, height - 20 - titlebar, 1))

    def test_rotated_and_fractional_flush_edges(self):
        for monitor in (
            make_monitor(1920, 1080, 1.3333333730697632),
            make_monitor(1698, 1244, 1.37, transform=1, x=-912, y=91),
            make_monitor(2560, 1440, 1.45, transform=3, x=1400, y=-170),
            make_monitor(2256, 1504, 1.5),
            make_monitor(1536, 960, 1.0),
        ):
            with self.subTest(monitor=monitor):
                tiles = pair(monitor)
                result = self.scene(tiles)
                self.assert_in_place(result, tiles)
                for tile in tiles:
                    self.assertEqual(result["tile", tile["name"]][4], 0)

    def test_group_reflow_and_reload_keep_original_slots(self):
        monitor = make_monitor(1920, 1080, 1.3333333730697632)
        tiles = pair(monitor, group="browser-tabs")
        result = self.scene(tiles, titlebars=True, saved=True, reload=True)
        self.assert_in_place(result, tiles, titlebar=30)
        self.assert_in_place(result, tiles, titlebar=30, stage="reload")
        self.assertEqual(result["tile", "left"][4], 0)
        self.assertEqual(result["tile", "right"][4], 0)

    def test_one_pixel_offscreen_and_lone_windows_cascade(self):
        monitor = make_monitor(2560, 1440, 1.52, x=-200, y=85)
        x, y, width, height = bounds(monitor)
        offscreen = window("beyond-edge", monitor, x + width // 2 + 1, y,
                           width - width // 2, height)
        lone = window("full-column", monitor, x, y, width, height)
        result = self.scene([offscreen, lone], titlebars=True)
        a, b = (result["float", name] for name in ("beyond-edge", "full-column"))
        self.assertEqual(a[2:5], (min(1100, floor(width * 0.64)), min(760, floor(height * 0.68)), 1))
        self.assertEqual(a[2:5], b[2:5])
        self.assertGreaterEqual(a[1] - 30, y)
        self.assertGreaterEqual(b[1] - 30, y)
        self.assertGreater(b[1], a[1])

    def test_dialog_pin_fullscreen_and_other_workspace_stay_intact(self):
        monitor = make_monitor(1920, 1080, 1.3333333730697632)
        protected = [
            window("dialog", monitor, 211, 100, 480, 360, floating=True),
            window("pinned", monitor, 98, 156, 620, 430, floating=True, pinned=True),
            window("fullscreen", monitor, 0, 0, 1440, 810, fullscreen=2),
            window("other", monitor, 43, 81, 610, 320, workspace=2),
        ]
        result = self.scene(protected)
        for spec in protected:
            name = spec["name"]
            geometry = (*spec["at"].values(), *spec["size"].values())
            for stage in ("float", "tile"):
                observed = result[stage, name]
                self.assertEqual(observed[:4], geometry)
                self.assertEqual(observed[4], int(spec.get("floating", False)))
                self.assertEqual(observed[6], spec.get("fullscreen", 0))


if __name__ == "__main__":
    mode = Path("/app/default/hypr/workspace-modes.lua").lstat().st_mode
    if not stat.S_ISREG(mode):
        raise SystemExit("The workspace mode must be a regular Lua file")
    main(verbosity=2)
