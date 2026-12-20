import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile


START = b"shell: starting UI generation\n"
FATAL = b"Failed to initialize graphics backend for OpenGL.\n"
ARGS = ["panel *", "", "--title=two words"]
SOFTWARE = ("1", "llvmpipe")

# A direct launch consumes one plan entry. Re-exec replaces the interpreter
# but must neither advance the plan nor consume a launcher restart.
CHILD = r"""
import os, signal, sys
from pathlib import Path

trace = Path("launches")
if not os.environ.pop("INTERNAL_EXEC", None):
    with trace.open("a") as f:
        renderer = tuple(os.getenv(k) for k in ("LIBGL_ALWAYS_SOFTWARE", "GALLIUM_DRIVER"))
        print(repr((renderer, os.getenv("QT_QUICK_BACKEND"), sys.argv[1:])), file=f)
    index = len(trace.read_text().splitlines()) - 1
    if index >= len(plan):
        sys.exit(81)
    if plan[index][2]:
        sys.stderr.buffer.write(plan[index][2])
        sys.stderr.buffer.flush()
        os.environ["INTERNAL_EXEC"] = "1"
        os.execv(sys.executable, [sys.executable, "-I", *sys.argv])

index = len(trace.read_text().splitlines()) - 1
status, err, before, out, mode = plan[index]
sys.stdout.buffer.write(out)
sys.stdout.buffer.flush()
sys.stderr.buffer.write(err)
sys.stderr.buffer.flush()
if mode == "ready" and os.read(0, 1) != b"!":
    sys.exit(82)
if mode == "reporter" and os.fork() == 0:
    # Silent writer. The verifier closes stdin only after the launcher exits.
    os.read(0, 1)
    os._exit(0)
if status < 0:
    signal.signal(-status, signal.SIG_DFL)
    os.kill(os.getpid(), -status)
sys.exit(status)
"""


def step(status, err=b"", *, before=b"", out=b"", mode=""):
    return status, err, before, out, mode


def check(label, modes, *plan, initial=(None, None)):
    env = {"PATH": os.environ["PATH"], "QT_QUICK_BACKEND": "original"}
    for key, value in zip(("LIBGL_ALWAYS_SOFTWARE", "GALLIUM_DRIVER"), initial):
        if value is not None:
            env[key] = value
    with tempfile.TemporaryDirectory() as directory:
        child = Path(directory, "desktop shell.py")
        child.write_text(f"plan = {plan!r}\n" + CHILD)
        cmd = ["bash", "/app/launch.sh", sys.executable, "-I", str(child), *ARGS]
        pipe = subprocess.PIPE
        with subprocess.Popen(cmd, cwd=directory, env=env, start_new_session=True,
                              stdin=pipe, stdout=pipe, stderr=pipe) as proc:
            try:
                reply = None
                if plan[0][4] == "ready":
                    if not select.select([proc.stderr], [], [], 5)[0]:
                        raise AssertionError(f"{label}: stderr did not arrive while running")
                    reply = b"!"
                if plan[0][4] == "reporter":
                    proc.wait(timeout=5)
                out, err = proc.communicate(reply, timeout=5)
            except (AssertionError, subprocess.TimeoutExpired) as exc:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise AssertionError(f"{label}: launcher blocked: {exc}") from None

        expected = [repr((initial if m == "N" else SOFTWARE, "original", ARGS)) for m in modes]
        trace = Path(directory, "launches")
        actual = trace.read_text().splitlines() if trace.exists() else []
        assert actual == expected, (label, "launch trace", actual, expected, err[:160])
        status = plan[-1][0]
        assert proc.returncode == (status if status >= 0 else 128 - status), (label, proc.returncode)
        assert out == b"".join(p[3] for p in plan), (label, "stdout changed")
        assert err == b"".join(p[2] + p[1] for p in plan), (label, "stderr changed")


# N = original session environment; S = forced Mesa software rendering.
check("keep fallback after another crash", "NSS",
      step(-signal.SIGUSR1, FATAL + b"saving crash report\n", out=b"143 0\n"),
      step(12, b"plugin crashed\n"), step(0, out=b"ready\xff"))
check("fresh launch and live journal", "N", step(0, b"ready\n", mode="ready"))
check("obsolete generation", "NN", step(23, START + b"unrelated\n", before=FATAL), step(0))
check("near misses and independent attempts", "NNNN",
      step(4, b"warning: " + FATAL + FATAL[:-1] + b"\r\n" + FATAL[:15], out=FATAL),
      step(5, FATAL[15:] + b" " + FATAL + FATAL[:-1] + b" extra\n"),
      step(6, b"\xff" * 70000 + FATAL), step(0), initial=("0", "zink"))
check("final generation and terminal software failure", "NS",
      step(9, START + FATAL[:-1], before=b"first crash\n"),
      step(27, FATAL + b"debug: " + START), initial=("0", "zink"))
check("inherited software", "NN", step(2), step(55, FATAL), initial=("1", "softpipe"))
for stop in (0, -signal.SIGTERM, -signal.SIGINT):
    check(f"intentional stop {stop}", "N", step(stop, FATAL))
check("numeric exits and shared cap", "NNNN",
      step(130), step(143), step(3), step(-signal.SIGUSR1, FATAL))
check("ordinary retries after late switch", "NNSS",
      step(32), step(4, b"x" * 65520 + b"\n" + FATAL), step(19), step(31))
check("inherited stderr", "NS", step(13, FATAL[:-1], mode="reporter"), step(0))
