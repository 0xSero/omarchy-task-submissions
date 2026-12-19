"""One synthetic Bluetooth connection. Each new call gets a new SCO handle."""
from graph import Graph, Radio
from headset import Headset

radio = Radio()
graph = Graph()
headset = Headset(radio, "headset-A", graph)
for roles in [("mic", "speaker"), ("speaker", "mic"), ("mic", "speaker")]:
    start = len(graph.events)
    a, b = (headset.acquire(role) for role in roles)
    headset.transport.ready(headset.transport.handle, True)
    print("SCO ready:", graph.state, "nodes:", a.state, b.state)
    headset.restore_music()
    print("events:", graph.events[start:])
