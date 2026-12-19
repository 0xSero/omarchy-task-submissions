import configparser
import json
import subprocess
import sys


def unit(kind):
    doc = configparser.ConfigParser(interpolation=None)
    doc.optionxform = str
    with open("/app/recovery." + kind) as f:
        doc.read_file(f)
    assert doc["Unit"]["PartOf"] == "graphical-session.target"
    for key in ("BindsTo", "Requires", "Wants", "After", "Requisite", "Slice"):
        for section in doc.values():
            assert ".scope" not in section.get(key, "")
    return doc


timer = unit("timer")
assert timer["Install"]["WantedBy"] == "graphical-session.target"
schedule = timer["Timer"]
assert schedule["OnActiveSec"] == schedule["OnUnitInactiveSec"] == "15s"
assert schedule.get("Unit", "recovery.service") == "recovery.service"
assert not ({"OnBootSec","OnUnitActiveSec","OnCalendar","OnStartupSec"} & set(schedule))
service = unit("service")
assert service["Unit"]["After"] == service["Unit"]["Requisite"] == "graphical-session.target"
assert service["Service"]["Type"] == "oneshot"
assert service["Service"]["ExecStart"] == "/usr/bin/python3 /app/recover.py"

path = "/usr/lib/paseo/packages/desktop"
gui = dict(uid=1201, state="S", exe="/usr/lib/electron44/electron",
           args=["--ozone-platform=wayland", path], name="electron")
worker = dict(gui, exe="/usr/bin/node", args=[], name="Paseo Daemon")
empty = dict(uid=1201, active=True, env={"WAYLAND_DISPLAY":"wayland-2"},
             processes=[], health=False, service=False)
running = dict(empty, processes=[gui])
healthy = dict(running, health=True)
exiting = dict(empty, active=False)
short, long = "wait 5", "wait 20"
window, fallback = "launch desktop", "launch daemon"


def check(states, *actions):
    data = "".join(json.dumps(s) + chr(10) for s in states)
    result = subprocess.run([sys.executable, "/app/recover.py"], input=data,
                            capture_output=True, text=True, check=True, timeout=3)
    assert result.stdout.splitlines() == list(actions), (states, result.stdout, actions)


check([])
check([healthy])
check([empty], short)
check([running, empty], long, fallback)
check([empty, empty, empty], short, window, long, fallback)
check([empty, healthy], short)
check([dict(empty, health=True), running, running], short, long, fallback)
check([empty, dict(empty, service=True)], short, window)
for stop in (exiting, dict(empty, env={"DISPLAY":""})):
    check([stop])
    check([empty, stop], short)
    check([empty, empty, stop], short, window, long)
for evidence in (dict(service=True), dict(health=True), dict(processes=[gui,worker]),
                 dict(processes=[gui,dict(worker, name="Paseo Supervisor")])):
    check([dict(running, **evidence)])
    check([running, dict(running, **evidence)], long)
    check([empty, empty, dict(running, **evidence)], short, window, long)
for stale in (dict(gui, uid=1001), dict(gui, state="Z"), dict(gui, args=[path+"-test"]),
              dict(gui, args=["--type=renderer",path]), dict(gui,exe="/tmp/electron-tools")):
    other = dict(empty, processes=[stale,dict(worker,uid=5),dict(worker,state="Z"),
                                   dict(worker,name="Paseo Daemon helper")])
    check([other, other, other], short, window, long, fallback)
check([dict(healthy, env={"DISPLAY":":1"}, processes=[dict(gui,args=[path+"/"])])])
check([dict(healthy, processes=[dict(gui,exe="/opt/electron")])])
