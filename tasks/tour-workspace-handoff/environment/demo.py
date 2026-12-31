"""Run with python demo.py, no compositor required."""
from route import plan
from coach import Lesson

layout = "0\teDP-1\tInternal\n2\tDP-3\tProjector\n"
console = {"name": "special:qconsole"}
desks = [
    {**console, "windows": 1},
    {"id": 21, "name": "21", "windows": 2},
]
route = plan({"name": "notes", "monitor": "DP-3"}, desks, layout)
print("route", route)
log = []
room = {"id": 22, "name": "22"}
clients = [
    {"workspace": console, "address": "0xa"},
    {"workspace": room, "address": "0xb"},
]
lesson = Lesson(route, room, clients, log)
for batch in [
    ["closewindow>>a"],
    ["closewindow>>b", "movewindowv2>>c,23,23"],
    ["movewindowv2>>c,special:minimized,special:minimized"],
    ["movewindowv2>>d,13,13"],
    ["workspacev2>>notes,notes", "workspacev2>>12,12"],
]:
    log.extend(batch)
    print(lesson.poll(log))
