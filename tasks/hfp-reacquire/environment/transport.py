from graph import ACTIVE, ERROR, IDLE


class Transport:
    def __init__(self, radio, device, graph):
        self.radio = radio
        self.device = device
        self.graph = graph
        self.handle = None

    def acquire(self):
        if self.handle is None:
            self.handle = self.radio.connect(self.device)
        else:
            # Second user of the same transport needs a state notification.
            self.graph.publish(self.graph.state)

    def ready(self, handle, ok):
        self.graph.publish(ACTIVE if ok else ERROR)

    def lost(self, handle):
        self.graph.publish(ERROR)

    def release(self):
        self.radio.release(self.handle)
        self.handle = None
        self.graph.publish(IDLE)
