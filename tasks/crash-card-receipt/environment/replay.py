"""Small, synchronous stand-in for the journal, bus and shell. No real IPC."""
from pathlib import Path
import shutil
import subprocess

from deck import query


class Wire:
    def __init__(self):
        self.reserved = {}   # slot -> current id, including held and deferred rows
        self.visible = {}    # slot -> last frame's id, independent of ownership
        self.attached = set()
        self.next_id = 100
        self.calls = []

    def __enter__(self):
        self.proc = subprocess.Popen(
            [shutil.which("bash"), "--noprofile", "--norc", "wire.sh"],
            cwd=Path(__file__).parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        return self

    def __exit__(self, *exc):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            raise
        finally:
            self.proc.stdout.close()
        if not exc[0] and self.proc.returncode:
            raise RuntimeError(f"watcher exited {self.proc.returncode}")

    def line(self, *words):
        self.proc.stdin.write(("\t".join(map(str, words)) + "\n").encode())
        self.proc.stdin.flush()

    def event(self, now, stamp, kind, app, detail):
        self.calls = []
        self.line(now, stamp, kind, app, detail)
        for _ in range(6):
            words = self.proc.stdout.readline().decode().rstrip("\n").split("\t")
            if words == ["done"]:
                return self.calls
            self.calls.append(words)
            if words[0] == "send":
                self.line(*self.send(*words[1:]))
            elif words[:2] == ["ipc", "notifications"]:
                self.line(*self.ipc(*words[2:]))
            else:
                raise RuntimeError(f"Unexpected watcher output {words}")
        raise RuntimeError("Too many calls for one event")

    def send(self, mode, kind, app, detail):
        number = self.next_id
        self.next_id += 1
        if len(self.reserved) < 100:
            slot = f"card-{number}"
            self.reserved[slot] = number
            self.attached.add(slot)
            self.visible[slot] = number
        return 0, str(number) if mode == "print" else ""

    def ipc(self, method, number):
        state = dict(reserved=self.reserved, visible=self.visible, attached=self.attached)
        return 0, query(method, int(number), state)


if __name__ == "__main__":
    with Wire() as wire:
        for n in range(100):
            wire.send("quiet", "crash", "seed", str(n))
        for now, pid in [(101, "801"), (104, "802"), (130, "803")]:
            if pid == "802":
                wire.reserved.pop("card-100")
                wire.attached.remove("card-100")
                wire.visible.pop("card-100")
            print(pid, wire.event(now, now, "crash", "renderer", pid))
        print("New cards:", [n for n in wire.visible.values() if n >= 200])
