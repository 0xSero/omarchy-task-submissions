import json
import subprocess
import sys


trace = []


def send(*event, show=()):
    trace.append((event, (show,) if isinstance(show, str) else show))


def frame(port, connection, job, serial, pixels, *, show=()):
    send("decoded", port, connection, job, serial, pixels)
    send("presented", port, connection, job, serial, show=show)


p, q = "panel", "wall"
a, b = "000509fa", "ff00800a"
x, y, black = "10305070", "d230c489", "00000000"
s, v = "still:", "video:"
mid = s + "7f024482"  # midpoint of a and b, including odd sums

# Normal dissolve, then a cold start with two outstanding buffers.
send("plug", p, 0, a, show=s + a)
send("still", p, b, show=(mid, s + b))
send("play", p, 0)
send("started", p, 0, 0)
send("presented", p, 0, 0, 8)
send("decoded", p, 0, 0, 0, x)
send("decoded", p, 0, 0, 8, y)
send("presented", p, 0, 0, 0, show=v + x)
send("timeout", p, 0, 0)
send("started", p, 0, 0)
send("presented", p, 0, 0, 8, show=v + y)
frame(p, 0, 0, 1, a)
send("decoded", p, 0, 0, 12, x)
frame(p, 0, 0, 17, black, show=v + black)
send("presented", p, 0, 0, 12)
send("presented", p, 0, 0, 17)
send("still", p, a, show=s + a)
frame(p, 0, 0, 18, y)

# Changing one's mind before the first presentation is still a dissolve.
send("play", p, 23)
send("decoded", p, 0, 23, 9, x)
send("still", p, b, show=(mid, s + b))
send("presented", p, 0, 23, 9)
for job, reason in [(7, "timeout"), (12, "error")]:
    send("play", p, job)
    send("started", p, 0, job)
    send("decoded", p, 0, job, 1, y)
    send(reason, p, 0, job)
    send("presented", p, 0, job, 1)
    frame(p, 0, job, 2, x)

# Replaced jobs may report both success and failure after the new request.
send("play", p, 9)
send("decoded", p, 0, 9, 1, x)
send("play", p, 4)
send("presented", p, 0, 9, 1)
send("decoded", p, 0, 4, 2, y)
send("decoded", p, 0, 9, 2, x)
send("error", p, 0, 9)
send("presented", p, 0, 4, 2, show=v + y)
send("play", p, 5)
send("timeout", p, 0, 5)
frame(p, 0, 4, 3, a)
send("play", p, 6)
send("gate", p, False)
frame(p, 0, 6, 0, x, show=v + x)
send("error", p, 0, 6)
frame(p, 0, 6, 1, y)
send("still", p, a, show=s + a)

# The panel is still gated. A confirmed frame need not be visible yet.
send("plug", q, 0, b, show=s + b)
for port in (p, q):
    send("play", port, 14)
send("decoded", p, 0, 14, 5, x)
frame(q, 0, 14, 5, y, show=v + y)
send("presented", p, 0, 14, 5)
send("timeout", p, 0, 14)
frame(p, 0, 14, 7, a)
send("decoded", p, 0, 14, 8, b)
send("gate", p, True, show=v + a)
send("presented", p, 0, 14, 8, show=v + b)
send("still", p, a, show=s + a)

# No queued release can survive cancellation, replacement or unplug.
for job in (15, 16, 17, 18):
    send("gate", p, False)
    send("play", p, job)
    frame(p, 0, job, 0, x)
    if job == 15:
        send("error", p, 0, job)
    elif job == 16:
        send("play", p, 8)
    elif job == 17:
        send("still", p, b, show=(mid, s + b))
    else:
        send("unplug", p)
        send("started", p, 0, job)
        break
    send("gate", p, True)

# Same port, job and serial; only the connection distinguishes the receipt.
send("plug", p, 1, a, show=s + a)
send("play", p, 18)
send("decoded", p, 1, 18, 0, y)
send("presented", p, 0, 18, 0)
send("error", p, 0, 18)
send("presented", p, 1, 18, 0, show=v + y)
frame(q, 0, 14, 6, x, show=v + x)

run = subprocess.run([sys.executable, "/app/replay.py"], text=True, capture_output=True,
                     input="".join(json.dumps(e) + "\n" for e, _ in trace), timeout=10)
assert run.returncode == 0, run.stderr
reports = run.stdout.splitlines()
assert len(reports) == len(trace), "Expected one display report per input event"
visible = {}
for step, ((event, updates), line) in enumerate(zip(trace, reports), 1):
    kind, port, *_ = event
    if kind == "unplug":
        del visible[port]
    if updates:
        visible[port] = updates[-1]
    expected = {"visible": visible, "changes": [[port, image] for image in updates]}
    observed = json.loads(line)
    assert observed == expected, f"Step {step} {event}: expected {expected}, got {observed}"
