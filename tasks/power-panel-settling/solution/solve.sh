#!/bin/bash
set -eu
cat > /app/panel.py <<'PY'
from model import view


class Panel:
    def __init__(self, supply, render):
        self.supply = supply
        self.render = render
        self.frame = None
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
        draining = s.on_battery or (
            s.device is not None and s.device['state'] == 'discharging' and s.settled(30)
        )
        return view(s.device, draining, s.settled(90))

    def choose(self, profile):
        self.supply.save('battery' if self.supply.on_battery else 'ac', profile)
PY

cat > /app/supply.py <<'PY'
class Supply:
    def __init__(self, clock, on_battery, device, save):
        self.clock = clock
        self.on_battery = on_battery
        self.device = device
        self.save = save
        self.listeners = set()
        self.plugged_at = None
        self.alarms = []

    def update(self, on_battery, device):
        if on_battery != self.on_battery:
            for alarm in self.alarms:
                alarm.cancel()
            self.alarms.clear()
            self.plugged_at = None if on_battery else self.clock.now
            if not on_battery:
                for delay in (30, 90):
                    self.alarms.append(self.clock.call_at(self.plugged_at + delay, self.notify))
        self.on_battery = on_battery
        self.device = device
        self.notify()

    def settled(self, seconds):
        return self.plugged_at is None or self.clock.now - self.plugged_at >= seconds

    def notify(self):
        for listener in tuple(self.listeners):
            listener()
PY
