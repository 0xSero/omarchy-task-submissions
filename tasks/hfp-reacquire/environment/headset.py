from transport import Transport


class Headset:
    def __init__(self, radio, device, graph):
        self.graph = graph
        self.transport = Transport(radio, device, graph)
        self.nodes = {}

    def acquire(self, role):
        if role not in self.nodes:
            if not self.nodes:
                self.graph.select("hfp")
            self.nodes[role] = self.graph.attach(role)
            self.transport.acquire()
        return self.nodes[role]

    def drop(self, role):
        if role not in self.nodes:
            return
        if len(self.nodes) == 1:
            self.transport.release()
            self.graph.select("a2dp")
        self.nodes.pop(role).stop()

    def restore_music(self):
        if self.nodes:
            self.transport.release()
            for node in self.nodes.values():
                node.stop()
            self.nodes.clear()
            self.graph.select("a2dp")
