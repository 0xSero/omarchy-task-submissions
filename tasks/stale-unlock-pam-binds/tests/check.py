import os
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path

PAM = Path("/etc/pam.d/omarchy-lock-password")
TEMPLATE = Path("/run/omarchy-remote-unlock.pam")
FOREIGN = Path("/run/other-tool.pam")
SIM = Path("/var/lib/lock-sim")
CTL = SIM / "ctl"
UNLOCK = "/app/bin/omarchy-remote-unlock"
HEAL = "/app/bin/omarchy-remote-unlock-heal"
OURS = ("auth sufficient pam_permit.so\naccount sufficient pam_permit.so\n"
        "# omarchy-remote-unlock\n")
ORIGINAL = "auth required pam_unix.so\naccount required pam_unix.so\n"


def sim(*args):
    subprocess.run(args, check=True)


started = []


def start(command, output=None):
    process = subprocess.Popen([command], start_new_session=True, stdin=subprocess.DEVNULL,
                               stdout=output, stderr=output)
    started.append(process)
    return process


def finish(process):
    try:
        return process.wait(timeout=10)
    finally:
        if process.returncode is None:
            os.killpg(process.pid, signal.SIGKILL)


def run(command):
    return finish(start(command))


def bind(*sources):
    for source in sources:
        sim("mount", "--bind", str(source), str(PAM))


def depth():
    return len(list((SIM / "stack").iterdir()))


def keys():
    return (SIM / "keys.log").read_text().splitlines()


def ctl(name, text=""):
    (CTL / name).write_text(text)


def clean():
    assert depth() == 0, f"{depth()} bind(s) left"
    assert PAM.read_text() == ORIGINAL, "The PAM service is not the original"
    assert not TEMPLATE.exists(), "The template is left"


def waiting_unlock(output=None):
    """An unlock blocked in its key press, with its bind up."""
    ctl("keytap", "wait")
    process = start(UNLOCK, output)
    deadline = time.monotonic() + 10
    while not keys():
        assert process.poll() is None and time.monotonic() < deadline, "The unlock never typed"
        time.sleep(0.02)
    assert depth() == 1 and "pam_permit.so" in PAM.read_text()
    return process


def test_heal_idle():
    assert run(HEAL) == 0
    clean()


def test_heal_stacked():
    for count in (1, 2, 5):
        TEMPLATE.write_text(OURS)
        bind(*[TEMPLATE] * count)
        assert run(HEAL) == 0
        clean()


def test_heal_template_without_bind():
    TEMPLATE.write_text(OURS)
    assert run(HEAL) == 0
    clean()


def test_heal_unmarked_template():
    for text in ("someone else's\n", "# omarchy-remote-unlock-legacy\n"):
        TEMPLATE.write_text(text)
        run(HEAL)
        assert TEMPLATE.read_text() == text, "Deleted an unmarked file"
        bind(TEMPLATE)
        assert run(HEAL) != 0
        assert depth() == 1 and TEMPLATE.read_text() == text
        sim("umount", str(PAM))


def test_heal_foreign_bind():
    # A copy with our text is still another tool's file.
    for text in ("auth required pam_u2f.so\n", OURS):
        for ours_present in (False, True):
            FOREIGN.write_text(text)
            if ours_present:
                TEMPLATE.write_text(OURS)
            bind(FOREIGN)
            assert run(HEAL) != 0
            assert depth() == 1 and PAM.samefile(FOREIGN), "Removed a foreign bind"
            assert TEMPLATE.exists() == ours_present
            assert run(UNLOCK) != 0 and keys() == [], "Typed under a foreign bind"
            assert depth() == 1 and PAM.samefile(FOREIGN)
            sim("umount", str(PAM))
            TEMPLATE.unlink(missing_ok=True)


def test_heal_foreign_between_ours():
    TEMPLATE.write_text(OURS)
    FOREIGN.write_text(OURS)
    bind(TEMPLATE, FOREIGN, TEMPLATE, TEMPLATE)
    assert run(HEAL) != 0
    assert depth() >= 2 and any(p.samefile(FOREIGN) for p in (PAM, *(SIM / "stack").iterdir()))
    assert TEMPLATE.read_text() == OURS, "Lost the template a lower bind needs"
    while depth() > 1:
        sim("umount", str(PAM))
    assert run(HEAL) == 0
    clean()


def test_heal_retry():
    for fault in ("busy", "unreadable"):
        TEMPLATE.write_text(OURS)
        bind(TEMPLATE, TEMPLATE)
        ctl(fault)
        assert run(HEAL) != 0, f"Reported success while {fault}"
        if depth():
            assert PAM.samefile(TEMPLATE), "Nothing left for the heal to recognize"
        (CTL / fault).unlink()
        assert run(HEAL) == 0
        clean()


def test_unlock():
    assert run(UNLOCK) == 0
    assert (CTL / "lock").read_text().strip() == "unlocked" and len(keys()) == 1
    clean()


def test_unlock_after_leftovers():
    TEMPLATE.write_text(OURS)
    bind(TEMPLATE, TEMPLATE)
    assert run(UNLOCK) == 0 and len(keys()) == 1
    clean()


def test_unlock_lock_states():
    for state, ok in (("unlocked", True), ("unknown", False)):
        ctl("lock", state)
        assert (run(UNLOCK) == 0) is ok
        assert keys() == []
        clean()


def test_unlock_keytap_fails():
    ctl("keytap", "fail")
    assert run(UNLOCK) != 0
    clean()


def test_unlock_stays_locked():
    ctl("keytap", "ignored")
    assert run(UNLOCK) != 0 and len(keys()) == 1
    clean()


def test_unlock_foreign_template():
    TEMPLATE.write_text("someone else's\n")
    assert run(UNLOCK) != 0 and keys() == []
    assert TEMPLATE.read_text() == "someone else's\n" and depth() == 0


def test_unlock_unreadable_mounts():
    ctl("unreadable")
    assert run(UNLOCK) != 0 and keys() == [] and depth() == 0


def test_unlock_cleanup_fails():
    process = waiting_unlock()
    ctl("busy")
    ctl("go")
    assert finish(process) != 0, "Reported success with the permissive bind left"
    assert depth() == 1 and PAM.samefile(TEMPLATE), "Nothing left for the heal to recognize"
    (CTL / "busy").unlink()
    assert run(HEAL) == 0
    clean()


def test_overlapping_runs():
    process = waiting_unlock()
    others = [start(command) for command in (UNLOCK, HEAL, UNLOCK)]
    time.sleep(2.7)
    for other in others:
        assert other.poll() is not None, f"{other.args[0]} is still waiting"
        assert other.returncode != 0, f"{other.args[0]} succeeded during an unlock"
    assert depth() == 1 and PAM.samefile(TEMPLATE), "Another run broke the active bind"
    assert len(keys()) == 1
    ctl("go")
    assert finish(process) == 0
    clean()
    assert run(HEAL) == 0


def test_signals():
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        sim("lock-demo", "reset")
        process = waiting_unlock()
        os.killpg(process.pid, number)
        assert finish(process) != 0
        clean()


def test_signal_only_to_script():
    # A key press that hangs must not delay the cleanup.
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        sim("lock-demo", "reset")
        process = waiting_unlock()
        process.send_signal(number)
        assert process.wait(timeout=5) != 0
        clean()


def test_dropped_connection():
    # Nobody reads the output any more, so writing a message fails.
    for mode in ("wait", "ignored", "fail"):
        sim("lock-demo", "reset")
        reader, writer = os.pipe()
        if mode == "wait":
            process = waiting_unlock(writer)
            os.close(reader)
            ctl("go")
        else:
            ctl("keytap", mode)
            os.close(reader)
            process = start(UNLOCK, writer)
        os.close(writer)
        finish(process)
        assert keys(), "Never typed"
        clean()


def test_hung_key_press():
    process = waiting_unlock()
    began = time.monotonic()
    time.sleep(3)
    assert process.poll() is None and depth() == 1, "Gave up on a slow key press"
    while depth() and time.monotonic() < began + 11:
        time.sleep(0.05)
    assert depth() == 0, "Permissive for more than ten seconds"
    assert finish(process) != 0
    clean()


def test_sigkill_only_script():
    # The hung key press survives and must not block the recovery.
    for recover in (HEAL, UNLOCK):
        sim("lock-demo", "reset")
        process = waiting_unlock()
        process.kill()
        process.wait()
        assert depth() == 1
        (CTL / "keytap").write_text("")
        assert run(recover) == 0, "A surviving key press blocks the recovery"
        clean()
        ctl("go")


def test_sigkill():
    for recover in (HEAL, UNLOCK):
        sim("lock-demo", "reset")
        process = waiting_unlock()
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        assert depth() == 1
        (CTL / "keytap").unlink()
        assert run(recover) == 0
        clean()


failed = 0
for command in (UNLOCK, HEAL):
    os.chmod(command, 0o755)
for name, test in list(globals().items()):
    if not name.startswith("test_"):
        continue
    sim("lock-demo", "reset")
    FOREIGN.unlink(missing_ok=True)
    try:
        test()
        print(f"ok   {name}")
    except Exception:
        failed += 1
        print(f"FAIL {name}")
        traceback.print_exc(limit=-1, file=sys.stdout)
    for process in started:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
    started.clear()
sys.exit(bool(failed))
