"""Look up the active folder in the desktop snapshot supplied by the shell."""


def candidates(frame, pid):
    window = frame["windows"].get(pid)
    if not window:
        return []
    if window["app"] == "folio":
        return [window["cwd"]]
    if window["app"] != "terminal":
        return []

    # Ask for the pane in this session, falling back to the outer shell.
    for client in frame["clients"]:
        if client["tty"] == window["tty"]:
            for pane in frame["panes"]:
                if pane["session"] == client["session"] and pane["pane_active"]:
                    return [pane["path"], window["cwd"]]
    return [window["cwd"]]
