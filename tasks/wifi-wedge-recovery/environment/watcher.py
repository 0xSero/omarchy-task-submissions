from evidence import suspects


class Watcher:
    def __init__(self, reload, notify):
        self.reload = reload
        self.notify = notify
        self.streak = 0
        self.last = 0

    def poll(self, now, radio, status, devices):
        names = suspects(radio, status, devices)
        self.streak = self.streak + 1 if names else 0
        if self.streak >= 2 and now - self.last >= 120:
            for name in names:
                if not self.reload(name):
                    self.notify(devices[name].phy, 'reloaded')
                    self.last = now
