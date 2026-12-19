#!/bin/bash
set -eu
cat > /app/tray.py <<'PY'
def replay(events):
    actions = []
    owner = None
    waiting = {}
    starting = set()
    live = {}

    def flush():
        for app in waiting:
            actions.append(("start", app))
            starting.add(app)
        waiting.clear()

    for kind, name, *rest in events:
        if kind == "login":
            if name not in live and name not in starting:
                waiting[name] = None
                if owner is not None:
                    flush()
        elif kind == "owner" and owner != name:
            owner = name
            for app in sorted(live):
                actions.append(("register", app, live[app], owner))
            flush()
        elif kind == "lost" and owner == name:
            owner = None
        elif kind == "live":
            waiting.pop(name, None)
            starting.discard(name)
            if live.get(name) != rest[0]:
                live[name] = rest[0]
                if owner is not None:
                    actions.append(("register", name, rest[0], owner))
        elif kind == "exit" and live.get(name) == rest[0]:
            del live[name]
    return actions
PY
