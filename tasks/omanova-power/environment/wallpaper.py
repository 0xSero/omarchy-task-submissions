from policy import rate, sleeping


class Wallpaper:
    def __init__(self, output):
        self.output = output
        self.fps = self.serial = 0
        self.asleep = False
        self.job = None

    def tick(self, options, supplies, monitors):
        self.asleep = sleeping(self.output, monitors, self.asleep)
        fps = 0 if self.asleep or options.get("paused") else rate(options, supplies)
        if fps == self.fps:
            return []
        self.fps = fps
        return [("fps", fps)] + self.refresh()

    def refresh(self):
        if self.job is not None:
            return []
        self.serial += 1
        self.job = self.serial
        return [("poll", self.job)]

    def done(self, job):
        self.job = None
        return [("paint", job)] if self.fps else []
