class Outputs:
    def __init__(self):
        self.previous = set()

    def changed(self, names):
        current = set(names)
        lost = bool(self.previous - current)
        self.previous = current
        return lost
