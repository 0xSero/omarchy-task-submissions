"""Omarchy power plugin. Cap is percent of the CPU's maximum frequency."""

TARGETS = {
    "performance": {"profile": "performance", "epp": "performance", "cap": 100},
    "balanced": {"profile": "balanced", "epp": "balance_power", "cap": 100},
    "power-saver": {"profile": "power-saver", "epp": "power", "cap": 60},
}


def tick(root, event, device):
    pref = root / (event["source"] or "ac")
    name = event["request"] or (pref.read_text() if pref.exists() else "balanced")
    if (event["temp"] or 0) >= 82:
        name = "power-saver"
    pref.write_text(name)
    live = device.read()
    for k, value in TARGETS[name].items():
        if live[k] != value and not device.write(k, value):
            return None
    device.refresh()
    return name
