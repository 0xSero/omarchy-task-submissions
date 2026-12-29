#!/bin/bash
set -eu
cat > /app/folder.py <<'FOLDER_PY'
"""Resolve the folder candidates while the shortcut still owns focus."""


def active_pane(frame, window):
    clients = [c for c in frame["clients"]
               if c["tty"] == window["tty"] and c["pid"] == window["foreground"]]
    if len(clients) != 1:
        return None
    client = clients[0]
    selected = [
        p for p in frame["panes"]
        if p["socket"] == client["socket"] and p["session"] == client["session"]
        and p["window_active"] and p["pane_active"]
    ]
    # A dead selection and a live one still indicate an inconsistent sample.
    if len(selected) == 1 and not selected[0]["dead"]:
        return selected[0]["path"]
    return None


def candidates(frame, pid):
    window = frame["windows"].get(pid)
    if not window:
        return []
    if window["app"] == "folio":
        return [window["cwd"]]
    if window["app"] == "terminal":
        return [active_pane(frame, window), window["cwd"]]
    return []
FOLDER_PY
cat > /app/ticket.py <<'TICKET_PY'
"""Store paths at keypress. At dispatch only their availability can change."""
from folder import candidates


def capture(frame, request):
    pid = request.get("pid", frame["focus"])
    paths = [request.get("dir"), *candidates(frame, pid)]
    return {
        "kind": request["kind"],
        "args": list(request.get("args", [])),
        "paths": [p for p in paths if p and p.startswith("/") and p in frame["directories"]],
    }


def dispatch(ticket, now):
    folder = next((p for p in ticket["paths"] if p in now["directories"]), now["home"])
    if ticket["kind"] == "files":
        return ["omarchy-launch-app", "--", "folio", folder]
    return ["xdg-terminal-exec", "--dir=" + folder, *ticket["args"]]
TICKET_PY
