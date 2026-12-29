"""Omarchy shortcut adapter. The queue serializes each ticket as JSON."""
from folder import candidates


def capture(frame, request):
    # Resolve the folder later, in case a mount disappears during startup.
    return request.copy()


def dispatch(ticket, now):
    paths = candidates(now, ticket.get("pid", now["focus"]))
    if ticket.get("dir"):
        paths.insert(0, ticket["dir"])
    folder = next((p for p in paths if p in now["directories"]), now["home"])
    if ticket["kind"] == "files":
        return ["omarchy-launch-app", "--", "folio", folder]
    return ["xdg-terminal-exec", "--dir=" + folder, *ticket.get("args", [])]
