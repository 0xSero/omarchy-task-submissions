"""Signal the parent at the real flock boundary without sleeping or patching the worker."""

import fcntl
import os
import runpy
import sys
from pathlib import Path

worker, root, output = sys.argv[1:]
signal_fd = int(output)
lock = Path(root) / "clipboard-images" / ".lock"
identity = lock.stat()


def observe(event, args):
    if event == "fcntl.flock":
        fd, operation = args
        if operation & fcntl.LOCK_EX and os.path.samestat(os.fstat(fd), identity):
            os.write(signal_fd, b"L")
    elif event == "os.remove":
        # A separate open description can take a shared lock unless an
        # exclusive lock currently protects the removal.
        with lock.open("rb") as check:
            try:
                fcntl.flock(check, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            os.write(signal_fd, b"U")


sys.addaudithook(observe)
sys.path.insert(0, str(Path(worker).parent))
sys.argv = [worker, root]
runpy.run_path(worker, run_name="__main__")
