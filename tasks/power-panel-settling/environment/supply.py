class Supply:
    def __init__(self, clock, on_battery, device, save):
        self.clock = clock
        self.on_battery = on_battery
        self.device = device
        self.save = save
        self.listeners = set()

    def update(self, on_battery, device):
        self.on_battery = on_battery
        self.device = device
        self.notify()

    def notify(self):
        for listener in tuple(self.listeners):
            listener()
