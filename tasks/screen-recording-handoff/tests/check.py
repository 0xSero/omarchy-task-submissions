#!/usr/bin/env python3
"""Behavioral verifier for the recording handoff task.

Every case runs the repaired commands in a throwaway HOME with synthetic stub
tools written by this script, so files, processes and signals are real. The
checks only assert observable behavior: they do not care how a fix stores its
saved state or where it keeps helpers.
"""
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BIN = Path(os.environ.get("OMARCHY_TASK_BIN", "/app/bin"))
START = str(BIN / "omarchy-screenrecord-start")
STOP = str(BIN / "omarchy-screenrecord-stop")
STATUS = str(BIN / "omarchy-screenrecord-status")

NAME_RE = re.compile(r"^screenrecording-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}(?:-\d+)?\.mp4$")

GPU = r'''#!/usr/bin/env python3
import os, signal, sys, time
args = sys.argv[1:]
out = None
i = 0
while i < len(args):
    if args[i] == "-o" and i + 1 < len(args):
        out = args[i + 1]; i += 2
    else:
        i += 1
log = os.environ.get("STUB_LOG", "/dev/null")
def note(line):
    with open(log, "a") as f:
        f.write(line + "\n")
mode = os.environ.get("GS_MODE", "normal")
if out is None or mode == "fail":
    note("gpu fail")
    sys.exit(1)
if mode == "hang":
    note("gpu hang %d" % os.getpid())
    time.sleep(300)
time.sleep(float(os.environ.get("GS_DELAY", "0.3")))
with open(out, "w") as f:
    f.write("raw-" + os.environ.get("GS_CONTENT", "clip"))
note("gpu started %d %s" % (os.getpid(), out))
if mode == "exit-after-create":
    sys.exit(0)
reuse = [False]
if mode == "reuse-pid":
    def on_usr1(s, f):
        reuse[0] = True
    signal.signal(signal.SIGUSR1, on_usr1)
stopped = [False]
def on_sigint(s, f):
    stopped[0] = True
signal.signal(signal.SIGINT, on_sigint)
while not stopped[0] and not reuse[0]:
    time.sleep(0.02)
if reuse[0]:
    os.execvp("sleep", ["sleep", "300"])
note("gpu sigint %d %s" % (os.getpid(), out))
sys.exit(0)
'''

FFMPEG = r'''#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
src = None
for i, a in enumerate(args):
    if a == "-i" and i + 1 < len(args):
        src = args[i + 1]
dst = args[-1]
with open(os.environ.get("STUB_LOG", "/dev/null"), "a") as f:
    f.write("ffmpeg %s -> %s\n" % (src, dst))
if os.environ.get("FFMPEG_MODE", "ok") == "fail":
    sys.exit(1)
with open(src, "rb") as f:
    data = f.read()
with open(dst, "wb") as f:
    f.write(b"final:" + data)
'''

OK_STUB = "#!/bin/bash\nexit 0\n"
I18N = "#!/bin/bash\nshift || true\nprintf '%s\\n' \"$*\"\n"


def child_recorders():
    """All processes whose command line mentions the stub recorder."""
    found = []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="ignore")
        except OSError:
            continue
        if "gpu-screen-recorder" in cmd:
            found.append(int(p.name))
    return found


def wait_for(pred, timeout=8.0, what="condition"):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = pred()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


class Env:
    def __init__(self, write_stubs=True):
        self.root = Path(tempfile.mkdtemp(prefix="omarchy-rec-"))
        self.home = self.root / "home"
        self.home.mkdir()
        self.runtime = self.root / "run"
        self.runtime.mkdir()
        self.stub_log = self.root / "stub.log"
        self.stub_log.write_text("")
        self.stubs = self.root / "stubs"
        self.stubs.mkdir()
        if write_stubs:
            self.write_tool("gpu-screen-recorder", GPU)
            self.write_tool("ffmpeg", FFMPEG)
            for name in ("omarchy-shell", "omarchy-notification-send"):
                self.write_tool(name, OK_STUB)
            self.write_tool("omarchy-i18n", I18N)
        self.config = self.home / ".config"
        self.config.mkdir()
        self.demos = self.home / "Client Demos"
        self.videos = self.home / "Videos"
        self.demos.mkdir()
        self.videos.mkdir()
        self.set_pref("$HOME/Client Demos")

    def write_tool(self, name, text):
        path = self.stubs / name
        path.write_text(text)
        path.chmod(0o755)

    def set_pref(self, value):
        (self.config / "user-dirs.dirs").write_text(f'XDG_VIDEOS_DIR="{value}"\n')

    def env(self, **extra):
        e = {
            "HOME": str(self.home),
            "XDG_RUNTIME_DIR": str(self.runtime),
            "PATH": f"{self.stubs}:{BIN}:/usr/local/bin:/usr/bin:/bin",
            "STUB_LOG": str(self.stub_log),
            "LANG": "C.UTF-8",
            "TZ": "UTC",
        }
        e.update(extra)
        return e

    def run(self, cmd, timeout=20, **extra):
        p = subprocess.run([cmd], env=self.env(**extra), capture_output=True,
                           text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr

    def status(self, **extra):
        return self.run(STATUS, **extra)

    def stop(self, **extra):
        return self.run(STOP, **extra)

    def log(self):
        return self.stub_log.read_text()

    def status_path(self, **extra):
        rc, out, err = self.status(**extra)
        assert rc == 0, f"status rc={rc} err={err}"
        out = out.strip()
        assert out.startswith("recording "), f"expected recording, got {out!r}"
        return out[len("recording "):]

    def assert_idle(self, **extra):
        rc, out, err = self.status(**extra)
        assert (rc, out.strip()) == (0, "idle"), f"status not idle: rc={rc} out={out!r} err={err}"

    def kill_recorders(self):
        for pid in child_recorders():
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass

    def cleanup(self):
        self.kill_recorders()
        for pid in getattr(self, "extra_pids", []):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        shutil.rmtree(self.root, ignore_errors=True)


def run_case(case):
    env = Env()
    try:
        case(env)
    finally:
        env.cleanup()


def case_handoff(env):
    rc, out, err = env.run(START, GS_CONTENT="first")
    assert rc == 0, f"start rc={rc} err={err}"
    assert out == "", f"start printed {out!r}"

    path = env.status_path()
    p = Path(path)
    assert p.parent == env.demos, f"clip not in preferred folder: {path}"
    assert NAME_RE.match(p.name), path
    wait_for(lambda: p.exists(), what="clip file")

    # The user switches preference; an unrelated clip with the same name sits there.
    env.set_pref("$HOME/Videos")
    unrelated = env.videos / p.name
    unrelated.write_bytes(b"do-not-touch")

    rc, out, err = env.stop()
    assert rc == 0, f"stop rc={rc} err={err}"
    assert out.strip() == path, f"stop printed {out!r}, expected {path!r}"
    assert p.read_bytes() == b"final:raw-first", p.read_bytes()
    assert unrelated.read_bytes() == b"do-not-touch"
    assert env.log().count("ffmpeg") == 1, env.log()
    assert env.log().count("gpu sigint") == 1, env.log()

    env.assert_idle()
    rc, out, err = env.stop()
    assert rc != 0 and out == "", f"second stop rc={rc} out={out!r}"
    assert p.read_bytes() == b"final:raw-first"
    assert unrelated.read_bytes() == b"do-not-touch"
    assert env.log().count("ffmpeg") == 1

    # Next recording uses the new preference and leaves both old files alone.
    rc, out, err = env.run(START, GS_CONTENT="second")
    assert rc == 0, err
    q = Path(env.status_path())
    assert q.parent == env.videos, f"next clip not in Videos: {q}"
    assert NAME_RE.match(q.name), q
    assert q != unrelated, "next start reused a taken name in the new folder"
    wait_for(lambda: q.exists(), what="second clip")
    assert unrelated.read_bytes() == b"do-not-touch"
    assert p.read_bytes() == b"final:raw-first"
    rc, out, err = env.stop()
    assert rc == 0 and out.strip() == str(q), (rc, out)
    assert q.read_bytes() == b"final:raw-second"


def case_taken_names(env):
    weirds = env.home / "My Clips [1]"
    weirds.mkdir()
    env.set_pref("$HOME/My Clips [1]")
    base_ts = time.strftime("%Y-%m-%d_%H-%M-%S", time.gmtime(time.time() - 2))
    # Pre-create collisions across a small window so the start second is covered.
    import datetime
    start = datetime.datetime.strptime(base_ts, "%Y-%m-%d_%H-%M-%S").replace(tzinfo=datetime.timezone.utc)
    for off in range(0, 10):
        ts = (start + datetime.timedelta(seconds=off)).strftime("%Y-%m-%d_%H-%M-%S")
        base = weirds / f"screenrecording-{ts}"
        if not (base.parent / (base.name + ".mp4")).exists():
            (base.parent / (base.name + ".mp4")).write_bytes(b"old-0")
            (base.parent / (base.name + "-1.mp4")).write_bytes(b"old-1")
            os.symlink(str(base.parent / "missing.mp4"), base.parent / (base.name + "-2.mp4"))

    rc, out, err = env.run(START, GS_CONTENT="new")
    assert rc == 0, err
    path = env.status_path()
    p = Path(path)
    assert p.parent == weirds, path
    assert p.name.endswith("-3.mp4"), f"expected -3 suffix, got {p.name}"
    wait_for(lambda: p.exists(), what="third clip")
    rc, out, err = env.stop()
    assert rc == 0 and out.strip() == path, (rc, out, err)
    assert p.read_bytes() == b"final:raw-new"
    stem = p.name[: -len("-3.mp4")]
    assert (weirds / f"{stem}.mp4").read_bytes() == b"old-0"
    assert (weirds / f"{stem}-1.mp4").read_bytes() == b"old-1"
    assert os.path.islink(weirds / f"{stem}-2.mp4")


def case_preference_sources(env):
    override = env.home / "Override"
    override.mkdir()
    rc, out, err = env.run(START, OMARCHY_SCREENRECORD_DIR=str(override), GS_CONTENT="ovr")
    assert rc == 0, err
    path = Path(env.status_path())
    assert path.parent == override, path
    wait_for(lambda: path.exists(), what="override clip")
    rc, out, err = env.stop()
    assert rc == 0 and path.read_bytes() == b"final:raw-ovr"

    env.set_pref("$HOME/Does Not Exist")
    rc, out, err = env.run(START)
    assert rc != 0 and out == "", f"missing folder start rc={rc} out={out!r}"
    assert env.log().count("gpu started") == 1
    env.assert_idle()
    assert not (env.home / "Does Not Exist").exists()

    (env.config / "user-dirs.dirs").unlink()
    rc, out, err = env.run(START, GS_CONTENT="fallback")
    assert rc == 0, err
    path = Path(env.status_path())
    assert path.parent == env.videos, path
    wait_for(lambda: path.exists(), what="fallback clip")
    rc, out, err = env.stop()
    assert rc == 0 and path.read_bytes() == b"final:raw-fallback"


def case_status_read_only(env):
    # A fresh profile whose preferred folder is missing: status says idle and
    # creates nothing; start fails cleanly.
    env.set_pref("$HOME/Gone")
    env.assert_idle()
    assert not (env.home / "Gone").exists()
    rc, out, err = env.run(START)
    assert rc != 0 and out == "", (rc, out)
    assert not (env.home / "Gone").exists()

    # Running clip, then the preferred folder changes to one that does not exist.
    env.set_pref("$HOME/Client Demos")
    rc, out, err = env.run(START, GS_CONTENT="live")
    assert rc == 0, err
    path = env.status_path()
    wait_for(lambda: Path(path).exists(), what="clip")
    env.set_pref("$HOME/Also Gone")
    assert env.status_path() == path
    assert not (env.home / "Also Gone").exists()
    rc, out, err = env.stop()
    assert rc == 0 and out.strip() == path, (rc, out)
    assert env.log().count("ffmpeg") == 1


def case_double_start(env):
    rc, out, err = env.run(START, GS_CONTENT="one")
    assert rc == 0, err
    path = env.status_path()
    rc, out, err = env.run(START, GS_CONTENT="two")
    assert rc != 0 and out == "", (rc, out)
    assert env.log().count("gpu started") == 1, env.log()
    assert env.status_path() == path
    rc, out, err = env.stop()
    assert rc == 0 and out.strip() == path, (rc, out)
    assert Path(path).read_bytes() == b"final:raw-one"


def case_failed_start(env):
    rc, out, err = env.run(START, GS_MODE="fail")
    assert rc != 0 and out == "", (rc, out)
    env.assert_idle()
    rc, out, _ = env.stop()
    assert rc != 0
    assert list(env.demos.glob("screenrecording-*")) == []
    assert env.log().count("ffmpeg") == 0


def case_pid_reuse(env):
    rc, out, err = env.run(START, GS_MODE="reuse-pid", GS_CONTENT="crash")
    assert rc == 0, err
    path = env.status_path()
    p = Path(path)
    wait_for(lambda: p.exists() and "gpu started" in env.log(), what="clip")
    pid = int(re.search(r"gpu started (\d+)", env.log()).group(1))
    env.extra_pids = [pid]
    os.kill(pid, signal.SIGUSR1)
    wait_for(lambda: Path(f"/proc/{pid}/cmdline").exists()
             and "sleep" in Path(f"/proc/{pid}/cmdline").read_text(errors="ignore"),
             what="pid reuse")
    env.assert_idle()
    before = env.log()
    rc, out, err = env.stop()
    assert rc != 0 and out == "", (rc, out)
    assert Path(f"/proc/{pid}").exists(), "stop signalled an unrelated process"
    assert env.log() == before, "stop touched the stale clip or sent a signal"
    assert p.read_bytes() == b"raw-crash", p.read_bytes()

    rc, out, err = env.run(START, GS_CONTENT="fresh")
    assert rc == 0, err
    q = Path(env.status_path())
    assert q != p, "new start reused the stale clip name"
    wait_for(lambda: q.exists(), what="fresh clip")
    rc, out, err = env.stop()
    assert rc == 0 and out.strip() == str(q), (rc, out)
    assert q.read_bytes() == b"final:raw-fresh"
    assert p.read_bytes() == b"raw-crash"


def case_symlinked_folder(env):
    real = env.home / "dotfiles" / "pictures"
    real.mkdir(parents=True)
    link = env.home / "Pictures"
    os.symlink(real, link)
    env.set_pref("$HOME/Pictures")
    rc, out, err = env.run(START, GS_CONTENT="sym")
    assert rc == 0, err
    path = Path(env.status_path())
    assert path.name.startswith("screenrecording-") and path.parent in (link, real), path
    wait_for(lambda: Path(path).exists(), what="clip")
    rc, out, err = env.stop()
    assert rc == 0 and out.strip() == str(path), (rc, out)
    assert (real / path.name).read_bytes() == b"final:raw-sym"
    assert os.path.islink(link)


def case_finalize_failure(env):
    rc, out, err = env.run(START, GS_CONTENT="rawonly")
    assert rc == 0, err
    path = env.status_path()
    wait_for(lambda: Path(path).exists(), what="clip")
    rc, out, err = env.stop(FFMPEG_MODE="fail")
    assert rc == 0, err
    assert out.strip() == path, out
    assert Path(path).read_bytes() == b"raw-rawonly"
    assert not (Path(path).with_name(Path(path).stem + "-processed.mp4")).exists()


def main():
    cases = [
        ("handoff", case_handoff),
        ("taken_names", case_taken_names),
        ("preference_sources", case_preference_sources),
        ("status_read_only", case_status_read_only),
        ("double_start", case_double_start),
        ("failed_start", case_failed_start),
        ("pid_reuse", case_pid_reuse),
        ("symlinked_folder", case_symlinked_folder),
        ("finalize_failure", case_finalize_failure),
    ]
    only = sys.argv[1:]
    failed = []
    for name, case in cases:
        if only and not any(o in name for o in only):
            continue
        try:
            run_case(case)
            print(f"PASS {name}", flush=True)
        except AssertionError as exc:
            failed.append(name)
            print(f"FAIL {name}: {exc}", flush=True)
        except Exception as exc:  # noqa: BLE001
            failed.append(name)
            print(f"ERROR {name}: {type(exc).__name__}: {exc}", flush=True)
    if failed:
        print("FAILED: " + ", ".join(failed))
        sys.exit(1)
    print("all cases passed")


if __name__ == "__main__":
    main()
