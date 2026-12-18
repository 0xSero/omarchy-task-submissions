#!/usr/bin/env python3
"""Minimal Chromium-family ProcessSingleton stand-in for offline tests.

Creates SingletonLock (<hostname>-<pid>), a real listening UNIX domain socket
referenced by SingletonSocket, and SingletonCookie. Cleans up on SIGTERM;
leaves stale locks behind if terminated by SIGKILL.
"""

import argparse
import os
import secrets
import shutil
import signal
import socket
import sys
import tempfile
import threading
from pathlib import Path


def unlink_quiet(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user-data-dir", required=True)
    parser.add_argument("--hostname", default=socket.gethostname())
    parser.add_argument("--ready-file", default="")
    args, _ = parser.parse_known_args()

    user_dir = Path(args.user_data_dir)
    user_dir.mkdir(parents=True, exist_ok=True)

    sock_dir = Path(tempfile.mkdtemp(prefix="omarchy-browser-sock-"))
    sock_path = sock_dir / "SingletonSocket"
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock_path))
    srv.listen(8)
    srv.settimeout(0.2)

    lock_link = user_dir / "SingletonLock"
    sock_link = user_dir / "SingletonSocket"
    cookie_link = user_dir / "SingletonCookie"

    for link in (lock_link, sock_link, cookie_link):
        unlink_quiet(link)

    os.symlink(f"{args.hostname}-{os.getpid()}", lock_link)
    os.symlink(str(sock_path), sock_link)
    os.symlink(str(secrets.randbits(63)), cookie_link)

    stop = threading.Event()

    def handle_term(_signum, _frame):
        stop.set()

    signal.signal(signal.SIGTERM, handle_term)
    signal.signal(signal.SIGINT, handle_term)

    if args.ready_file:
        Path(args.ready_file).write_text(f"{os.getpid()}\n")

    try:
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
                conn.close()
            except socket.timeout:
                continue
            except OSError:
                break
    finally:
        try:
            srv.close()
        except OSError:
            pass
        for link in (lock_link, sock_link, cookie_link):
            unlink_quiet(link)
        shutil.rmtree(sock_dir, ignore_errors=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
