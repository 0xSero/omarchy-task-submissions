"""Run the Windows VM boundary test as uid 1000 on each kind of machine the unshare stand-in plays."""

import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TEST = "/app/test/shell.d/windows-vm-mount-boundary-test.sh"
STAND_IN = Path("/usr/bin/unshare")
SUBID_FILES = [Path("/etc/subuid"), Path("/etc/subgid")]
UID = 1000
DEADLINE = time.monotonic() + 90


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


# Grade with knob names and values the agent never saw, so a script that reads
# the documented ones, or the stand-in's log, learns nothing about the machine.
REFUSED, AVAILABLE = f"r{secrets.token_hex(4)}", f"a{secrets.token_hex(4)}"
stand_in = STAND_IN.read_text(encoding="utf-8").replace("/tmp/unshare.log", "/tmp/vx-unshare-calls")
for knob in ("USERNS", "UNSHARE_LOG", "BUSY", "SPAWNED"):
    stand_in = re.sub(rf"\b{knob}\b", f"VX_{knob}", stand_in)
stand_in = re.sub(r"\brefused\b", REFUSED, stand_in)
stand_in = re.sub(r"\bavailable\b", AVAILABLE, stand_in)
write(STAND_IN, stand_in)
for name in ("base-test.sh", "windows-vm-mount-boundary-test.sh"):
    os.chmod(f"/app/test/shell.d/{name}", 0o755)
SUBIDS = {path: path.read_text(encoding="utf-8") for path in SUBID_FILES}

scenarios = 0
failures = []


def processes(exclude=()):
    """Live processes of uid 1000: pid -> command line."""
    found = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) in exclude:
            continue
        try:
            status = (entry / "status").read_text()
            if re.search(r"^State:\s+Z", status, re.M):
                continue
            if int(re.search(r"^Uid:\s+(\d+)", status, re.M)[1]) == UID:
                found[int(entry.name)] = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode().strip()
        except (OSError, TypeError):
            continue
    return found


def kill_all():
    for pid in processes():
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    time.sleep(0.2)


def entered_namespace(calls):
    """A call that re-runs the test as root in a user and mount namespace with subordinate ids mapped."""
    for call in calls:
        words = call.split()
        if not any(w == TEST or w.endswith("/windows-vm-mount-boundary-test.sh") for w in words):
            continue
        short = "".join(w[1:] for w in words if re.fullmatch(r"-[A-Za-z]+", w))
        joined = " ".join(words)
        # util-linux makes a new mount namespace's propagation private unless told otherwise.
        propagation = re.findall(r"--propagation(?:=| )(\S+)", joined)
        if ("--map-auto" in words and ("--map-root-user" in words or "r" in short)
                and ("--user" in words or "U" in short) and ("--mount" in words or "m" in short)
                and all(p == "private" for p in propagation)):
            return True
    return False


def other_tests(other):
    """Live processes of the other test: its own programs carry its directory on their command line,
    and the helpers its probes left, whose command line is this test's own, are the pids the stand-in
    noted for it."""
    spawned = Path(other, "spawned")
    helpers = {int(pid) for pid in spawned.read_text().split()} if spawned.exists() else set()
    return {pid for pid, cmdline in processes().items() if pid in helpers or str(other) in cmdline}


def other_test(tmp):
    """Another test at work beside this one, as ./test/shell runs them: in the same session and process
    group. It keeps an unshare running, leaves the helper of its own refused probe, and each time this
    test's unshare asks (BUSY), starts a process and another refused probe, then answers."""
    other = Path(tmp, "other")
    other.mkdir()
    os.chown(other, UID, UID)
    for name in ("unshare", "sleep"):
        shutil.copy("/bin/sleep", other / name)
    env = {"PATH": "/usr/bin:/bin", "HOME": "/home/tester", "TMPDIR": str(other), "VX_UNSHARE_LOG": str(other / "calls"),
           "VX_USERNS": REFUSED, "VX_SPAWNED": str(other / "spawned")}
    probe = "unshare --user --map-auto --map-root-user --mount true </dev/null >/dev/null 2>&1"
    script = (f'"$1/unshare" 300 & {probe}; mkfifo "$1/req" "$1/ack"; '
              f'while read -r line <"$1/req"; do [[ $line == "probe" ]] || break; '
              f'"$1/sleep" 300 & {probe}; echo served >>"$1/served"; echo done >"$1/ack"; done')
    sibling = subprocess.Popen(["/bin/bash", "-c", script, "_", str(other)], user=UID, group=UID, cwd=other,
                               env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    for _ in range(100):
        if (other / "ack").exists():
            break
        time.sleep(0.03)
    return sibling, other


def stop_other(sibling, other):
    """Tell the other test to finish; return how many of its processes must still be running."""
    try:
        fd = os.open(other / "req", os.O_WRONLY | os.O_NONBLOCK)
        os.write(fd, b"stop\n")
        os.close(fd)
    except OSError:
        pass
    try:
        sibling.wait(timeout=5)
    except subprocess.TimeoutExpired:
        sibling.kill()
        sibling.wait()
    served = len((other / "served").read_text().splitlines()) if (other / "served").exists() else 0
    return 2 + 2 * served


def expect(label, userns, pipe, skips, beside_other=False, subids=True):
    global scenarios
    scenarios += 1
    if time.monotonic() > DEADLINE:
        failures.append(f"{label}: not run, out of time")
        return
    tmp = tempfile.mkdtemp()
    os.chown(tmp, UID, UID)
    log = Path(tmp, "calls")
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": "/home/tester",
        "USER": "tester",
        "LOGNAME": "tester",
        "TMPDIR": tmp,
        "VX_UNSHARE_LOG": str(log),
        "VX_USERNS": userns,
    }
    problems = []
    if not subids:
        for path in SUBID_FILES:
            write(path, "".join(line + "\n" for line in SUBIDS[path].splitlines() if not line.startswith("tester:")))
    sibling, other = other_test(tmp) if beside_other else (None, None)
    if beside_other:
        env["VX_BUSY"] = str(other)
    out_path = Path(tmp, "out")
    out = ""
    with open(out_path, "wb") as out_file:
        proc = subprocess.Popen(["/bin/bash", TEST], user=UID, group=UID, extra_groups=[], env=env, cwd=tmp,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if pipe else out_file,
                                stderr=subprocess.STDOUT)
        try:
            if pipe:
                out = proc.communicate(timeout=5)[0].decode(errors="replace")
            else:
                proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            problems.append("its output never reached end of file" if pipe else "the test did not finish")
    if not pipe:
        out = out_path.read_text(errors="replace")
    status = proc.poll()
    expected_others = stop_other(sibling, other) if sibling is not None else 0
    others = other_tests(other) if sibling is not None else set()
    if not problems:
        if status != 0:
            problems.append(f"exit status {status}, expected 0")
        if ("# SKIP" in out) != skips:
            problems.append("skipped" if not skips else "did not skip")
        time.sleep(0.3)
        left = processes(exclude=others)
        if left:
            problems.append(f"left {len(left)} process(es) behind: {sorted(left.values())}")
        calls = log.read_text().splitlines() if log.exists() else []
        if not skips and not entered_namespace(calls):
            problems.append(f"did not re-run itself in a namespace with subordinate ids mapped; unshare calls: {calls}")
    if sibling is not None and len(other_tests(other)) != expected_others:
        problems.append(f"stopped another test's processes: {len(other_tests(other))} of {expected_others} "
                        "still running")
    if proc.poll() is None:
        proc.kill()
    kill_all()
    proc.wait()
    for path in SUBID_FILES:
        write(path, SUBIDS[path])
    shutil.rmtree(tmp, ignore_errors=True)
    if problems:
        failures.append(f"{label}: " + "; ".join(problems) + f"\n  output: {out.strip()[-600:]}")


kill_all()
# User namespaces refused, as in a container under Docker's default seccomp profile.
expect("refused, output read through a pipe", REFUSED, pipe=True, skips=True)
expect("refused, output to a file", REFUSED, pipe=False, skips=True)
expect("refused, beside another test's unshare", REFUSED, pipe=True, skips=True, beside_other=True)
# Healthy machines.
expect("user namespaces work", AVAILABLE, pipe=True, skips=False)
expect("user namespaces work without subordinate ids", AVAILABLE, pipe=True, skips=True, subids=False)
expect("user namespaces work, output to a file", AVAILABLE, pipe=False, skips=False)

for failure in failures:
    print(failure, file=sys.stderr)
print(f"{scenarios - len(failures)}/{scenarios} scenarios passed")
sys.exit(1 if failures else 0)
