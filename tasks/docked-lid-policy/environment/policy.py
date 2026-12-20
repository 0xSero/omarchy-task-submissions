KEYS = {
    "HandleLidSwitch": "battery",
    "HandleLidSwitchExternalPower": "ac",
    "HandleLidSwitchDocked": "docked",
}
DEFAULTS = {"battery": "suspend", "ac": None, "docked": "ignore"}


def resolve(root):
    paths = [root / "etc/systemd/logind.conf"]
    for layer in ("usr/lib", "run", "etc"):
        directory = root / layer / "systemd/logind.conf.d"
        paths.extend(sorted(directory.glob("*.conf")))

    settings = DEFAULTS.copy()
    for path in paths:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() in KEYS and value.strip():
                settings[KEYS[name.strip()]] = value.strip()
    if settings["ac"] is None:
        settings["ac"] = settings["battery"]
    return settings


def replay(settings, samples):
    actions = []
    closed = sleeping = False
    deadline = 0
    for sample in samples:
        if sample.wake:
            sleeping = False
            deadline = sample.time + 30
        if sleeping:
            continue
        external = any(kind != "eDP" and enabled
                       for kind, connected, enabled in sample.ports)
        if sample.closed and not closed and not external:
            actions.append((sample.time, "lock"))
        closed = sample.closed
        if closed and sample.time >= deadline:
            mode = "docked" if external else "battery"
            if settings[mode] != "ignore":
                actions.append((sample.time, settings[mode]))
                sleeping = True
    return actions
