#!/bin/bash
set -eu
cat > /app/repair.py <<'PY'
import json

TARGETS = {
    "performance": {"profile": "performance", "epp": "performance", "cap": 100},
    "balanced": {"profile": "balanced", "epp": "balance_power", "cap": 100},
    "power-saver": {"profile": "power-saver", "epp": "power", "cap": 60},
}


def select(state, event):
    if state.get("boot") != event["boot"]:
        state.update(boot=event["boot"], source=None, deadline=None, dirty=False)
    source = event["source"]
    if source:
        state["source"] = source
        if event["request"]:
            state[source] = event["request"]
    temp, now = event["temp"], event["now"]
    if temp is not None:
        if temp >= 82:
            state["deadline"] = now + 120
        elif state["deadline"] is not None and now >= state["deadline"]:
            state["deadline"] = None
    if state["deadline"] is not None:
        return "power-saver"
    return state.get(state["source"], "balanced")


def tick(root, event, device):
    path = root / "policy.json"
    state = json.loads(path.read_text()) if path.exists() else {
        "ac": "performance", "battery": "balanced"
    }
    name = select(state, event)
    target = TARGETS[name]
    keys = ["profile", "epp"]
    if target["cap"] < device.read()["cap"]:
        keys.insert(0, "cap")
    else:
        keys.append("cap")
    for key in keys:
        if device.read()[key] != target[key]:
            if not device.write(key, target[key]):
                path.write_text(json.dumps(state))
                return None
            state["dirty"] = True
    if state["dirty"]:
        device.refresh()
        state["dirty"] = False
    path.write_text(json.dumps(state))
    return name
PY
