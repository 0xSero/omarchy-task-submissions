#!/bin/bash
set -eu
cat > "${1:-/app}/recover.py" <<'END'
def valid(row):
    return (isinstance(row, dict) and isinstance(row.get("name"), str)
            and bool(row["name"]) and isinstance(row.get("disabled"), bool)
            and all(type(row.get(k)) is int and row[k] >= 0 for k in ("width", "height")))


def usable(row):
    return not row["disabled"] and row["width"] > 0 and row["height"] > 0


class Recovery:
    def __init__(self, desktop):
        self.desktop = desktop
        self.previous = None

    def tick(self):
        previous, self.previous = self.previous, None
        desktop = self.desktop
        if not desktop.disabled or desktop.lid_open is not True:
            return False
        try:
            rows = desktop.monitors()
            if desktop.external_connected() is not False:
                return False
        except OSError:
            return False
        if not isinstance(rows, list) or not all(map(valid, rows)):
            return False
        panels = []
        for row in rows:
            if row["name"].startswith(("eDP-", "LVDS-", "DSI-")):
                panels.append(row)
            elif row["name"] != "FALLBACK" and usable(row):
                return False
        if len(panels) != 1:
            return False
        panel = panels[0]
        self.previous = panel["name"]
        if previous != self.previous:
            return False
        try:
            if not usable(panel) and not desktop.enable(self.previous):
                return False
        except OSError:
            return False
        desktop.clear()
        self.previous = None
        return True
END
