"""Project the current session service's state into the shell."""


class Bridge:
    def __init__(self, bus, publish):
        self.bus = bus
        self.publish = publish

    def owner_changed(self, owner):
        if owner is None:
            self.publish([])
            return

        def ready(rows):
            self.publish(rows)
            self.bus.listen(owner, self.publish)

        self.bus.snapshot(owner, ready)
