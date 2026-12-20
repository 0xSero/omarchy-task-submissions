class Queue:
    def __init__(self, items=()):
        self.items = list(items)
        self.order = list(range(len(self.items)))
        self.pos = 0
        self.repeat = "off"

    def current(self):
        if not self.items or not self.order:
            return None
        return self.items[self.order[self.pos]]

    def advance_auto(self):
        if not self.items or not self.order:
            return ("stop", None)
        if self.repeat == "one":
            return ("replay", self.items[self.order[self.pos]])
        if self.pos + 1 < len(self.order):
            self.pos += 1
            return ("play", self.items[self.order[self.pos]])
        if self.repeat == "all":
            self.pos = 0
            return ("play", self.items[self.order[self.pos]])
        return ("stop", None)
