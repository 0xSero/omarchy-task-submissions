"""Activity plugin. The collector appends to this table across logins."""

SCHEMA = """
CREATE TABLE events(seq INTEGER PRIMARY KEY, session TEXT, us INTEGER, line TEXT)
"""


def report(db, session, start, stop):
    windows = {}
    changes = []
    for us, line in db.execute(
        "SELECT us,line FROM events WHERE session=? AND us>=? AND us<? ORDER BY us",
        (session, start, stop),
    ):
        kind, data = line.split(">>", 1)
        if kind == "openwindow":
            addr, ws, app, title = data.split(",", 3)
            windows[addr] = (app, ws)
        elif kind == "activewindow":
            app = data.split(",")[0]
            changes.append((us, app, "?"))
        elif kind == "activewindowv2":
            changes.append((us, *windows.get(data, ("?", "?"))))
    return [(t, changes[i + 1][0] if i + 1 < len(changes) else stop, app, ws)
            for i, (t, app, ws) in enumerate(changes)]
