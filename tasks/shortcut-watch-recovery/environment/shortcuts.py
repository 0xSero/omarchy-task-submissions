"""The shell's list of Hyprland global shortcuts."""

KINDS = {"menu", "panel", "panelAt", "audio", "brightness", "ipc"}


def parse(text):
    names = set()
    for line in text.splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[0] in KINDS:
            names.add(".".join(fields))
    return frozenset(names)


class ShortcutList:
    def __init__(self, desktop):
        self.desktop = desktop

    def update(self, event):
        if event == "start":
            try:
                self.desktop.watch()
            except OSError:
                pass
        try:
            names = parse(self.desktop.read())
        except (OSError, UnicodeError):
            names = frozenset()
        if names != self.desktop.active:
            self.desktop.publish(names)
