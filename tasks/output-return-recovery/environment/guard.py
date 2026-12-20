from outputs import Outputs


class Guard:
    def __init__(self, bridge):
        self.bridge = bridge
        self.outputs = Outputs()
        self.timer = None

    def screens(self, names):
        if self.outputs.changed(names) and names:
            if self.timer:
                self.timer.cancel()
            self.timer = self.bridge.at(self.bridge.now + 10, self.check)

    def check(self):
        self.bridge.start('probe', self.checked)

    def checked(self, status):
        if status:
            self.bridge.start('recover', lambda result: None)

    def close(self):
        if self.timer:
            self.timer.cancel()
