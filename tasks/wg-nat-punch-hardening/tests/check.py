import importlib.util
import os
import pwd
import signal
import stat
import subprocess
import tempfile

MAX_READ_BYTES = 1024 * 1024
ARTIFACTS = ["/app/wg_punch.py", "/app/ops-sync", "/etc/ufw/user.rules.mock"]


def read_regular(path, require_exec=False, max_bytes=MAX_READ_BYTES):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        assert stat.S_ISREG(st.st_mode), f"Not regular file: {path}"
        if require_exec:
            assert st.st_mode & 0o111, f"Not executable: {path}"
        chunks = []
        total = 0
        while True:
            b = os.read(fd, 65536)
            if not b:
                break
            total += len(b)
            assert total <= max_bytes, f"File exceeds {max_bytes} bytes: {path}"
            chunks.append(b)
        return b"".join(chunks)
    finally:
        os.close(fd)


def write_new_file(path, data, mode=0o644, uid=None, gid=None):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        if uid is not None and gid is not None:
            os.fchown(fd, uid, gid)
        os.fchmod(fd, mode)
        view = memoryview(data)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
    finally:
        os.close(fd)


def run_demo_cmd(argv, env, cwd, input_bytes=None, timeout=15, umask_val=None):
    proc = subprocess.Popen(
        argv,
        env=env,
        cwd=cwd,
        user="demo",
        stdin=subprocess.PIPE if input_bytes is not None else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        umask=umask_val if umask_val is not None else -1,
    )
    try:
        stdout, stderr = proc.communicate(input=input_bytes, timeout=timeout)
        return proc.returncode, stdout, stderr
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            _, stderr = proc.communicate(timeout=2.0)
        except subprocess.TimeoutExpired:
            stderr = b""
        msg = stderr[:4096].decode(errors="replace")
        raise AssertionError(f"command timed out: {argv}\n{msg}")
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def load_sibling(name, filename):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    for path in ARTIFACTS:
        read_regular(path, require_exec=(path == "/app/ops-sync"))
    punch_check = load_sibling("punch_check", "punch_check.py")
    ops_sync_check = load_sibling("ops_sync_check", "ops_sync_check.py")
    demo_pw = pwd.getpwnam("demo")
    with tempfile.TemporaryDirectory(prefix="wg-home-") as home_dir:
        os.chmod(home_dir, 0o755)
        os.chown(home_dir, demo_pw.pw_uid, demo_pw.pw_gid)
        punch_check.run_punch_tests("/app/wg_punch.py", home_dir, read_regular, write_new_file)
        ops_sync_check.run_ops_sync_tests(
            "/app/ops-sync", demo_pw, home_dir, read_regular, write_new_file, run_demo_cmd
        )
    ops_sync_check.check_ufw_rules(read_regular)


if __name__ == "__main__":
    main()
