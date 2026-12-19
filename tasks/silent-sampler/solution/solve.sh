#!/bin/bash
set -eu
cat > /app/repair.py <<'PY'
import os
import re
import select
import subprocess


def collect(spawn, stopped, emit):
    if stopped():
        return
    try:
        child = spawn()
    except OSError:
        return
    try:
        fd = child.stdout.fileno()
        pending = b""
        while not stopped():
            if not select.select([fd], [], [], 0.04)[0]:
                continue
            if stopped():
                return
            data = os.read(fd, 8192)
            if not data:
                return
            parts = data.split(b"\n")
            for part in parts[:-1]:
                if pending is not None:
                    match = re.fullmatch(rb"NPU ([0-9]{1,3})\r?", pending + part)
                    if match and int(match[1]) <= 100:
                        if stopped():
                            return
                        try:
                            emit(int(match[1]))
                        except BrokenPipeError:
                            return
                pending = b""
            # None discards the entire rest of this oversized line.
            if pending is not None:
                pending += parts[-1]
                if len(pending) > 8:
                    pending = None
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                child.kill()
        child.wait()
        child.stdout.close()
PY
