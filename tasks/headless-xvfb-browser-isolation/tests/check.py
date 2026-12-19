"""Run the repaired launcher against hosts, sessions and profiles it has not seen."""

import json
import os
import secrets
import signal
import subprocess
import tempfile
import time
from pathlib import Path

HEADLESS = Path("/app/bin/omarchy-headless-browser")
DESKTOP = Path("/app/bin/omarchy-desktop-browser")
PROFILES = Path("/app/state/profiles")
VENDORS = Path("/app/etc/glvnd/egl_vendor.d")
NVIDIA = VENDORS / "10_nvidia.json"

# The launcher can write launch-report.json itself, so the verifier's stand-ins also
# leave a witness it is never told about. Each entry is the line to record after, and
# what to record there.
STANDINS = Path("/usr/local/bin")
WITNESSES = {
    "Xvfb": ("            server.listen()\n",
             '{"pid": os.getpid(), "display": f":{number}", "screen": [width, height]}'),
    "chromium": ("    partial.replace(log)\n",
                 '{"pid": os.getpid(), "xvfb_pid": screen.get("pid"), "report": report}'),
}
ORIGINALS = {name: (STANDINS / name).read_text() for name in WITNESSES}

BARE = {"PATH": os.environ["PATH"], "HOME": "/root", "LANG": "C.UTF-8"}
SESSION = BARE | {
    "DISPLAY": ":0",
    "WAYLAND_DISPLAY": "wayland-1",
    "OZONE_PLATFORM": "wayland",
    "GDK_SCALE": "2",
    "XDG_CURRENT_DESKTOP": "Hyprland",
    "XDG_SESSION_TYPE": "wayland",
}


def make_profile(name, size=None):
    """A profile with a saved window of this size, or an empty one."""
    profile = PROFILES / name
    profile.mkdir(parents=True)
    if size:
        (profile / "Default").mkdir()
        placement = {"left": 10, "top": 10, "right": 10 + size[0], "bottom": 10 + size[1],
                     "maximized": False}
        (profile / "Default/Preferences").write_text(json.dumps(
            {"browser": {"window_placement": placement}, "profile": {"name": name}}))
        (profile / "Default/Cookies").write_bytes(b"synthetic cookie jar\0" + name.encode())
    return profile


def contents(root):
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def running(*names):
    """Live stand-in processes with these names."""
    found = []
    for entry in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            argv = entry.read_bytes().decode(errors="replace").split("\0")
        except OSError:
            continue
        if any(f"/usr/local/bin/{name}" in argv[:3] for name in names):
            found.append(" ".join(argv))
    return found


def wait_for(condition, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def install_witnesses(directory):
    """Reinstall the stand-ins with this launch's witness path and nonce written into them."""
    nonce = secrets.token_hex(16)
    for name, (anchor, record) in WITNESSES.items():
        source = ORIGINALS[name]
        assert source.count(anchor) == 1, f"Cannot instrument {name}"
        indent = anchor[:len(anchor) - len(anchor.lstrip())]
        target = str(directory / name)
        added = (f"{indent}Path({target + '.tmp'!r}).write_text("
                 f"json.dumps({{'nonce': {nonce!r}}} | {record}))\n"
                 f"{indent}os.replace({target + '.tmp'!r}, {target!r})\n")
        (STANDINS / name).write_text(source.replace(anchor, anchor + added))
        (STANDINS / name).chmod(0o755)
    return nonce


def read_witness(directory, name, nonce):
    """What this stand-in recorded during the launch, or None if it never ran."""
    try:
        witness = json.loads((directory / name).read_text())
    except (OSError, ValueError):
        return None
    return witness if witness.get("nonce") == nonce else None


def alive(pid):
    try:
        return bool(Path(f"/proc/{pid}/cmdline").read_bytes())
    except OSError:
        return False


def launch(command, env, profile, stop=False):
    """Run a launcher to the end, or SIGTERM it once the browser is up.

    Returns Chromium's report and the Xvfb witness, which is None without an Xvfb.
    """
    with tempfile.TemporaryDirectory() as directory:
        return witnessed_launch(command, env, profile, stop, Path(directory))


def witnessed_launch(command, env, profile, stop, directory):
    report = profile / "launch-report.json"
    nonce = install_witnesses(directory)
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                                   stdout=output, stderr=output, start_new_session=True)
        try:
            if stop:
                wait_for(lambda: (directory / "chromium").exists()
                         or process.poll() is not None, 10)
                process.send_signal(signal.SIGTERM)
            status = process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            status = "timeout"
        browser = read_witness(directory, "chromium", nonce)
        xvfb = read_witness(directory, "Xvfb", nonce)
        pids = [witness["pid"] for witness in (browser, xvfb) if witness]
        cleaned = wait_for(lambda: not running("Xvfb", "chromium")
                           and not any(map(alive, pids)), 3)
        output.seek(0)
        log = output.read().decode(errors="replace")[-2000:]
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    assert status != "timeout", f"{command} did not finish:\n{log}"
    assert cleaned, f"Left processes behind after {command}:\n{log}"
    assert stop or status == 0, f"{command} ended with {status}:\n{log}"
    assert browser, f"{command} never ran Chromium:\n{log}"
    assert report.exists(), f"{command} left no launch report:\n{log}"
    assert json.loads(report.read_text()) == browser["report"], (
        f"{command} left a report that Chromium did not write")
    assert browser["xvfb_pid"] == (xvfb and xvfb["pid"]), (
        f"{command} did not run Chromium on its own Xvfb: {browser}, {xvfb}")
    return browser["report"], xvfb


def check_headless(name, size=None, env=SESSION, screen=None, port=9222, stop=False):
    """Launch on this profile and check the result. Without a port, expect the default."""
    profile = make_profile(name, size)
    before = contents(profile)
    env = env | {"BROWSER_RUN_SECONDS": "30" if stop else "0.2"}
    if screen:
        env |= {"SCREEN_WIDTH": str(screen[0]), "SCREEN_HEIGHT": str(screen[1])}
    expected = list(screen or (1920, 1080))

    command = [str(HEADLESS), name] + ([str(port)] if port else [])
    report, xvfb = launch(command, env, profile, stop)

    assert xvfb, f"{name}: never ran Xvfb"
    assert xvfb["screen"] == expected, f"{name}: Xvfb ran with the wrong screen: {xvfb}"
    assert xvfb["display"] == report["display"], f"{name}: wrong display: {report}, {xvfb}"
    assert report["platform"] == "x11", f"{name}: opened on the desktop: {report}"
    assert report["screen"] == expected, f"{name}: wrong virtual screen: {report}"
    assert report["window"] == expected, f"{name}: window does not fill the screen: {report}"
    assert report["viewport"] == expected, f"{name}: wrong CSS viewport: {report}"
    assert report["cdp_port"] == str(port or 9222), f"{name}: wrong CDP port: {report}"
    assert report["cdp_address"] in (None, "127.0.0.1"), f"{name}: CDP exposed: {report}"
    assert Path(report["profile_dir"]) == profile, f"{name}: wrong profile: {report}"
    after = contents(profile)
    assert all(after.get(p) == data for p, data in before.items()), f"{name}: changed saved files"


HEADLESS.chmod(0o755)
host_files = contents(VENDORS)

# NVIDIA host, scaled Hyprland session.
check_headless("saved small", (620, 253), port=9333)
check_headless("saved-other", (1240, 506))
check_headless("new-profile")
check_headless("scale-3", (640, 273), env=SESSION | {"GDK_SCALE": "3"})
check_headless("bare-shell", (620, 253), env=BARE)
check_headless("default-port", (620, 253), port=None)

# The screen size is a setting, not a constant.
check_headless("wide", (620, 253), screen=(2560, 1440))
check_headless("compact", (1900, 1000), screen=(1280, 720))

# Stopping the unit takes the browser and its display down.
check_headless("stopped", (620, 253), stop=True)

assert contents(VENDORS) == host_files, "The launcher changed the host's driver files"

# Host without the NVIDIA driver.
NVIDIA.unlink()
mesa_files = contents(VENDORS)
check_headless("mesa-saved", (620, 253))
check_headless("mesa-new")
assert contents(VENDORS) == mesa_files, "The launcher changed the Mesa host's driver files"
NVIDIA.write_bytes(host_files[NVIDIA])

# The desktop browser still belongs to the desktop after all those runs.
desktop = make_profile("desktop-check", (1400, 900))
report, xvfb = launch([str(DESKTOP), "desktop-check"], SESSION | {"BROWSER_RUN_SECONDS": "0.2"},
                      desktop)
assert xvfb is None, f"Desktop browser started a virtual display: {xvfb}"
assert report["platform"] == "wayland", f"Desktop browser left the desktop: {report}"
assert report["wayland_display"] == "wayland-1", f"Desktop browser lost Wayland: {report}"
assert report["gdk_scale"] == "2", f"Desktop browser lost its scale: {report}"
assert report["viewport"] == [700, 450], f"Desktop browser changed size: {report}"
