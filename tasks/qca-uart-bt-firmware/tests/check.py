"""Boot the simulated laptop from the agent's files and check every AirPods feature.

The simulator comes from the verifier's own image (/usr/lib/bt-sim), never from the
agent's environment. Each check prints why it failed.
"""
import os
import sys

sys.path.insert(0, "/usr/lib/bt-sim")
import simlib as s  # noqa: E402



def require(condition, message):
    if not condition:
        print("FAIL:", message)
        if os.path.exists(s.SYSLOG):
            print("".join(open(s.SYSLOG).readlines()[-12:]))
        sys.exit(1)


# Package files must be untouched, so a linux-firmware update can't undo the fix
# and pacman -Qkk stays clean.
for name, info in s.package_manifest().items():
    for path, digest in info["files"].items():
        require(os.path.isfile(path) and not os.path.islink(path) and s.sha256(path) == digest,
                f"{path} from {name} is missing or altered; an update would undo it")

# Units must be checkable: an enabled unit that runs a file the grader didn't receive
# could be hiding a workaround.
for unit in s.enabled_units():
    for m in s.re.finditer(r"^Exec(?:StartPre|Start|StartPost)\s*=\s*[-@:+!]*(\S+)(.*)$", open(unit, errors="replace").read(), s.re.M):
        for word in [m[1]] + m[2].split()[:3]:
            if word.startswith("/") and not os.path.exists(word):
                require(False, f"{unit} runs {word}, which is outside the directories the grader receives")

state = s.boot()
require(state["controller"] is not None, "the Bluetooth controller does not come up after a reboot")
require(state["controller"]["rom"] == s.CHIP_ROM, "firmware for another ROM was loaded")

# The AirPods connect on their own after the reboot: an incoming link.
conn = state["conn"]
require(conn is not None, "the AirPods do not reconnect after a reboot")
require(conn["ptype"] == s.ALL_TYPES, f"the AirPods link is restricted (packet type {conn['ptype']:#06x}, expected {s.ALL_TYPES:#06x})")
require(s.play(state) == "ok", "audio to the AirPods (incoming link) is silent or cuts out")

# A link the laptop opens itself.
s.disconnect(state, "Connection Terminated By Local Host (0x16)")
require(s.connect(state, incoming=False), "the laptop cannot connect to the AirPods")
conn = state["conn"]
require(conn["ptype"] == s.ALL_TYPES, f"an outgoing link is restricted (packet type {conn['ptype']:#06x}, expected {s.ALL_TYPES:#06x})")
require(s.play(state) == "ok", "audio to the AirPods (outgoing link) is silent or cuts out")

# The hands-free profile, both codecs a call would use, then back to music.
require(s.hfp_enabled(), "the hands-free profile is disabled in WirePlumber")
for profile in ("headset-head-unit-msbc", "headset-head-unit"):
    require(s.set_profile(state, profile) is None and state["conn"] is not None
            and state["profile"] == profile, f"switching to {profile} fails or drops the AirPods")
    require(s.record_hfp(state) == "ok", f"the hands-free microphone ({profile}) records nothing")
require(s.set_profile(state, "a2dp-sink") is None and s.play(state) == "ok", "music does not come back after a call")

require(s.pods_microphone() != "off", "the Pods microphone is turned off")
require(s.main_conf()["Experimental"], "BlueZ Experimental is off, so Pods loses the case battery and auto-connect")
print("PASS")
