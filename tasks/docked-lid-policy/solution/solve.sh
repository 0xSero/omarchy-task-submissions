#!/bin/bash
set -eu
cat > /app/policy.py <<'PY'
KEYS = {
    "HandleLidSwitch": "battery",
    "HandleLidSwitchExternalPower": "ac",
    "HandleLidSwitchDocked": "docked",
}
DEFAULTS = {"battery": "suspend", "ac": None, "docked": "ignore"}


def _apply(path, settings):
    login = False
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("["):
            login = line == "[Login]"
            continue
        name, sep, value = line.partition("=")
        key = KEYS.get(name.strip())
        if login and sep and key:
            value = value.strip()
            if not value:
                settings[key] = DEFAULTS[key]
            elif value in ("ignore", "hibernate", "suspend"):
                settings[key] = value


def resolve(root):
    settings = DEFAULTS.copy()
    main = root / "etc/systemd/logind.conf"
    if main.is_file():
        _apply(main, settings)
    files = {}
    for layer in ("usr/lib", "run", "etc"):
        directory = root / layer / "systemd/logind.conf.d"
        for path in directory.glob("*.conf"):
            if path.is_file():
                files[path.name] = path
    for name in sorted(files):
        _apply(files[name], settings)
    if settings["ac"] is None:
        settings["ac"] = settings["battery"]
    return settings


def replay(settings, samples):
    actions = []
    closed = sleeping = False
    deadline = None
    for sample in samples:
        if sample.wake:
            sleeping = False
            deadline = sample.time + 30
            closed = sample.closed
        if sleeping:
            continue

        attached = docked = False
        for kind, connected, enabled in sample.ports:
            if kind in ("DP", "HDMI") and connected:
                attached = True
                if enabled:
                    docked = True
                    break
        if sample.closed and not closed and not attached:
            actions.append((sample.time, "lock"))
        closed = sample.closed
        if not closed or (deadline is not None and sample.time < deadline):
            continue

        mode = "docked" if docked else ("ac" if sample.ac else "battery")
        if settings[mode] != "ignore":
            actions.append((sample.time, settings[mode]))
            sleeping = True
    return actions
PY
cat > /app/upgrade.py <<'PY'
from policy import resolve


PACKAGE = "usr/lib/systemd/logind.conf.d/30-lid-power.conf"


def stage(root):
    target = root / PACKAGE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("[Login]\nHandleLidSwitchExternalPower=ignore\n", encoding="utf-8")


def migrate(root, manager):
    if not (root / PACKAGE).is_file():
        return 75
    wanted = resolve(root)
    if manager.read() != wanted:
        if not manager.reload() or manager.read() != wanted:
            manager.request_reboot("lid-policy")
    return 0
PY
