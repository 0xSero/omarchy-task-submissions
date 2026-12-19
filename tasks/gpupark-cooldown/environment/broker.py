import json
import sys
from admission import choose, expired


def replay(events):
    out, waiting = [], []
    running, owner, wake = True, None, None
    for now, op, *args in events:
        for job in expired(waiting, now):
            waiting.remove(job)
            out.append([now, "cpu", job[0]])
        if op == "submit":
            key, need, priority, wait = args
            waiting.append((key, need, priority, now + wait))
            if running:
                out.append([now, "park", "baseline"])
                running = False
        if op == "free" and owner is None:
            job = choose(waiting, args[0])
            if job:
                waiting.remove(job)
                owner = job[0]
                out.append([now, "grant", owner])
        if op in ("finish", "cancel") and owner is not None:
            out.append([now, "release", owner])
            owner = None
            wake = now + 8
        if wake and wake <= now:
            out.append([now, "restore", "baseline"])
            running, wake = True, None
    return out


if __name__ == "__main__":
    print(json.dumps(replay(json.load(sys.stdin))))
