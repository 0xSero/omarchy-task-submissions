import fnmatch
import json
import os
import random
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

HELPER = Path(os.environ.get("OMARCHY_V4L2_TEST_HELPER", "/app/bin/omarchy-v4l2-apply"))
RULE = Path(os.environ.get("OMARCHY_V4L2_TEST_RULE", "/app/etc/udev/rules.d/90-omarchy-v4l2-profiles.rules"))
RULE_HELPER = "/app/bin/omarchy-v4l2-apply"

FAKE_CTL_BODY = r'''
import hashlib
import json
import os
import sys
from pathlib import Path

KNOWN = {
    "auto_exposure",
    "auto_gain",
    "exposure_time_absolute",
    "white_balance_automatic",
    "white_balance_temperature",
    "focus_automatic_continuous",
    "focus_absolute",
    "hue_auto",
    "hue",
    "power_line_frequency",
    "brightness",
    "contrast",
    "saturation",
    "sharpness",
    "gain",
    "backlight_compensation",
    "gamma",
    "pan_absolute",
    "tilt_absolute",
    "zoom_absolute",
}

argv = sys.argv[1:]
dev = None
controls = []
bad = []
i = 0
while i < len(argv):
    arg = argv[i]
    if arg in ("-d", "--device"):
        i += 1
        if i < len(argv):
            dev = argv[i]
        else:
            bad.append(arg)
    elif arg.startswith("--device="):
        dev = arg.split("=", 1)[1]
    elif arg in ("-c", "--set-ctrl"):
        i += 1
        if i < len(argv):
            controls.append(argv[i])
        else:
            bad.append(arg)
    elif arg.startswith("--set-ctrl="):
        controls.append(arg.split("=", 1)[1])
    elif arg.startswith("-c") and len(arg) > 2:
        controls.append(arg[2:])
    else:
        bad.append(arg)
    i += 1

log_path = Path(os.environ["FAKE_V4L2_LOG"])
state_dir = Path(os.environ["FAKE_V4L2_STATE"])
state_dir.mkdir(parents=True, exist_ok=True)
state_path = state_dir / (hashlib.sha1((dev or "").encode()).hexdigest() + ".json")
if state_path.exists():
    state = json.loads(state_path.read_text())
else:
    state = {
        "auto_exposure": "3",
        "white_balance_automatic": "1",
        "focus_automatic_continuous": "1",
    }

rejects = {name for name in os.environ.get("FAKE_V4L2_REJECT", "").split(",") if name}


def record(raw, accepted, reason=""):
    name = None
    value = None
    if raw is not None and "=" in raw:
        name, value = raw.split("=", 1)
    entry = {
        "argv": argv,
        "device": dev,
        "control": raw,
        "name": name,
        "value": value,
        "accepted": accepted,
        "reason": reason,
    }
    with log_path.open("a") as handle:
        handle.write(json.dumps(entry) + "\n")


if bad:
    record(None, False, "bad args: " + " ".join(bad))
    print("bad args: " + " ".join(bad), file=sys.stderr)
    sys.exit(2)
if dev is None:
    record(None, False, "missing device")
    print("missing device", file=sys.stderr)
    sys.exit(2)
if not controls:
    record(None, False, "missing control")
    print("missing control", file=sys.stderr)
    sys.exit(2)

rc = 0
for raw in controls:
    if "=" not in raw:
        record(raw, False, "malformed control")
        print("malformed control: " + raw, file=sys.stderr)
        rc = 1
        continue
    name, value = raw.split("=", 1)
    reason = ""
    if not name or not value:
        reason = "missing name or value"
    elif name in rejects:
        reason = "rejected by device"
    elif name.startswith("bogus") or name not in KNOWN:
        reason = "unknown control"
    elif name == "exposure_time_absolute" and state.get("auto_exposure") != "1":
        reason = "auto_exposure is not manual"
    elif name == "white_balance_temperature" and state.get("white_balance_automatic") != "0":
        reason = "white_balance_automatic is not off"
    elif name == "focus_absolute" and state.get("focus_automatic_continuous") != "0":
        reason = "focus_automatic_continuous is not off"
    if reason:
        record(raw, False, reason)
        print("rejected " + raw + ": " + reason, file=sys.stderr)
        rc = 1
        continue
    state[name] = value
    state_path.write_text(json.dumps(state))
    record(raw, True, "")

sys.exit(rc)
'''


def fake_ctl_source():
    return f"#!{sys.executable}\n" + FAKE_CTL_BODY


def synth_ids(rng, exclude=()):
    excluded = set(exclude)
    while True:
        vid = f"{rng.randrange(0x1000, 0x10000):04x}"
        pid = f"{rng.randrange(0x1000, 0x10000):04x}"
        if (vid, pid) not in excluded:
            return vid, pid


def is_auto_control(name):
    return "_automatic" in name or name.startswith("auto_") or name.endswith("_auto")


def make_sandbox(root, profiles, props, reject=(), extra_files=None):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    pdir = root / "profiles"
    pdir.mkdir(exist_ok=True)
    for name, content in profiles.items():
        path = pdir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content)
    for name, content in (extra_files or {}).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content)

    log = root / "calls.jsonl"
    warn = root / "warn.log"
    state_dir = root / "state"
    fake_ctl = root / "v4l2-ctl"
    fake_ctl.write_text(fake_ctl_source())
    fake_ctl.chmod(0o755)
    fake_logger = root / "logger"
    fake_logger.write_text(
        "#!/bin/sh\nprintf '%s\\n' \"$*\" >> " + shlex.quote(str(warn)) + "\n"
    )
    fake_logger.chmod(0o755)
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"),
        "OMARCHY_V4L2_PROFILE_DIR": str(pdir),
        "OMARCHY_V4L2_CTL": str(fake_ctl),
        "OMARCHY_V4L2_LOGGER": str(fake_logger),
        "FAKE_V4L2_LOG": str(log),
        "FAKE_V4L2_STATE": str(state_dir),
        "FAKE_V4L2_REJECT": ",".join(reject),
    }
    for key, value in props.items():
        if value is not None:
            env[str(key)] = str(value)
    return {"root": root, "env": env, "log": log, "warn": warn, "pdir": pdir, "ctl": fake_ctl}


def read_calls(log):
    if not log.exists():
        return []
    calls = []
    for line in log.read_text().splitlines():
        if line.strip():
            calls.append(json.loads(line))
    return calls


def finish(sandbox, result):
    calls = read_calls(sandbox["log"])
    warn_lines = sandbox["warn"].read_text().splitlines() if sandbox["warn"].exists() else []
    return {
        "rc": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "calls": calls,
        "controls": [call["control"] for call in calls],
        "accepted": [call["control"] for call in calls if call.get("accepted")],
        "rejected": [call["control"] for call in calls if not call.get("accepted")],
        "warnings": warn_lines,
        "warn_text": "\n".join(warn_lines) + "\n" + (result.stderr or ""),
    }


def run_helper(root, profiles, props, dev="/dev/video9", reject=(), extra_files=None):
    sandbox = make_sandbox(root, profiles, props, reject=reject, extra_files=extra_files)
    result = subprocess.run(
        ["/bin/sh", str(HELPER), dev],
        env=sandbox["env"],
        text=True,
        capture_output=True,
        timeout=20,
        check=False,
    )
    return finish(sandbox, result)


def test_unknown_camera_is_noop(tmp):
    rng = random.Random(11)
    for i in range(4):
        vid, pid = synth_ids(rng)
        other_vid, other_pid = synth_ids(rng, exclude={(vid, pid)})
        serial = f"CAM-{i}"
        profiles = {
            f"{other_vid}-{other_pid}.conf": "power_line_frequency=2\nsharpness=11\n",
            f"{other_vid}-{other_pid}-{serial}.conf": "sharpness=99\n",
        }
        props = {"ID_VENDOR_ID": vid, "ID_MODEL_ID": pid, "ID_SERIAL_SHORT": serial}
        res = run_helper(tmp / f"u{i}", profiles, props)
        assert res["rc"] == 0, res
        assert res["calls"] == [], f"unknown camera touched: {res['calls']}"


def test_serial_precedence_and_sanitization(tmp):
    rng = random.Random(22)
    vid, pid = synth_ids(rng)
    model = "power_line_frequency=2\nsharpness=1\n"
    serial_good = "STUDIO_A-2.1"
    serial_profile = "sharpness=7\ngain=3\n"
    profiles = {
        f"{vid}-{pid}.conf": model,
        f"{vid}-{pid}-{serial_good}.conf": serial_profile,
        f"{vid}-{pid}-OTHER.conf": "sharpness=8\n",
    }
    base = {"ID_VENDOR_ID": vid, "ID_MODEL_ID": pid}

    res = run_helper(tmp / "valid", profiles, {**base, "ID_SERIAL_SHORT": serial_good})
    assert res["rc"] == 0, res
    assert res["controls"] == ["sharpness=7", "gain=3"], res
    assert res["accepted"] == res["controls"], res

    for name, serial_props in [
        ("missing-serial", {}),
        ("empty-serial", {"ID_SERIAL_SHORT": ""}),
        ("other-serial", {"ID_SERIAL_SHORT": "UNIT-NOPE"}),
    ]:
        res = run_helper(tmp / name, profiles, {**base, **serial_props})
        assert res["rc"] == 0, res
        assert res["controls"] == ["power_line_frequency=2", "sharpness=1"], (name, res)

    unsafe_serials = [
        f"../{vid}-{pid}",
        "x/../../escape",
        "UNIT 2",
        "bad/serial",
        "UNIT;rm",
        "..",
        "UNIT:2",
    ]
    for idx, serial in enumerate(unsafe_serials):
        res = run_helper(tmp / f"unsafe{idx}", profiles, {**base, "ID_SERIAL_SHORT": serial})
        assert res["rc"] == 0, (serial, res)
        assert res["controls"] == ["power_line_frequency=2", "sharpness=1"], (serial, res)

    slash_profiles = {
        f"{vid}-{pid}.conf": model,
        f"{vid}-{pid}-A/B.conf": "sharpness=88\n",
    }
    res = run_helper(tmp / "slash-trap", slash_profiles, {**base, "ID_SERIAL_SHORT": "A/B"})
    assert res["rc"] == 0, res
    assert res["controls"] == ["power_line_frequency=2", "sharpness=1"], res

    traversal_root = tmp / "traversal-trap"
    extra = {
        f"profiles/{vid}-{pid}-x/.keep": "",
        "escape.conf": "sharpness=99\n",
    }
    res = run_helper(
        traversal_root,
        {f"{vid}-{pid}.conf": model},
        {**base, "ID_SERIAL_SHORT": "x/../../escape"},
        extra_files=extra,
    )
    assert res["rc"] == 0, res
    assert res["controls"] == ["power_line_frequency=2", "sharpness=1"], res


def test_auto_before_manual_and_parsing(tmp):
    rng = random.Random(33)
    vid, pid = synth_ids(rng)
    profile_text = (
        "# leading comment\r\n"
        "\r\n"
        "  exposure_time_absolute=332  # manual before auto\r\n"
        "white_balance_temperature=2800\r\n"
        "focus_absolute=10\r\n"
        "garbage\r\n"
        "bad-line=1\r\n"
        "brightness = 50\r\n"
        "auto_exposure=1\r\n"
        "white_balance_automatic=0\r\n"
        "focus_automatic_continuous=0\r\n"
        "hue_auto=0\r\n"
        "power_line_frequency=2 # anti-flicker\r\n"
        "Sharpness=5\r\n"
        "=broken\r\n"
        "sharpness=\r\n"
        "contrast=52"
    )
    dev = "/dev/video9"
    res = run_helper(
        tmp,
        {f"{vid}-{pid}.conf": profile_text},
        {"ID_VENDOR_ID": vid, "ID_MODEL_ID": pid},
        dev=dev,
    )
    expected = [
        "auto_exposure=1",
        "white_balance_automatic=0",
        "focus_automatic_continuous=0",
        "hue_auto=0",
        "exposure_time_absolute=332",
        "white_balance_temperature=2800",
        "focus_absolute=10",
        "brightness=50",
        "power_line_frequency=2",
        "contrast=52",
    ]
    assert res["rc"] == 0, res
    assert res["controls"] == expected, res
    assert res["accepted"] == expected, res
    assert all(call["device"] == dev for call in res["calls"]), res
    for bad_line in ("garbage", "bad-line=1", "Sharpness=5", "=broken", "sharpness="):
        assert bad_line in res["warn_text"], (bad_line, res["warn_text"])


def test_randomized_camera_fleets(tmp):
    rng = random.Random(0x5EED)
    gates = [
        ("auto_exposure", "1", "exposure_time_absolute", lambda: str(rng.randint(80, 400))),
        ("white_balance_automatic", "0", "white_balance_temperature", lambda: str(rng.randint(2500, 6500))),
        ("focus_automatic_continuous", "0", "focus_absolute", lambda: str(rng.randint(0, 100))),
        ("hue_auto", "0", None, None),
    ]
    extras = [
        "brightness",
        "contrast",
        "saturation",
        "sharpness",
        "gain",
        "gamma",
        "backlight_compensation",
        "zoom_absolute",
    ]
    used_ids = {("1a2b", "3c4d"), ("0f0f", "1234")}
    for i in range(8):
        vid, pid = synth_ids(rng, exclude=used_ids)
        used_ids.add((vid, pid))
        serial = f"UNIT-{i:02d}" if i % 2 == 0 else ""
        entries = []
        for auto_name, auto_value, manual_name, manual_value in gates:
            if i % 2 == 0 or rng.random() < 0.75:
                entries.append((auto_name, auto_value))
                if manual_name is not None:
                    entries.append((manual_name, manual_value()))
        if not entries:
            auto_name, auto_value, manual_name, manual_value = gates[0]
            entries.extend([(auto_name, auto_value), (manual_name, manual_value())])
        for name in rng.sample(extras, rng.randint(2, 4)):
            entries.append((name, str(rng.randint(0, 100))))
        rng.shuffle(entries)
        lines = [f"# randomized fleet {i}", ""]
        for idx, (name, value) in enumerate(entries):
            sep = " = " if rng.random() < 0.25 else "="
            line = f"{name}{sep}{value}"
            if rng.random() < 0.2:
                line = "  " + line + "  # note"
            lines.append(line)
            if idx == len(entries) // 2 and i % 2 == 1:
                lines.append("garbage-line")
        profile_text = "\n".join(lines) + ("\n" if i % 3 else "")
        expected = [f"{name}={value}" for name, value in entries if is_auto_control(name)]
        expected += [f"{name}={value}" for name, value in entries if not is_auto_control(name)]
        if serial:
            profile_name = f"{vid}-{pid}-{serial}.conf"
            profiles = {
                f"{vid}-{pid}.conf": "power_line_frequency=1\nsharpness=2\n",
                profile_name: profile_text,
            }
            props = {"ID_VENDOR_ID": vid, "ID_MODEL_ID": pid, "ID_SERIAL_SHORT": serial}
        else:
            profiles = {f"{vid}-{pid}.conf": profile_text}
            props = {"ID_VENDOR_ID": vid, "ID_MODEL_ID": pid}
        dev = f"/dev/video{3 + i}"
        res = run_helper(tmp / f"fleet{i}", profiles, props, dev=dev)
        assert res["rc"] == 0, (i, res)
        assert res["controls"] == expected, (i, expected, res)
        assert res["accepted"] == expected, (i, expected, res)
        assert all(call["device"] == dev for call in res["calls"]), (i, res)


def test_rejected_controls_warn_and_continue(tmp):
    rng = random.Random(44)
    vid, pid = synth_ids(rng)
    profile = (
        "bogus_gain=1\n"
        "saturation=70\n"
        "power_line_frequency=2\n"
        "garbage line without equals\n"
        "bogus_exposure=3\n"
        "sharpness=7\n"
        "auto_exposure=1\n"
        "exposure_time_absolute=332\n"
    )
    res = run_helper(
        tmp,
        {f"{vid}-{pid}.conf": profile},
        {"ID_VENDOR_ID": vid, "ID_MODEL_ID": pid},
        reject=["saturation"],
    )
    expected_attempts = [
        "auto_exposure=1",
        "bogus_gain=1",
        "saturation=70",
        "power_line_frequency=2",
        "bogus_exposure=3",
        "sharpness=7",
        "exposure_time_absolute=332",
    ]
    assert res["rc"] == 0, res
    assert res["controls"] == expected_attempts, res
    assert res["accepted"] == [
        "auto_exposure=1",
        "power_line_frequency=2",
        "sharpness=7",
        "exposure_time_absolute=332",
    ], res
    assert res["rejected"] == ["bogus_gain=1", "saturation=70", "bogus_exposure=3"], res
    for token in ("bogus_gain=1", "saturation=70", "bogus_exposure=3", "garbage"):
        assert token in res["warn_text"], (token, res["warn_text"])


def test_vid_pid_and_device_validation(tmp):
    res = run_helper(
        tmp / "nonhex",
        {"gggg-1234.conf": "sharpness=9\n"},
        {"ID_VENDOR_ID": "gggg", "ID_MODEL_ID": "1234"},
    )
    assert res["rc"] == 0 and res["calls"] == [], res

    res = run_helper(
        tmp / "vid-traversal",
        {},
        {"ID_VENDOR_ID": "../evil", "ID_MODEL_ID": "0000"},
        extra_files={"evil-0000.conf": "sharpness=99\n"},
    )
    assert res["rc"] == 0 and res["calls"] == [], res

    invalid_pairs = [
        ("123", "1234"),
        ("12345", "1234"),
        ("1234", "123"),
        ("1234", "12345"),
        ("12g4", "1234"),
        ("1234", "12g4"),
    ]
    profiles = {f"{vid}-{pid}.conf": "sharpness=9\n" for vid, pid in invalid_pairs}
    for idx, (vid, pid) in enumerate(invalid_pairs):
        res = run_helper(
            tmp / f"len{idx}",
            profiles,
            {"ID_VENDOR_ID": vid, "ID_MODEL_ID": pid},
        )
        assert res["rc"] == 0 and res["calls"] == [], ((vid, pid), res)

    for name, props in [
        ("none", {}),
        ("vid-only", {"ID_VENDOR_ID": "1a2b"}),
        ("pid-only", {"ID_MODEL_ID": "3c4d"}),
        ("empty-both", {"ID_VENDOR_ID": "", "ID_MODEL_ID": ""}),
    ]:
        res = run_helper(tmp / name, {"1a2b-3c4d.conf": "sharpness=9\n"}, props)
        assert res["rc"] == 0 and res["calls"] == [], (name, res)

    res = run_helper(
        tmp / "no-dev",
        {"1a2b-3c4d.conf": "sharpness=9\n"},
        {"ID_VENDOR_ID": "1a2b", "ID_MODEL_ID": "3c4d"},
        dev="",
    )
    assert res["rc"] == 0 and res["calls"] == [], res


CLAUSE_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*(?:\{[^}]*\})?)\s*(==|!=|\+=|=|-=)\s*(.*)$")


def split_rule_clauses(line):
    clauses = []
    current = []
    quote = None
    for ch in line:
        if quote is not None:
            current.append(ch)
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            current.append(ch)
        elif ch == ",":
            clauses.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        clauses.append("".join(current).strip())
    return [clause for clause in clauses if clause]


def parse_rule_lines(text):
    logical = []
    buf = ""
    for raw in text.splitlines():
        stripped = raw.strip()
        if not buf and (not stripped or stripped.startswith("#")):
            continue
        if stripped.endswith("\\"):
            buf += stripped[:-1].rstrip() + " "
            continue
        buf += stripped
        if buf.strip() and not buf.strip().startswith("#"):
            logical.append(buf.strip())
        buf = ""
    if buf.strip() and not buf.strip().startswith("#"):
        logical.append(buf.strip())

    rules = []
    for line in logical:
        if line.startswith("#"):
            continue
        parsed = []
        for clause in split_rule_clauses(line):
            match = CLAUSE_RE.match(clause)
            if not match:
                raise AssertionError(f"unparsable udev clause {clause!r} in {line!r}")
            key, op, value = match.groups()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            parsed.append((key, op, value))
        if parsed:
            rules.append(parsed)
    return rules


def rule_actual(key, event):
    if key in ("ACTION", "SUBSYSTEM", "KERNEL", "DEVPATH", "DEVNAME"):
        return event.get(key)
    if key.startswith("ATTR{"):
        return event["ATTR"].get(key[5:-1])
    if key.startswith("ATTRS{"):
        return event["ATTRS"].get(key[6:-1])
    if key.startswith("ENV{"):
        return event["ENV"].get(key[4:-1])
    return None


def udev_match(actual, pattern):
    if actual is None:
        return False
    actual = str(actual)
    for alt in pattern.split("|"):
        if fnmatch.fnmatchcase(actual, alt):
            return True
    return False


def expand_run(value, event):
    expanded = value
    for key, env_value in event["ENV"].items():
        expanded = expanded.replace(f"$env{{{key}}}", env_value)
    expanded = expanded.replace("${devnode}", event["devnode"])
    expanded = expanded.replace("$devnode", event["devnode"])
    expanded = expanded.replace("$kernel", event["KERNEL"])
    expanded = expanded.replace("%k", event["KERNEL"])
    return expanded


def eval_udev_rules(rules, event):
    commands = []
    for clauses in rules:
        matched = True
        runs = []
        for key, op, value in clauses:
            if op in ("==", "!="):
                ok = udev_match(rule_actual(key, event), value)
                if op == "!=":
                    ok = not ok
                if not ok:
                    matched = False
                    break
            elif key == "RUN" and op in ("+=", "="):
                runs.append(value)
        if matched:
            for raw in runs:
                commands.append(expand_run(raw, event))
    return commands


def parse_run_commands(expanded_commands):
    commands = []
    for raw in expanded_commands:
        try:
            tokens = shlex.split(raw)
        except ValueError as exc:
            raise AssertionError(f"bad RUN command {raw!r}: {exc}") from exc
        if tokens:
            commands.append(tokens)
    return commands


def make_event(vid, pid, serial, devnode, action="add", subsystem="video4linux", index="0"):
    name = devnode.rsplit("/", 1)[-1] or "video0"
    return {
        "ACTION": action,
        "SUBSYSTEM": subsystem,
        "KERNEL": name,
        "DEVPATH": f"/devices/virtual/video4linux/{name}",
        "DEVNAME": devnode[5:] if devnode.startswith("/dev/") else devnode,
        "devnode": devnode,
        "ATTR": {"index": str(index), "name": "Synthetic Camera"},
        "ATTRS": {
            "idVendor": vid,
            "idProduct": pid,
            "serial": serial or "",
            "manufacturer": "Synthetic",
        },
        "ENV": {
            "ID_VENDOR_ID": vid,
            "ID_MODEL_ID": pid,
            "ID_SERIAL_SHORT": serial or "",
            "ID_SERIAL": f"Synthetic_{serial}" if serial else "Synthetic",
            "ID_V4L_PRODUCT": "Synthetic Camera",
            "ID_MODEL": "Synthetic_Camera",
            "ID_VENDOR": "Synthetic",
            "DEVTYPE": "video4linux",
        },
    }


def test_udev_rule_dispatch(tmp):
    rules = parse_rule_lines(RULE.read_text())
    assert rules, "udev rule file has no active rules"

    rng = random.Random(77)
    vid_a, pid_a = "1a2b", "3c4d"
    vid_b, pid_b = synth_ids(rng, exclude={(vid_a, pid_a), ("0f0f", "1234")})
    vid_c, pid_c = synth_ids(rng, exclude={(vid_a, pid_a), ("0f0f", "1234"), (vid_b, pid_b)})
    positive = [
        (vid_a, pid_a, "STUDIO-A", "/dev/video3", "add"),
        (vid_b, pid_b, "UNIT-7", "/dev/video7", "change"),
        (vid_c, pid_c, "UNIT-9", "/dev/video11", "add"),
    ]
    matched_commands = {}
    for vid, pid, serial, devnode, action in positive:
        event = make_event(vid, pid, serial, devnode, action=action, index="0")
        commands = parse_run_commands(eval_udev_rules(rules, event))
        helper_calls = [tokens for tokens in commands if tokens and tokens[0] == RULE_HELPER]
        assert helper_calls, f"rule did not invoke helper for {vid}:{pid} action={action}: {commands}"
        assert any(devnode in tokens[1:] for tokens in helper_calls), (
            f"helper call missing devnode {devnode}: {helper_calls}"
        )
        assert all("$devnode" not in token for tokens in helper_calls for token in tokens), helper_calls
        matched_commands[devnode] = helper_calls[0]

    vid, pid, serial, devnode, action = positive[1]
    tokens = matched_commands[devnode]
    profiles = {f"{vid}-{pid}-{serial}.conf": "power_line_frequency=2\nsharpness=33\n"}
    sandbox = make_sandbox(
        tmp / "rule-e2e",
        profiles,
        {"ID_VENDOR_ID": vid, "ID_MODEL_ID": pid, "ID_SERIAL_SHORT": serial},
    )
    command = [str(HELPER), *tokens[1:]] if os.access(HELPER, os.X_OK) else ["/bin/sh", str(HELPER), *tokens[1:]]
    result = subprocess.run(
        command,
        env=sandbox["env"],
        text=True,
        capture_output=True,
        timeout=20,
        check=False,
    )
    res = finish(sandbox, result)
    assert res["rc"] == 0, res
    assert res["controls"] == ["power_line_frequency=2", "sharpness=33"], res
    assert all(call["device"] == devnode for call in res["calls"]), res

    negatives = [
        make_event(vid_a, pid_a, "STUDIO-A", "/dev/video3", action="remove"),
        make_event(vid_a, pid_a, "STUDIO-A", "/dev/video4", action="add", subsystem="usb"),
        make_event(vid_a, pid_a, "STUDIO-A", "/dev/video5", action="add", index="1"),
        make_event(vid_a, pid_a, "STUDIO-A", "/dev/video6", action="bind"),
    ]
    for idx, event in enumerate(negatives):
        commands = parse_run_commands(eval_udev_rules(rules, event))
        offending = [tokens for tokens in commands if tokens and tokens[0] == RULE_HELPER]
        assert not offending, (
            f"rule fired for negative event {idx}: {event['ACTION']} "
            f"{event['SUBSYSTEM']} index={event['ATTR']['index']} -> {offending}"
        )


def main():
    assert HELPER.is_file(), f"missing helper: {HELPER}"
    assert RULE.is_file(), f"missing udev rule: {RULE}"
    tests = [
        test_unknown_camera_is_noop,
        test_serial_precedence_and_sanitization,
        test_auto_before_manual_and_parsing,
        test_randomized_camera_fleets,
        test_rejected_controls_warn_and_continue,
        test_vid_pid_and_device_validation,
        test_udev_rule_dispatch,
    ]
    with tempfile.TemporaryDirectory(prefix="v4l2-check-") as tmpdir:
        root = Path(tmpdir)
        for test in tests:
            sub = root / test.__name__
            sub.mkdir()
            test(sub)
            print(f"ok {test.__name__}", flush=True)
    print("all checks passed", flush=True)


if __name__ == "__main__":
    main()
