import fcntl
import http.server
import json
import os
import pty
import random
import resource
import select
import shutil
import signal
import socket
import stat
import struct
import subprocess
import termios
import threading
import time
import zlib

MAX_ARTIFACT_BYTES = 2 * 1024 * 1024
MAX_PTY_BUF = 4 * 1024 * 1024


def read_fd_bounded(fd, max_bytes=MAX_ARTIFACT_BYTES, allow_empty=False):
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        raise RuntimeError("Path is not a regular file")
    if (st.st_size == 0 and not allow_empty) or st.st_size > max_bytes:
        raise RuntimeError(f"Size out of bounds: {st.st_size}")
    chunks = []
    total = 0
    while True:
        try:
            chunk = os.read(fd, 65536)
        except BlockingIOError:
            select.select([fd], [], [], 0.2)
            continue
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise RuntimeError("File exceeded max size")
        chunks.append(chunk)
    return b"".join(chunks)


def read_regular_nofollow(path, max_bytes=MAX_ARTIFACT_BYTES, allow_empty=False):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        return read_fd_bounded(fd, max_bytes=max_bytes, allow_empty=allow_empty)
    finally:
        os.close(fd)


def make_owned_dir(parent, name, uid, gid, mode=0o700):
    path = parent / name
    os.mkdir(path, mode)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchown(fd, uid, gid)
        os.fchmod(fd, mode)
    finally:
        os.close(fd)
    return path


def clear_dir(directory):
    for child in list(directory.iterdir()):
        if child.is_symlink() or not child.is_dir():
            child.unlink()
        else:
            shutil.rmtree(child)


def _apply_limits(lim_as, lim_cpu, lim_fs, lim_nproc=512, lim_nofile=256):
    resource.setrlimit(resource.RLIMIT_AS, (lim_as, lim_as))
    resource.setrlimit(resource.RLIMIT_CPU, (lim_cpu, lim_cpu))
    resource.setrlimit(resource.RLIMIT_FSIZE, (lim_fs, lim_fs))
    resource.setrlimit(resource.RLIMIT_NPROC, (lim_nproc, lim_nproc))
    resource.setrlimit(resource.RLIMIT_NOFILE, (lim_nofile, lim_nofile))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _wait_kill_reap(proc, wait_timeout=2.0):
    if proc.returncode is not None:
        return proc.returncode
    deadline = time.monotonic() + wait_timeout
    waited_missing = False
    while True:
        try:
            res = os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG)
        except ChildProcessError:
            waited_missing = True
            break
        if res is not None:
            break
        rem = deadline - time.monotonic()
        if rem <= 0:
            break
        time.sleep(min(rem, 0.02))
    if waited_missing:
        return proc.returncode
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        return proc.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        return proc.returncode


def compile_c(args, env, cwd, uid, gid, timeout=30, max_err=65536):
    def preexec():
        _apply_limits(1024 * 1024 * 1024, 20, 32 * 1024 * 1024)

    proc = subprocess.Popen(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=env,
        cwd=str(cwd),
        user=uid,
        group=gid,
        extra_groups=[],
        start_new_session=True,
        preexec_fn=preexec,
        close_fds=True,
    )
    err = bytearray()
    deadline = time.monotonic() + timeout
    fd = proc.stderr.fileno()
    os.set_blocking(fd, False)
    try:
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                if proc.returncode is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                raise AssertionError(f"Compile timed out after {timeout}s")
            r, _, _ = select.select([fd], [], [], min(rem, 0.2))
            if r:
                try:
                    chunk = os.read(fd, 8192)
                except BlockingIOError:
                    continue
                if not chunk:
                    break
                if len(err) < max_err:
                    err.extend(chunk[: max_err - len(err)])
            else:
                try:
                    if os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is not None:
                        break
                except ChildProcessError:
                    break
        rc = _wait_kill_reap(proc, wait_timeout=2.0)
        if rc is None:
            raise AssertionError(f"Compile did not exit cleanly after {timeout}s")
    finally:
        proc.stderr.close()
        if proc.returncode is None:
            _wait_kill_reap(proc, wait_timeout=0.0)
    return rc, err.decode("utf-8", errors="replace")


def make_png(seed):
    rng = random.Random(seed)
    width, height = 96, 48
    raw = bytearray()
    for _ in range(height):
        raw.append(0)
        for _ in range(width):
            raw.extend((rng.randrange(256), rng.randrange(256), 0))
    compressed = zlib.compress(bytes(raw), level=0)

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")
    assert b"\x00" in png and len(png) > 12000
    return png


def make_gif(seed):
    note = f"gif-{seed}".encode("utf-8")[:64]
    return (
        b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00"
        + b"\x21\xfe" + bytes([len(note)]) + note + b"\x00"
        + b"\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02\x44\x01\x00\x3b"
    )


def unused_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_models_server(raw_body, status=200):
    body = raw_body if isinstance(raw_body, bytes) else json.dumps(raw_body).encode("utf-8")

    class Handler(http.server.BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(2.0)
            super().setup()

        def do_GET(self):
            if self.path != "/v1/models":
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            return

    class Server(http.server.ThreadingHTTPServer):
        allow_reuse_address = True
        daemon_threads = True

    server = Server(("127.0.0.1", 0), Handler)
    server.timeout = 2.0
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}/v1/models"


class PtySession:
    def __init__(self, binary, args, env, cwd, uid, gid):
        self.master, self.slave = pty.openpty()
        self.eof = False
        self.closed = False
        self.buf = b""
        self.lines = []
        self.lines_bytes = 0
        try:
            os.fchown(self.slave, uid, gid)
            os.fchmod(self.slave, 0o600)

            def setup():
                fcntl.ioctl(self.slave, termios.TIOCSCTTY, 0)
                os.setgroups([])
                os.setgid(gid)
                os.setuid(uid)
                _apply_limits(1024 * 1024 * 1024, 30, 64 * 1024 * 1024)

            self.proc = subprocess.Popen(
                [str(binary)] + args,
                stdin=self.slave,
                stdout=self.slave,
                stderr=self.slave,
                env=env,
                cwd=str(cwd),
                start_new_session=True,
                preexec_fn=setup,
                close_fds=True,
            )
        except Exception:
            os.close(self.slave)
            os.close(self.master)
            raise
        os.close(self.slave)
        os.set_blocking(self.master, False)

    def _consume_chunk(self, chunk):
        self.buf += chunk
        while b"\n" in self.buf:
            raw_line, self.buf = self.buf.split(b"\n", 1)
            line = raw_line.rstrip(b"\r").decode("utf-8", errors="replace")
            self.lines.append(line)
            self.lines_bytes += len(line)
        if len(self.buf) + self.lines_bytes > MAX_PTY_BUF:
            raise RuntimeError("PTY output buffer exceeded 4 MiB")

    def _read_once(self):
        try:
            chunk = os.read(self.master, 4096)
        except BlockingIOError:
            return
        except OSError:
            self.eof = True
            return
        if not chunk:
            self.eof = True
            return
        self._consume_chunk(chunk)

    def _drain_into_lines(self, timeout):
        end = time.monotonic() + timeout
        while not self.eof:
            rem = end - time.monotonic()
            if rem <= 0:
                return
            r, _, _ = select.select([self.master], [], [], rem)
            if not r:
                return
            self._read_once()

    def expect_line(self, predicate, timeout=10.0, label="line"):
        end = time.monotonic() + timeout
        while True:
            for idx, ln in enumerate(self.lines):
                if predicate(ln):
                    consumed = self.lines[: idx + 1]
                    self.lines = self.lines[idx + 1 :]
                    self.lines_bytes -= sum(len(x) for x in consumed)
                    return ln
            if self.eof:
                raise AssertionError(f"EOF while waiting for {label}; buffered lines={self.lines!r}")
            rem = end - time.monotonic()
            if rem <= 0:
                raise AssertionError(f"Timed out waiting for {label}; buffered lines={self.lines!r}")
            self._drain_into_lines(min(rem, 0.2))

    def send(self, data, timeout=10.0):
        mv = memoryview(data)
        sent = 0
        end = time.monotonic() + timeout
        while sent < len(mv):
            rem = end - time.monotonic()
            if rem <= 0:
                raise TimeoutError("Timed out writing to PTY")
            rlist = [self.master] if not self.eof else []
            r, w, _ = select.select(rlist, [self.master], [], min(rem, 0.2))
            if r:
                self._read_once()
            if w:
                try:
                    sent += os.write(self.master, mv[sent:])
                except BlockingIOError:
                    continue
                except InterruptedError:
                    continue

    def close(self, expect_quit=False):
        if self.closed:
            return
        self.closed = True
        try:
            self.send(b"\x04", timeout=2.0)
        except (OSError, TimeoutError):
            pass
        try:
            if expect_quit:
                self.expect_line(lambda s: s == "QUIT", timeout=4.0, label="QUIT")
        finally:
            _wait_kill_reap(self.proc, wait_timeout=2.0)
            try:
                os.close(self.master)
            except OSError:
                pass
