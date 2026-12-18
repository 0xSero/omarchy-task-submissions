#!/bin/bash
set -eu
cat > /app/admission.py <<'END_FILE'
def choose(waiting, free):
    eligible = (job for job in waiting if job[1] <= free)
    return max(eligible, key=lambda job: job[2], default=None)


def expired(waiting, now):
    return [job for job in waiting if job[3] <= now]
END_FILE
cat > /app/broker.py <<'END_FILE'
import json
import sys
from admission import choose, expired


def replay(events):
    out, waiting = [], []
    parked = False
    owner = idle_since = None
    for now, op, *args in events:
        for job in expired(waiting, now):
            waiting.remove(job)
            out.append([now, "cpu", job[0]])

        if op == "submit":
            key, need, priority, wait = args
            waiting.append((key, need, priority, now + wait))
            if not parked:
                out.append([now, "park", "baseline"])
                parked = True
        elif op == "free" and owner is None:
            job = choose(waiting, args[0])
            if job is not None:
                waiting.remove(job)
                owner = job[0]
                out.append([now, "grant", owner])
        elif op in ("finish", "cancel"):
            key = args[0]
            if owner == key:
                out.append([now, "release", key])
                owner = None
            elif op == "cancel":
                for job in waiting:
                    if job[0] == key:
                        waiting.remove(job)
                        out.append([now, "cancel", key])
                        break

        if owner is not None or waiting or not parked:
            idle_since = None
        elif idle_since is None:
            idle_since = now
        elif now - idle_since >= 8:
            out.append([now, "restore", "baseline"])
            parked = False
            idle_since = None
    return out


if __name__ == "__main__":
    print(json.dumps(replay(json.load(sys.stdin))))
END_FILE
