"""Offline verifier for Bluetooth multi-adapter identity, handoff, and profile confirmation."""

from __future__ import annotations

import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

sys.path.insert(0, "/app/lib")
import bluetooth_select as bs  # noqa: E402


def write_executable(path: Path, content: str) -> Path:
    path.write_text(textwrap.dedent(content).lstrip("\n"), encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def check_selection_and_retry() -> None:
    mac = "AA:BB:CC:DD:EE:FF"
    hci0_path = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
    hci1_path = "/org/bluez/hci1/dev_AA_BB_CC_DD_EE_FF"
    rows = [
        {
            "object_path": hci0_path,
            "adapter": "/org/bluez/hci0",
            "address": mac,
            "name": "Studio Pro",
            "paired": True,
            "bonded": True,
            "trusted": True,
            "connected": False,
        },
        {
            "object_path": hci1_path,
            "adapter": "/org/bluez/hci1",
            "address": mac,
            "name": "Studio Pro",
            "paired": True,
            "bonded": True,
            "trusted": False,
            "connected": False,
        },
    ]

    # 1. Multi-adapter identity: selecting hci1 must resolve to hci1, never hci0.
    resolved = bs.resolve_device_action(rows, hci1_path, "forget")
    assert resolved is not None, "expected resolution for hci1 object path"
    assert resolved["object_path"] == hci1_path, f"resolved wrong adapter object: {resolved}"
    assert resolved["adapter"] == "/org/bluez/hci1", f"wrong adapter: {resolved}"

    # If the selected object disappeared before confirmation, expire instead of falling back to hci0.
    expired = bs.resolve_device_action([rows[0]], hci1_path, "forget")
    assert expired is None, f"disappeared hci1 object must expire, got {expired}"

    # 2. Cross-bus endpoint collision: ALSA USB nodes listed first with identical description.
    device = {"object_path": hci1_path, "address": mac, "name": "Studio Pro"}
    sinks = [
        {
            "id": 41,
            "name": "alsa_output.usb-Studio_Pro-00.analog-stereo",
            "description": "Studio Pro",
            "api": "alsa",
            "device_name": "alsa_card.usb-Studio_Pro-00",
            "mac": "",
        },
        {
            "id": 52,
            "name": "bluez_output.AA_BB_CC_DD_EE_FF.1",
            "description": "Studio Pro",
            "api": "bluez5",
            "device_name": "bluez_card.AA_BB_CC_DD_EE_FF",
            "mac": mac,
        },
    ]
    sources = [
        {
            "id": 42,
            "name": "alsa_input.usb-Studio_Pro-00.mono-fallback",
            "description": "Studio Pro",
            "api": "alsa",
            "device_name": "alsa_card.usb-Studio_Pro-00",
            "mac": "",
        },
        {
            "id": 53,
            "name": "bluez_input.AA_BB_CC_DD_EE_FF.0",
            "description": "Studio Pro",
            "api": "bluez5",
            "device_name": "bluez_card.AA_BB_CC_DD_EE_FF",
            "mac": mac,
        },
    ]
    picked = bs.select_audio_endpoints(device, sinks, sources)
    assert picked["sink"] is not None and picked["sink"]["id"] == 52, f"wrong sink: {picked}"
    assert picked["source"] is not None and picked["source"]["id"] == 53, f"wrong source: {picked}"

    # When only an ALSA device exists with the same display name, never return it.
    picked_alsa_only = bs.select_audio_endpoints(device, [sinks[0]], [sources[0]])
    assert picked_alsa_only["sink"] is None and picked_alsa_only["source"] is None, (
        f"must not select ALSA node for Bluetooth headset: {picked_alsa_only}"
    )

    # Single unambiguous Bluetooth name fallback when MAC metadata is absent works; ambiguous returns None.
    bt_no_mac = {
        "id": 60,
        "name": "bluez_output.unknown.1",
        "description": "Studio Pro",
        "api": "bluez5",
        "device_name": "bluez_card.unknown",
        "mac": "",
    }
    picked_unique = bs.select_audio_endpoints(device, [sinks[0], bt_no_mac], [])
    assert picked_unique["sink"] is not None and picked_unique["sink"]["id"] == 60
    bt_dup = dict(bt_no_mac, id=61, name="bluez_output.unknown2.1")
    picked_ambig = bs.select_audio_endpoints(device, [bt_no_mac, bt_dup], [])
    assert picked_ambig["sink"] is None, f"ambiguous BT fallback should return None: {picked_ambig}"

    # 3. Retry decision when trusted=True but Paired=False, Bonded=False.
    assert bs.choose_retry_action(
        {"paired": False, "bonded": False, "trusted": True, "connected": False},
        auth_failed=True,
    ) == "pair"
    assert bs.choose_retry_action(
        {"paired": False, "bonded": False, "trusted": True, "connected": False},
        auth_failed=False,
    ) == "pair"
    assert bs.choose_retry_action(
        {"paired": True, "bonded": False, "trusted": True, "connected": False},
        auth_failed=True,
    ) == "pair"
    assert bs.choose_retry_action(
        {"paired": True, "bonded": True, "trusted": False, "connected": False},
        auth_failed=False,
    ) == "connect"
    assert bs.choose_retry_action(
        {"paired": True, "bonded": True, "trusted": True, "connected": False},
        auth_failed=True,
    ) == "connect"


def make_mock_busctl(bin_dir: Path, state_file: Path, log_file: Path) -> Path:
    return write_executable(
        bin_dir / "busctl",
        f"""
        #!/usr/bin/env python3
        import json, os, sys, time
        from pathlib import Path

        state_path = Path({str(state_file)!r})
        log_path = Path({str(log_file)!r})

        def load_state():
            return json.loads(state_path.read_text())

        def save_state(s):
            tmp = state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(s))
            tmp.replace(state_path)

        args = sys.argv[1:]
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({{"t": time.monotonic(), "pid": os.getpid(), "args": args}}) + "\\n")

        s = load_state()
        if not args:
            sys.exit(2)

        cmd = args[0]
        if cmd == "get-property":
            _, _svc, obj, _iface, prop = args[:5]
            dev = s["devices"].get(obj)
            if dev is None:
                sys.stderr.write("Call failed: UnknownObject\\n")
                sys.exit(1)
            val = dev.get(prop, False)
            print("b true" if val else "b false")
            sys.exit(0)

        if cmd == "set-property":
            _, _svc, obj, _iface, prop, _sig, raw = args[:7]
            dev = s["devices"].get(obj)
            if dev is None:
                sys.stderr.write("Call failed: UnknownObject\\n")
                sys.exit(1)
            dev[prop] = (raw == "true")
            save_state(s)
            sys.exit(0)

        if cmd == "call":
            _, _svc, obj, iface, method = args[:5]
            if method == "Connect":
                delay = s.get("connect_delay", 0.0)
                if delay:
                    ready = s.get("ready_marker")
                    if ready:
                        Path(ready).write_text("started\\n")
                    time.sleep(delay)
                s = load_state()
                dev = s["devices"].get(obj)
                if dev is None:
                    sys.stderr.write("Call failed: UnknownObject\\n")
                    sys.exit(1)
                if s.get("connect_requires_bond") and not (dev.get("Bonded") or dev.get("Paired")):
                    sys.stderr.write("Call failed: org.bluez.Error.AuthenticationFailed\\n")
                    sys.exit(1)
                dev["Connected"] = True
                save_state(s)
                sys.exit(0)

            if method == "Pair":
                dev = s["devices"].get(obj)
                if dev is None:
                    sys.stderr.write("Call failed: UnknownObject\\n")
                    sys.exit(1)
                if s.get("pair_saves_bond", True):
                    dev["Paired"] = True
                    dev["Bonded"] = True
                else:
                    dev["Paired"] = False
                    dev["Bonded"] = False
                save_state(s)
                sys.exit(0)

            if method == "CancelPairing":
                sys.exit(0)

            if method == "Disconnect":
                mode = s.get("disconnect_mode", "ok")
                if mode == "fail":
                    sys.stderr.write("Call failed: org.bluez.Error.Failed: adapter busy\\n")
                    sys.exit(1)
                if mode == "not_connected":
                    sys.stderr.write("Call failed: org.bluez.Error.NotConnected\\n")
                    sys.exit(1)
                dev = s["devices"].get(obj)
                if dev is not None:
                    dev["Connected"] = False
                    save_state(s)
                sys.exit(0)

            if method == "RemoveDevice":
                target = args[6]
                expected_adapter = target.rsplit("/dev_", 1)[0]
                if obj != expected_adapter:
                    sys.stderr.write(f"Call failed: org.bluez.Error.DoesNotExist on {{obj}}\\n")
                    sys.exit(1)
                if target not in s["devices"]:
                    sys.stderr.write("Call failed: org.bluez.Error.DoesNotExist\\n")
                    sys.exit(1)
                del s["devices"][target]
                save_state(s)
                sys.exit(0)

        sys.stderr.write(f"Unsupported mock busctl args: {{args}}\\n")
        sys.exit(2)
        """,
    )


def check_device_actions() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        runtime_dir = root / "runtime"
        runtime_dir.mkdir()
        state_file = root / "bluez_state.json"
        log_file = root / "busctl.log"

        make_mock_busctl(bin_dir, state_file, log_file)
        env = os.environ.copy()
        env["PATH"] = f"{bin_dir}:{env['PATH']}"
        env["XDG_RUNTIME_DIR"] = str(runtime_dir)

        dev0 = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
        dev1 = "/org/bluez/hci1/dev_AA_BB_CC_DD_EE_FF"

        def reset_state(**overrides):
            state = {
                "devices": {
                    dev0: {"Paired": True, "Bonded": True, "Trusted": True, "Connected": False},
                    dev1: {"Paired": True, "Bonded": True, "Trusted": False, "Connected": False},
                },
                "connect_delay": 0.0,
                "disconnect_mode": "ok",
                "pair_saves_bond": True,
                "connect_requires_bond": False,
            }
            state.update(overrides)
            state_file.write_text(json.dumps(state))
            log_file.write_text("")

        def run_action(*args):
            return subprocess.run(
                ["bash", "/app/bin/bluetooth-device-action", *args],
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )

        # A. Reconnecting an already-paired device with Trusted=false must NOT re-enable Trusted.
        reset_state()
        r = run_action("connect", dev1)
        assert r.returncode == 0, f"connect failed: {r.stderr}"
        st = json.loads(state_file.read_text())
        assert st["devices"][dev1]["Connected"] is True
        assert st["devices"][dev1]["Trusted"] is False, (
            "reconnect silently re-enabled Trusted after user disabled it"
        )

        # B. Forget on hci1 must call RemoveDevice on /org/bluez/hci1 and leave hci0 untouched.
        reset_state()
        r = run_action("forget", dev1)
        assert r.returncode == 0, f"forget on hci1 failed: {r.stderr}"
        st = json.loads(state_file.read_text())
        assert dev1 not in st["devices"], "hci1 device was not removed"
        assert dev0 in st["devices"], "hci0 device was mistakenly removed"

        # C. Pair saving a bond sets Trusted=true and connects; unbonded pair must NOT set Trusted.
        reset_state(
            devices={dev1: {"Paired": False, "Bonded": False, "Trusted": False, "Connected": False}},
            pair_saves_bond=True,
            connect_requires_bond=True,
        )
        r = run_action("pair", dev1)
        assert r.returncode == 0, f"bonded pair failed: {r.stderr}"
        st = json.loads(state_file.read_text())
        assert st["devices"][dev1]["Trusted"] is True, "bonded pair should set Trusted=true"
        assert st["devices"][dev1]["Connected"] is True

        reset_state(
            devices={dev1: {"Paired": False, "Bonded": False, "Trusted": False, "Connected": False}},
            pair_saves_bond=False,
            connect_requires_bond=True,
        )
        r = run_action("pair", dev1)
        st = json.loads(state_file.read_text())
        assert st["devices"][dev1]["Trusted"] is False, (
            "unbonded pair must not set Trusted=true"
        )

        # D. SIGTERM during slow Connect when BlueZ rejects Disconnect -> must exit 131 with error.
        ready = root / "ready_fail"
        reset_state(connect_delay=2.5, disconnect_mode="fail", ready_marker=str(ready))
        proc = subprocess.Popen(
            ["bash", "/app/bin/bluetooth-device-action", "connect", dev1],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 3.0
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ready.exists(), "slow connect did not start"
        proc.send_signal(signal.SIGTERM)
        _, err = proc.communicate(timeout=5)
        assert proc.returncode == 131, (
            f"failed Disconnect during SIGTERM cancel must exit 131, got {proc.returncode} (stderr={err!r})"
        )
        assert err.strip(), "exit 131 should report an error message on stderr"

        # E. SIGTERM during slow Connect when Disconnect returns NotConnected -> clean exit 130.
        ready2 = root / "ready_notconn"
        reset_state(connect_delay=2.5, disconnect_mode="not_connected", ready_marker=str(ready2))
        proc = subprocess.Popen(
            ["bash", "/app/bin/bluetooth-device-action", "connect", dev1],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 3.0
        while not ready2.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ready2.exists(), "slow connect did not start"
        proc.send_signal(signal.SIGTERM)
        _, err = proc.communicate(timeout=5)
        assert proc.returncode == 130, (
            f"NotConnected during cancel should exit 130, got {proc.returncode} (stderr={err!r})"
        )

        # F. Cross-process serialization: slow connect finishes before concurrent disconnect runs,
        # so the disconnect lands last and leaves Connected=False (not overwritten by old connect).
        ready3 = root / "ready_race"
        reset_state(connect_delay=0.35, disconnect_mode="ok", ready_marker=str(ready3))
        p_conn = subprocess.Popen(
            ["bash", "/app/bin/bluetooth-device-action", "connect", dev1],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 3.0
        while not ready3.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ready3.exists(), "first connect did not start"
        p_disc = subprocess.Popen(
            ["bash", "/app/bin/bluetooth-device-action", "disconnect", dev1],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        p_conn.communicate(timeout=5)
        p_disc.communicate(timeout=5)
        assert p_conn.returncode == 0 and p_disc.returncode == 0
        st = json.loads(state_file.read_text())
        assert st["devices"][dev1]["Connected"] is False, (
            "concurrent disconnect ran before slow connect finished; missing cross-process lock"
        )


def make_mock_pactl(bin_dir: Path, state_file: Path, log_file: Path) -> Path:
    return write_executable(
        bin_dir / "pactl",
        f"""
        #!/usr/bin/env python3
        import json, sys
        from pathlib import Path

        state_path = Path({str(state_file)!r})
        log_path = Path({str(log_file)!r})

        def load_state():
            return json.loads(state_path.read_text())

        def save_state(s):
            tmp = state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(s))
            tmp.replace(state_path)

        args = sys.argv[1:]
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(args) + "\\n")

        s = load_state()
        if args[:3] == ["-f", "json", "list"]:
            kind = args[3]
            if kind == "sources":
                s["source_reads"] = s.get("source_reads", 0) + 1
                save_state(s)
                fail_reads = s.get("fail_source_reads", [])
                if (isinstance(fail_reads, list) and s["source_reads"] in fail_reads) or (
                    fail_reads == "all_after_switch" and s.get("switched")
                ):
                    sys.stderr.write("Connection failure: Timeout\\n")
                    sys.exit(1)
            print(json.dumps(s[kind]))
            sys.exit(0)

        if args[0] == "set-card-profile":
            _, card_name, profile = args[:3]
            s["switched"] = True
            for c in s["cards"]:
                if c["name"] == card_name:
                    c["active_profile"] = profile
            scenario = s.get("profiles", {{}}).get(profile)
            if scenario is not None:
                s["sinks"] = json.loads(json.dumps(scenario["sinks"]))
                s["sources"] = json.loads(json.dumps(scenario["sources"]))
            save_state(s)
            sys.exit(0)

        if args[0] in ("set-sink-mute", "set-source-mute"):
            kind = "sinks" if args[0] == "set-sink-mute" else "sources"
            idx = int(args[1])
            val = args[2] in ("1", "true", "yes")
            for ep in s[kind]:
                if ep["index"] == idx:
                    ep["mute"] = val
            save_state(s)
            sys.exit(0)

        sys.stderr.write(f"Unsupported mock pactl args: {{args}}\\n")
        sys.exit(2)
        """,
    )


def check_audio_profile_set() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        state_file = root / "pactl_state.json"
        log_file = root / "pactl.log"
        make_mock_pactl(bin_dir, state_file, log_file)

        env = os.environ.copy()
        env["PATH"] = f"{bin_dir}:{env['PATH']}"
        env["POLL_INTERVAL_SEC"] = "0.01"
        env["MAX_TICKS"] = "8"

        card = "bluez_card.AA_BB_CC_DD_EE_FF"
        hfp_sinks = [
            {
                "index": 10,
                "card": 3,
                "name": "bluez_output.AA_BB_CC_DD_EE_FF.hfp",
                "mute": False,
                "properties": {"device.name": card},
            }
        ]
        hfp_sources = [
            {
                "index": 20,
                "card": 3,
                "name": "bluez_input.AA_BB_CC_DD_EE_FF.hfp",
                "mute": False,
                "properties": {"device.name": card},
            },
            # Unrelated ALSA source colliding on numeric card=3 with a different device.name.
            {
                "index": 99,
                "card": 3,
                "name": "alsa_input.usb-mic",
                "mute": False,
                "properties": {"device.name": "alsa_card.usb-mic"},
            },
        ]
        a2dp_sinks = [
            {
                "index": 11,
                "card": 3,
                "name": "bluez_output.AA_BB_CC_DD_EE_FF.a2dp",
                "mute": False,
                "properties": {"device.name": card},
            }
        ]
        a2dp_sources = [
            {
                "index": 99,
                "card": 3,
                "name": "alsa_input.usb-mic",
                "mute": False,
                "properties": {"device.name": "alsa_card.usb-mic"},
            }
        ]

        def run_profile(target, exp_sinks, exp_sources):
            return subprocess.run(
                [
                    "bash",
                    "/app/bin/audio-profile-set",
                    card,
                    target,
                    str(exp_sinks),
                    str(exp_sources),
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )

        # A. Failed microphone reads during HFP->A2DP must NOT confirm playback-only mode;
        # the microphone is still present in A2DP fixture, so script must time out, roll back
        # to headset-head-unit, restore unmuted HFP endpoints (while leaving an originally
        # muted endpoint muted), and exit non-zero.
        hfp_sinks_with_muted = [
            *hfp_sinks,
            {
                "index": 12,
                "card": 3,
                "name": "bluez_output.AA_BB_CC_DD_EE_FF.aux",
                "mute": True,
                "properties": {"device.name": card},
            },
        ]
        # Restored HFP endpoints start muted (from pre-switch mute), so rollback MUST unmute 10 and 20
        # while keeping originally-muted 12 muted.
        hfp_sinks_post_mute = [dict(ep, mute=True) for ep in hfp_sinks_with_muted]
        hfp_sources_post_mute = [
            dict(ep, mute=True) if ep["index"] == 20 else dict(ep)
            for ep in hfp_sources
        ]
        state = {
            "cards": [{"index": 3, "name": card, "active_profile": "headset-head-unit"}],
            "sinks": hfp_sinks_with_muted,
            "sources": hfp_sources,
            "fail_source_reads": "all_after_switch",
            "profiles": {
                # Simulate HFP mic still lingering even though active_profile flipped!
                "a2dp-sink": {"sinks": a2dp_sinks, "sources": hfp_sources},
                "headset-head-unit": {"sinks": hfp_sinks_post_mute, "sources": hfp_sources_post_mute},
            },
        }
        state_file.write_text(json.dumps(state))
        log_file.write_text("")
        r = run_profile("a2dp-sink", 1, 0)
        assert r.returncode != 0, "failed source reads falsely confirmed A2DP playback-only profile!"
        logs_a = [json.loads(line) for line in log_file.read_text().splitlines() if line.strip()]
        profile_calls = [c for c in logs_a if c and c[0] == "set-card-profile"]
        assert ["set-card-profile", card, "a2dp-sink"] in profile_calls, (
            f"never attempted target profile switch: {profile_calls}"
        )
        assert profile_calls[-1] == ["set-card-profile", card, "headset-head-unit"], (
            f"failed switch did not roll back to old profile: {profile_calls}"
        )
        st = json.loads(state_file.read_text())
        assert st["cards"][0]["active_profile"] == "headset-head-unit", (
            f"failed switch did not roll back to old profile: {st['cards'][0]}"
        )
        assert st["source_reads"] >= 3, f"expected confirmation retries, saw {st['source_reads']} source reads"
        hfp_sink = next(s for s in st["sinks"] if s["index"] == 10)
        hfp_muted_sink = next(s for s in st["sinks"] if s["index"] == 12)
        hfp_src = next(s for s in st["sources"] if s["index"] == 20)
        assert hfp_sink["mute"] is False and hfp_src["mute"] is False, (
            f"rollback did not restore original unmuted state: {hfp_sink}, {hfp_src}"
        )
        assert hfp_muted_sink["mute"] is True, (
            f"rollback wrongly unmuted an endpoint that started muted: {hfp_muted_sink}"
        )

        # B. Transient single failed source read resets stability streak, then genuine stability succeeds.
        # Also checks that unrelated ALSA source on card=3 with different device.name is NOT counted.
        state = {
            "cards": [{"index": 3, "name": card, "active_profile": "headset-head-unit"}],
            "sinks": hfp_sinks,
            "sources": hfp_sources,
            # Read 1 is initial read; read 2 passes, read 3 fails (must reset streak), reads 4 & 5 pass.
            "fail_source_reads": [3],
            "profiles": {
                "a2dp-sink": {"sinks": a2dp_sinks, "sources": a2dp_sources},
                "headset-head-unit": {"sinks": hfp_sinks, "sources": hfp_sources},
            },
        }
        state_file.write_text(json.dumps(state))
        log_file.write_text("")
        r = run_profile("a2dp-sink", 1, 0)
        assert r.returncode == 0, f"healthy HFP->A2DP switch failed: {r.stderr}"
        st = json.loads(state_file.read_text())
        assert st["cards"][0]["active_profile"] == "a2dp-sink"
        assert st["source_reads"] >= 5, (
            f"stability streak was not reset on failed source read 3 (only {st['source_reads']} reads)"
        )
        assert st["sinks"][0]["mute"] is False
        # Unrelated ALSA source must not have been muted.
        logs = [json.loads(line) for line in log_file.read_text().splitlines() if line.strip()]
        assert not any(
            call[:2] == ["set-source-mute", "99"] for call in logs
        ), f"unrelated ALSA source 99 was touched: {logs}"
        # Original HFP endpoints were muted before set-card-profile.
        set_profile_pos = next(i for i, c in enumerate(logs) if c[0] == "set-card-profile")
        pre_calls = logs[:set_profile_pos]
        assert ["set-sink-mute", "10", "true"] in pre_calls, f"sink 10 not muted pre-switch: {pre_calls}"
        assert ["set-source-mute", "20", "true"] in pre_calls, f"source 20 not muted pre-switch: {pre_calls}"


def main() -> None:
    check_selection_and_retry()
    check_device_actions()
    check_audio_profile_set()
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
