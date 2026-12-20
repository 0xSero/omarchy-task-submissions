class Player:
    def __init__(self):
        self.stop()

    def stop(self):
        self.job = None
        self.buffer = None
        self.ready = False

    def start(self, job):
        self.stop()
        self.job = job

    def notify(self, event, job, *data):
        if self.job is None:
            return
        if event == "started":
            self.ready = True
            return bytes(4)
        if event == "decoded":
            serial, self.buffer = data
        elif event == "presented":
            self.ready = True
            return self.buffer
        elif event in ("timeout", "error"):
            self.stop()
