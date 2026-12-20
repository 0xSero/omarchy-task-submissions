from model import view


class Panel:
    def __init__(self, supply, render):
        self.supply = supply
        self.render = render
        self.frame = None
        self.opened = supply.clock.now
        supply.listeners.add(self.repaint)
        self.repaint()

    def close(self):
        self.supply.listeners.discard(self.repaint)

    def repaint(self):
        frame = self.read()
        if frame != self.frame:
            self.frame = frame
            self.render(frame)

    def read(self):
        s = self.supply
        return view(s.device, s.on_battery, s.clock.now - self.opened >= 90)

    def choose(self, profile):
        slot = 'battery' if self.read()[0] == 'discharging' else 'ac'
        self.supply.save(slot, profile)
