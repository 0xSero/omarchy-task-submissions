"""Black-box checks on a real, isolated PipeWire graph and mixer."""
import random
import subprocess
import sys

sys.path.insert(0, "/app")
from desk import desk, inputs, move, pa, select, sinks

PHONES = "alsa_output.headphones"
SPEAKERS = "alsa_output.speakers"
DOCK = "bluez_output.dock"


def gains(row):
    volumes = row["volume"]
    return (volumes["front-left"]["value"], volumes["front-right"]["value"], row["mute"])


def snapshot():
    outputs = {name: gains(s) for name, s in sinks().items()}
    playback = {name: (s["sink"], gains(s)) for name, s in inputs().items()}
    return pa("get-default-sink"), playback, outputs


def invoke(program, *args, line=None, changed=None):
    default, streams, before = snapshot()
    cmd = [sys.executable, "/app/" + program + ".py", *args]
    p = subprocess.run(cmd, text=True, capture_output=True, timeout=4, stdin=subprocess.DEVNULL)
    context = (default, *cmd[1:], p.returncode, p.stdout[:200], p.stderr[-180:])
    assert (p.returncode == 0) == (line is not None), context
    assert p.stdout == ("" if line is None else line + "\n"), (context, "expected", line)
    current, now, after = snapshot()
    assert (current, now) == (default, streams), (context, "default, stream or route changed")
    if changed:
        target, (left, right), muted = changed
        observed = after.pop(target)
        del before[target]
        assert abs(observed[0]-left) <= 1 and abs(observed[1]-right) <= 1, (
            context, "channel gains", observed, (left, right))
        assert observed[2] == muted, (context, "mute", observed, muted)
    assert before == after, (context, "unintended mixer change")


def key(action, target, percent, levels, mute=False):
    badge = f"{target} {percent} {'muted' if mute else 'live'}"
    invoke("keys", action, line=badge, changed=(target, levels, mute))


def set_pair(target, left, right, mute=False):
    pa("set-sink-volume", target, left, right)
    pa("set-sink-mute", target, int(mute))


def collision(seed, short):
    rng = random.Random(seed)
    suffix = str(rng.randrange(100, 10000))
    primary, other, moved = rng.sample([PHONES, SPEAKERS, DOCK], 3)
    longer = short + rng.choice(["-B", "2", ".rec"]) + suffix
    short_out = short + "_output" if seed == 0 else "send_" + suffix
    other_out = longer + "_output" if seed == 0 else short + "_output"
    with desk() as add:
        filters = [(longer, other_out, other), (short, short_out, primary)]
        if seed % 2:
            filters.reverse()
        for i, (name, stream, target) in enumerate(filters):
            add(name, stream, target, f"rack-{i}-{suffix}", clock="common-clock")
        select(short)
        set_pair(other, 19660, 19660)
        set_pair(primary, 32768, 32768)
        invoke("sink", line=primary)
        invoke("sink", longer, line=other)
        key("lower", primary, 45, (29491, 29491))

        # Add one to three processing stages ahead of the short filter.
        tip = short
        for i in range(1 + seed % 3):
            stage = f"effect_input.Stage{i}.{suffix}"
            add(stage, f"relay{i}_{suffix}", tip)
            tip = stage
        select(tip)
        invoke("sink", line=primary)
        invoke("sink", other, line=other)
        key("mute-toggle", primary, 45, (29491, 29491), True)

        # Pulse's destination changes without updating the old requested target.
        move(short_out, moved)
        assert inputs()[short_out]["properties"]["target.object"] == primary
        set_pair(moved, 13652, 32008, True)
        invoke("sink", line=moved)
        invoke("sink", longer, line=other)
        key("lower", moved, 44, (12299, 28835))
        select(longer)
        invoke("sink", tip, line=moved)
        key("mute-toggle", other, 30, (19660, 19660), True)


def incomplete():
    with desk() as add:
        add("Dry", "Dry_output", SPEAKERS, "needed", "absent")
        add("Live", "Live_output", PHONES, "doubled")
        add("Old", "Retiring", SPEAKERS, "old", "doubled")
        add("Rack", "Front", "Dry")
        add("Ready", "Back", DOCK)
        for start in ("Dry", "Live", "Rack"):
            select(start)
            invoke("sink")
            invoke("keys", "lower")
            invoke("keys", "mute-toggle")
            invoke("sink", "Ready", line=DOCK)
        select("Ready")
        invoke("sink", "Live")
        invoke("sink", "alsa_output.unplugged")
        invoke("sink", "Dry", PHONES)
        invoke("keys", "mute")
        invoke("keys", "lower", "raise")
        invoke("sink", line=DOCK)
        key("mute-toggle", DOCK, 100, (65536, 65536), True)


def stereo():
    # Fixed independent readings, including right-dominant and boosted audio.
    with desk():
        select(PHONES)
        invoke("sink", line=PHONES)
        for action, initial, percent, expected in [
            ("raise", (10567, 36811), 61, (11476, 39976)),
            ("lower", (56285, 34930), 81, (53084, 32943)),
            ("raise", (0, 38721), 64, (0, 41943)),
            ("raise", (0, 0), 5, (3276, 3276)),
            ("raise", (64225, 49335), 100, (65536, 50342)),
            ("raise", (69841, 50732), 107, (69841, 50732)),
            ("lower", (76349, 0), 111, (72744, 0)),
            ("lower", (2800, 2810), 0, (0, 0)),
        ]:
            set_pair(PHONES, *initial, mute=True)
            key(action, PHONES, percent, expected)
        set_pair(PHONES, 10567, 36811)
        for muted in (True, False):
            key("mute-toggle", PHONES, 56, (10567, 36811), muted)


if __name__ == "__main__":
    collision(0, "Studio")
    collision(1, "effect_input.Room")
    collision(2, "Desk.17")
    incomplete()
    stereo()
    print("Live output resolution and balanced volume controls passed.")
