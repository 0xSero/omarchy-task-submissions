import json
import sys


def observe():
    return json.loads(sys.stdin.readline())


s = observe()
if s["active"] and s["env"].get("DISPLAY"):
    if not any("electron" in p["exe"] for p in s["processes"]):
        print("wait 5")
        observe()
        print("launch desktop")
    if not s["health"]:
        print("wait 20")
        if not observe()["service"]:
            print("launch daemon")
