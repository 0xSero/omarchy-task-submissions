"""Plan the two workspaces used by the spoken tour."""


def _group(number):
    return (number - 1) // 10


def plan(active, workspaces, layout):
    here = active["id"]
    base = 10 * _group(here)
    busy = {w["id"] for w in workspaces if w["windows"]}
    available = [n for n in range(base + 1, base + 11) if n not in busy]
    if len(available) < 2:
        return None
    home = here if here in available else available[0]
    away = available[(available.index(home) + 1) % len(available)]
    return {"home": home, "away": away, "focus": None if home == here else home - base}
