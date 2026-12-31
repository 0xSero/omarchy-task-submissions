"""A private tmux server with one stopped pane and one ready reader."""
import base64
import json
import os
from pathlib import Path
import select
import subprocess as sp
import tempfile
import termios
import tty


with tempfile.TemporaryDirectory() as work:
    binary = work + "/app"
    sp.run(["go", "build", "-o", binary, "."], cwd="/app", check=True)
    tmux = ["tmux", "-S", work + "/mux"]
    sp.run(tmux + ["-f", "/dev/null", "new-session", "-d", "read -r line"], check=True)
    first, paused = os.openpty()
    other, ready = os.openpty()
    for fd in (paused, ready):
        tty.setraw(fd)
    termios.tcflow(paused, termios.TCOOFF)
    hook = Path(work, "hook")
    hook.write_text("#!/bin/sh\nprintf '%s\\n' \"$1\" >> \"$HOME/log\"\n")
    hook.chmod(0o755)
    env = dict(os.environ, HOME=work, THEME_SOCKET=work + "/mux", THEME_HOOK=str(hook))
    p = sp.Popen([binary], stdin=sp.PIPE, stdout=sp.PIPE, env=env)
    try:
        line = dict(Name="iris", Tmux=[os.ttyname(paused)], Foot=[os.ttyname(ready)],
                    Palette=base64.b64encode(b"\x1b]10;#ddccaa\x07").decode())
        p.stdin.write(json.dumps(line).encode() + b"\n")
        p.stdin.flush()
        print("Foot got the update:", bool(select.select([other], [], [], 1)[0]))
        p.stdin.write(b"expire\n")
        p.stdin.flush()
        if select.select([p.stdout], [], [], 1)[0]:
            print("Reply:", p.stdout.readline().decode().strip())
            print(sp.check_output(tmux + ["show-environment", "-g", "COLORFGBG"], text=True).strip())
            print("Hook:", Path(work, "log").read_text().strip())
        else:
            print("No reply after expiry. One stopped pane stalled the switch.")
    finally:
        p.kill()
        p.wait()
        sp.run(tmux + ["kill-server"], check=False)
        for fd in (paused, first, ready, other):
            os.close(fd)
