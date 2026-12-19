"""Deterministic stand-ins for the native SCO backend and PipeWire graph."""
IDLE, ACTIVE, ERROR = 0, 2, -1


class Radio:
    def __init__(self):
        self.events = []
        self.handles = {}
        self.serial = 0

    def connect(self, device):
        self.serial += 1
        handle = self.serial
        self.handles[handle] = device
        self.events.append(("connect", device, handle))
        return handle

    def release(self, handle):
        device = self.handles.pop(handle)
        self.events.append(("release", device, handle))


class Node:
    def __init__(self, graph, role):
        self.graph = graph
        self.role = role
        self.state = "waiting"

    def notify(self, state):
        assert self in self.graph.attached
        if self.state == "error":
            return  # links already failed
        if state == ERROR or (state == IDLE and self.state == "running"):
            self.state = "error"
            self.graph.events.append(("fault", self.role))
            if state == IDLE:
                # An unexpected loss of an active stream feeds back to the transport.
                self.graph.publish(ERROR)
        elif state == ACTIVE:
            self.state = "running"

    def stop(self):
        self.state = "stopped"
        self.graph.attached.remove(self)
        self.graph.events.append(("stop", self.role))


class Graph:
    def __init__(self):
        self.profile = "a2dp"
        self.state = IDLE
        self.attached = set()
        self.events = []

    def select(self, profile):
        self.profile = profile
        self.events.append(("profile", profile))

    def attach(self, role):
        node = Node(self, role)
        self.attached.add(node)
        self.events.append(("attach", role))
        return node

    def publish(self, state):
        self.state = state
        self.events.append(("state", state))
        for node in sorted(self.attached, key=lambda n: n.role):
            node.notify(state)
