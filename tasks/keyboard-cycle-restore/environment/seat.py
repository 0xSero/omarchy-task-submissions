"""Headless keyboard services for a disposable Omarchy desktop.

Try 'python seat.py' in /app. The simulator never reads the real user's profile.
"""

from pathlib import Path
from tempfile import TemporaryDirectory


def shortcut_capable(token):
    """The catalog used in this exercise. The variant is part of the key."""
    return token not in {"ru", "ua", "gr", "jp", "us:rus", "us:chr", "rs", "rs:latinunicode"}


def fields(text):
    return dict(line.split("=", 1) for line in (text or "").splitlines()
                if "=" in line and not line.startswith("#"))


class Seat:
    """Read the live map, the keyboard group and individual keyboard indices.

    A reload updates following devices but keeps any numeric index still in
    range. Private maps do not follow. A reject injection affects one call.
    """

    def __init__(self, directory, devices, group, reject=None):
        self.path = Path(directory) / "keyboard-layouts"
        self._devices = [dict(row) for row in devices]
        self._group = group
        self._reject = reject
        self.events = []
        self._load()

    def read(self):
        return self.path.read_text() if self.path.exists() else None

    def write(self, text):
        self.events.append(("write", text))
        if text is None:
            self.path.unlink(missing_ok=True)
        else:
            temp = self.path.with_suffix(".new")
            temp.write_text(text)
            temp.replace(self.path)

    def _load(self):
        config = fields(self.read())
        layout = config.get("XKBLAYOUT", "us")
        variant = config.get("XKBVARIANT", "").rstrip(",")
        self._live = (layout, variant)
        for row in self._devices:
            if row.get("private"):
                continue
            row.update(layout=layout, variant=variant)
            if (row["active_layout_index"] or 0) >= len(layout.split(",")):
                row["active_layout_index"] = 0

    def live(self):
        return self._live

    def reload(self):
        self.events.append(("reload",))
        if self._reject == "map":
            self._reject = None
            return
        self._load()

    def group(self):
        return self._group

    def set_group(self, token):
        self.events.append(("group", token))
        if self._reject == "group":
            self._reject = None
            # A group write can silently retain only the base keyboard.
            self._group = token.split(":")[0] if ":" in token else "us:colemak"
            return
        self._group = token

    def devices(self):
        return [{k: v for k, v in row.items() if k != "private"} for row in self._devices]

    def switch(self, name, index):
        self.events.append(("switch", name, index))
        row, = [r for r in self._devices if r["name"] == name]
        if row["active_layout_index"] is None or not 0 <= index < len(row["layout"].split(",")):
            raise ValueError("Unusable keyboard group")
        row["active_layout_index"] = index


if __name__ == "__main__":
    from bridge import picker, save

    with TemporaryDirectory() as home:
        Path(home, "keyboard-layouts").write_text("XKBLAYOUT=us,ru,pt\nXKBVARIANT=,,\n")
        desktop = Seat(home, [{"name": "built-in", "active_layout_index": 0}], "us")
        print("Picker before:", picker(desktop))
        save(desktop, ["ru", "pt"])
        print("Picker after removing US:", picker(desktop))
        print("Saved file:\n" + desktop.read())
        print("Fcitx group:", desktop.group())
        print("Keyboards:", desktop.devices())
