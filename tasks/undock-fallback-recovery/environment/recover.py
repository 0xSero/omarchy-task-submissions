class Recovery:
    def __init__(self, desktop):
        self.desktop = desktop

    def tick(self):
        if not self.desktop.disabled:
            return False
        for row in self.desktop.monitors():
            if row["name"] != "eDP-1" and not row["disabled"]:
                return False
        self.desktop.clear()
        self.desktop.enable("eDP-1")
        return True
