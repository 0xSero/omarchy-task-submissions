#!/bin/bash
set -eu
cat > /app/repair.py <<'PY'
"""Report complete logical changes before clipping to the chart viewport."""


def transitions(db, session):
    windows = {}
    pending = None
    rows = db.execute(
        "SELECT us,line FROM events WHERE session=? ORDER BY us,seq", (session,)
    )
    for us, line in rows:
        kind, data = line.split(">>", 1)
        if kind == "openwindow":
            addr, ws, app, title = data.split(",", 3)
            windows[addr] = (app, title, ws)
        elif kind == "movewindow":
            addr, ws = data.split(",", 1)
            if addr in windows:
                windows[addr] = (*windows[addr][:2], ws)
        elif kind == "closewindow":
            windows.pop(data, None)
        elif kind in ("activewindow", "activewindowv2"):
            snapshot = windows
            fallback = "?"
            if pending:
                t, label, old = pending
                pending = None
                if kind == "activewindowv2" and us - t <= 2000:
                    us, snapshot = t, old
                    fallback = label[0] or "?"
                else:
                    yield text_change(t, label, old)
            if kind == "activewindow":
                pending = us, data.split(",", 1), windows.copy()
            elif data:
                app, _, ws = snapshot.get(data, (fallback, "", "?"))
                yield us, app or "?", ws
            else:
                yield us, None, None
    if pending:
        yield text_change(*pending)


def text_change(us, label, windows):
    if label == ["", ""]:
        return us, None, None
    matches = [w for a, title, w in windows.values() if [a, title] == label]
    return us, label[0] or "?", matches[0] if len(matches) == 1 else "?"


def report(db, session, start, stop):
    spans = []
    previous = None
    for us, app, ws in transitions(db, session):
        if previous:
            begin, name, desk = previous
            end = min(us, stop)
            if begin < end:
                spans.append((begin, end, name, desk))
        previous = (max(start, us), app, ws) if app else None
    if previous and previous[0] < stop:
        spans.append((previous[0], stop, *previous[1:]))
    return spans
PY
