"""Separate-container behavioral verifier for the analog audio regression."""
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
from threading import Event
from time import sleep
import traceback

# This fixture comes from the verifier's fresh image, outside the transferred paths.
sys.path.insert(0, "/app/repro")
from fixture import analog, desktop, wait_for

HEADPHONES = "󰋋"
SPEAKER_ROW = "󰓃"
SPEAKER_MEDIUM = ""
SPEAKER_HIGH = ""
MUTED = ""

SHELL_FILES = (
    "AudioNodesModel.js", "AudioPanel.qml", "Osd.qml", "OsdModel.js",
    "PanelModel.js", "UntypedInput.qml", "qmldir",
)
BIN_FILES = ("omarchy-audio-output-volume", "omarchy-osd")


def verify_artifacts():
    for directory, names in (("shell", SHELL_FILES), ("bin", BIN_FILES)):
        for name in names:
            path = Path("/app") / directory / name
            info = path.lstat()
            assert stat.S_ISREG(info.st_mode), f"{path} must be a regular file"
            assert not info.st_mode & (stat.S_ISUID | stat.S_ISGID), f"{path} has an elevated mode"
            if directory == "bin":
                assert os.access(path, os.X_OK), f"{path} is not executable"
    # No candidate process should be able to write the score.
    subprocess.run(
        ["/usr/bin/runuser", "-u", "desktop", "--", "/usr/bin/bash", "-c",
         '[[ ! -r /tests/check.py && ! -w /logs/verifier/reward.txt ]]'],
        check=True,
    )


def node(name, description):
    return {"name": name, "description": description, "audio": {}}


def rows(shell):
    return {row["name"]: row for row in shell.inspect()["rows"]}


def expect_route(shell, device, route, bar, glyph):
    def observed():
        state = shell.inspect()
        row = next((row for row in state["rows"] if row["name"] == device["name"]), {})
        label = row.get("label", "")
        if device["description"].casefold() not in label.casefold():
            return False
        if label.casefold().count(route.casefold()) != 1:
            return False
        return state["bar"] == bar and row.get("glyph") == glyph
    wait_for(observed, f"{route}: incorrect bar, row glyph, or route label")


def seed_desktop(shell, *, headphones=False, with_mic=False):
    suffix = secrets.token_hex(4)
    primary, source = analog(
        f"alsa_output.pci-{suffix}.analog-stereo", f"Controller {suffix}",
        f"Internal speakers {suffix}", f"Front headphones {suffix}", f"Line out {suffix}",
    )
    secondary, other = analog(
        f"alsa_output.usb-{suffix}.analog-stereo", f"USB DAC {suffix}",
        "Main speakers", "Rear headphones", "Line connector",
    )
    # Some drivers report route type clearly even when neither the port's
    # internal ID nor the translated description is an English keyword.
    source["ports"][1].update(name=f"[Out] {suffix}", description=f"Casque USB {suffix}")
    if headphones:
        source["active_port"] = source["ports"][1]["name"]
    bluetooth = node(f"bluez_output.{suffix}", f"AirPods {suffix}")
    dsp = node(f"effects.{suffix}", f"Effects {suffix}")
    daemon = shell.daemon
    daemon.sinks = [other, None, source, {"name": bluetooth["name"], "ports": []}]
    daemon.default = daemon.target = primary["name"]
    daemon.levels = {item["name"]: [32768, 39322] for item in (primary, secondary, bluetooth)}
    machine = {
        "sinks": [primary, secondary, bluetooth, dsp],
        "volumeSink": primary, "defaultSink": primary, "volume": 0.6,
        "source": {"id": 23} if with_mic else None,
    }
    shell.start()
    shell.configure(**machine)
    return primary, secondary, bluetooth, dsp, source, other, machine


def jack_and_healthy_routes():
    with desktop() as shell:
        primary, secondary, bluetooth, _, source, _, machine = seed_desktop(shell)
        daemon = shell.daemon
        speaker, headphones, line = source["ports"]
        expect_route(shell, primary, speaker["description"], SPEAKER_MEDIUM, SPEAKER_ROW)

        if secrets.randbelow(2):
            # A few driver profiles report the type via the English port ID.
            headphones.update(name="analog-output-headphone", type="Unknown")
        daemon.change_port(primary["name"], headphones["name"])
        expect_route(shell, primary, headphones["description"], HEADPHONES, HEADPHONES)
        assert rows(shell)[secondary["name"]]["glyph"] == SPEAKER_ROW
        assert rows(shell)[bluetooth["name"]]["glyph"] == HEADPHONES

        for port in (line, speaker):
            daemon.change_port(primary["name"], port["name"], event="card")
            expect_route(shell, primary, port["description"], SPEAKER_MEDIUM, SPEAKER_ROW)

        # A description already present in the controller's name is kept once.
        machine["sinks"][0]["description"] += " " + speaker["description"].upper()
        shell.configure(**machine)
        assert rows(shell)[primary["name"]]["label"].casefold().count(speaker["description"].casefold()) == 1

        # A port-less USB/Bluetooth node still derives its icon from its own metadata.
        machine.update(volumeSink=bluetooth, defaultSink=bluetooth)
        shell.configure(**machine)
        assert shell.inspect()["bar"] == HEADPHONES
        shell.command("omarchy-osd", "-i", "volume-medium", "-p", "60")
        assert shell.inspect()["osd"]["icon"] == HEADPHONES

        # Both the actual mute and the zero-volume branch take priority over a headset.
        machine["muted"] = True
        shell.configure(**machine)
        assert shell.inspect()["bar"] == MUTED
        machine.update(muted=False, volume=0)
        shell.configure(**machine)
        assert shell.inspect()["bar"] == MUTED


def hardware_volume_and_unrelated_osd():
    with desktop() as shell:
        primary, secondary, _, effects, source, _, machine = seed_desktop(shell, headphones=True)
        daemon = shell.daemon
        machine["defaultSink"] = effects
        daemon.default = effects["name"]
        shell.configure(**machine)
        expect_route(shell, primary, source["ports"][1]["description"], HEADPHONES, HEADPHONES)

        # The selected physical volume target can differ from the default
        # effects node or the bar's cached volume target.
        def popup(action, target, icon, value):
            daemon.target = target["name"]
            shell.command("omarchy-audio-output-volume", action)
            osd = shell.inspect()["osd"]
            assert osd["icon"] == icon, f"{action} for {target['description']}: wrong OSD icon"
            assert osd["value"] == value and osd["hasProgress"], f"{action}: wrong OSD value"
            assert osd["message"] == f"{value}%"
            assert not daemon.mutes.get(target["name"]) or icon == MUTED

        popup("raise", secondary, SPEAKER_HIGH, 65)
        assert daemon.levels[secondary["name"]] == [35498, 42598]
        assert daemon.levels[primary["name"]] == [32768, 39322]
        popup("raise", primary, HEADPHONES, 65)
        assert daemon.levels[primary["name"]] == [35498, 42598]
        popup("mute-toggle", primary, MUTED, 65)
        assert daemon.mutes[primary["name"]]
        popup("-100", primary, MUTED, 0)
        assert daemon.levels[primary["name"]] == [0, 0]

        # Passing through the arbitrary JSON/message path must still work.
        text = 'Switched to "Studio" \\ Lane'
        shell.command("omarchy-osd", "-i", "volume-high", "-m", text, "-d", "750")
        osd = shell.inspect()["osd"]
        assert osd["icon"] == SPEAKER_HIGH and osd["message"] == text and osd["duration"] == 750
        shell.command("omarchy-osd", "-i", "brightness", "-p", "37")
        osd = shell.inspect()["osd"]
        assert osd["icon"] == "󰍹" and osd["value"] == 37


def absent_and_unclassified_routes():
    with desktop() as shell:
        primary, _, bluetooth, _, source, _, machine = seed_desktop(shell, headphones=True)
        daemon = shell.daemon
        expect_route(shell, primary, source["ports"][1]["description"], HEADPHONES, HEADPHONES)

        daemon.change_port(primary["name"], "port-no-longer-listed")
        wait_for(lambda: rows(shell)[primary["name"]]["label"] == primary["description"],
                 "Missing active port left a stale row description")
        assert shell.inspect()["bar"] == SPEAKER_MEDIUM
        # An unclassified port contributes its name but doesn't override the node's icon.
        daemon.sinks[-1].update(
            active_port="custom", ports=[
                {"name": "unused", "type": "Unknown"},
                {"name": "custom", "type": "Unknown", "description": "Wireless route"},
            ],
        )
        daemon.emit("card")
        machine.update(volumeSink=bluetooth, defaultSink=bluetooth)
        shell.configure(**machine)
        expect_route(shell, bluetooth, "Wireless route", HEADPHONES, HEADPHONES)
        daemon.sinks[-1]["ports"].pop(0)
        daemon.emit("sink")
        wait_for(lambda: rows(shell)[bluetooth["name"]]["label"] == bluetooth["description"],
                 "Single-port output has a redundant description")

        daemon.change_port(primary["name"], source["ports"][2]["name"])
        wait_for(lambda: source["ports"][2]["description"] in rows(shell)[primary["name"]]["label"],
                 "Valid port snapshot did not recover after a missing port")
        daemon.malformed = True
        daemon.emit("card")
        wait_for(lambda: rows(shell)[primary["name"]]["label"] == primary["description"],
                 "Malformed snapshot left the old port visible")
        assert shell.inspect()["bar"] == HEADPHONES


def event_lifetime_and_microphone():
    with desktop() as shell:
        primary, _, _, _, source, _, machine = seed_desktop(shell, headphones=True, with_mic=True)
        daemon = shell.daemon
        expect_route(shell, primary, source["ports"][1]["description"], HEADPHONES, HEADPHONES)
        assert daemon.max_subscribers == 1
        wait_for(lambda: shell.inspect()["microphone"]["known"], "Virtual microphone is unknown")

        daemon.microphone = (0.71, True)
        daemon.emit("source", 23)
        wait_for(lambda: shell.inspect()["microphone"] == {"known": True, "volume": 0.71, "muted": True},
                 "Source change failed to reach virtual microphone")
        issued = daemon.snapshot_count()
        sleep(0.6)
        assert daemon.snapshot_count() == issued, "Idle source-only events caused route polling"

        machine["source"] = None
        shell.configure(**machine)
        started, release = Event(), Event()
        daemon.hold_snapshot = (started, release)
        daemon.change_port(primary["name"], source["ports"][0]["name"])
        assert started.wait(3), "No route read for the first event"
        try:
            daemon.change_port(primary["name"], source["ports"][2]["name"], event="card")
            # Let the event reach Quickshell while the older read is still held.
            sleep(0.3)
        finally:
            release.set()
        expect_route(shell, primary, source["ports"][2]["description"], SPEAKER_MEDIUM, SPEAKER_ROW)

        daemon.disconnect()
        wait_for(lambda: rows(shell)[primary["name"]]["label"] == primary["description"],
                 "Audio server stopped but old route stayed visible")
        daemon.change_port(primary["name"], source["ports"][1]["name"])
        daemon.available = True
        expect_route(shell, primary, source["ports"][1]["description"], HEADPHONES, HEADPHONES)
        assert daemon.max_subscribers == 1
        assert daemon.count(("pactl", "subscribe")) >= 2, "Audio connection was never re-established"
        issued = daemon.snapshot_count()
        sleep(0.6)
        assert daemon.snapshot_count() == issued, "Route reader kept polling after reconnect"


if __name__ == "__main__":
    checks = (
        verify_artifacts, jack_and_healthy_routes, hardware_volume_and_unrelated_osd,
        absent_and_unclassified_routes, event_lifetime_and_microphone,
    )
    passed = 0
    for check in checks:
        try:
            check()
        except Exception:
            print(f"FAIL {check.__name__}", flush=True)
            traceback.print_exc()
            if check is verify_artifacts:
                break
        else:
            print(f"PASS {check.__name__}", flush=True)
            passed += 1
    print(f"{passed}/{len(checks)} behavioral groups passed", flush=True)
    sys.exit(passed != len(checks))
