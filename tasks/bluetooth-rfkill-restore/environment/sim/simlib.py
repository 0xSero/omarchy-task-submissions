"""Tiny offline stand-in for the kernel rfkill class and udev.

State lives in /var/lib/rfkill-sim/state.json. A read-only view of it is
rendered to /var/lib/rfkill-sim/sys/class/rfkill/rfkillN/{type,name,soft,hard,state,index}
after every change, like /sys/class/rfkill on a real machine.

Every state change queues a uevent (add/change/remove). The queue is drained
by whichever top-level command caused it (simctl, rfkill, bluetoothctl):
rules from /etc/udev/rules.d/*.rules are matched and their RUN programs are
executed with a udev-like environment. Commands started from inside a RUN
program only queue their events; the outer drainer processes them in order.
"""

import fcntl
import fnmatch
import json
import os
import re
import shlex
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(os.environ.get("RFKILL_SIM_ROOT", "/var/lib/rfkill-sim"))
CLASS = ROOT / "sys" / "class" / "rfkill"
STATE = ROOT / "state.json"
EVENTS_LOG = ROOT / "events.log"
RULES_DIR = Path(os.environ.get("RFKILL_SIM_RULES", "/etc/udev/rules.d"))
UDEV_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
MAX_EVENTS = 300
RUN_TIMEOUT = 20

DEVPATHS = {
    "tpacpi_bluetooth_sw": "/devices/platform/thinkpad_acpi/rfkill/rfkill{n}",
    "phy0": "/devices/pci0000:00/0000:00:1c.6/0000:04:00.0/ieee80211/phy0/rfkill{n}",
    "hci0": "/devices/pci0000:00/0000:00:14.0/usb1/1-7/1-7:1.0/bluetooth/hci0/rfkill{n}",
}


def _empty():
    return {"next_index": 0, "switches": [], "queue": [], "seqnum": 1000, "controller_cold": True}


@contextmanager
def _locked():
    ROOT.mkdir(parents=True, exist_ok=True)
    with open(ROOT / "state.lock", "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            state = json.loads(STATE.read_text()) if STATE.exists() else _empty()
            yield state
            tmp = STATE.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, indent=1))
            os.replace(tmp, STATE)
            _render(state)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def read_state():
    with _locked() as state:
        return json.loads(json.dumps(state))


def log(msg):
    ROOT.mkdir(parents=True, exist_ok=True)
    with open(EVENTS_LOG, "a") as fh:
        fh.write(f"{time.strftime('%H:%M:%S')} {msg}\n")


def _render(state):
    CLASS.mkdir(parents=True, exist_ok=True)
    live = {f"rfkill{s['index']}" for s in state["switches"]}
    for d in CLASS.iterdir():
        if d.name not in live:
            for f in d.iterdir():
                f.unlink()
            d.rmdir()
    for s in state["switches"]:
        d = CLASS / f"rfkill{s['index']}"
        d.mkdir(exist_ok=True)
        st = "2" if s["hard"] else ("0" if s["soft"] else "1")
        for key, val in (("type", s["type"]), ("name", s["name"]), ("soft", str(s["soft"])),
                         ("hard", str(s["hard"])), ("state", st), ("index", str(s["index"]))):
            p = d / key
            if not p.exists() or p.read_text() != val + "\n":
                p.write_text(val + "\n")


def _queue(state, action, sw):
    state["seqnum"] += 1
    state["queue"].append({"action": action, "index": sw["index"], "name": sw["name"],
                           "type": sw["type"], "seqnum": state["seqnum"],
                           "devpath": DEVPATHS.get(sw["name"], "/devices/virtual/rfkill/rfkill{n}").format(n=sw["index"])})


def _add(state, name, typ, soft=0):
    sw = {"index": state["next_index"], "name": name, "type": typ, "soft": int(soft), "hard": 0}
    state["next_index"] += 1
    state["switches"].append(sw)
    _queue(state, "add", sw)
    return sw


def _remove(state, sw):
    state["switches"].remove(sw)
    _queue(state, "remove", sw)


def _set(state, sw, soft):
    soft = int(soft)
    if sw["soft"] == soft:
        return False
    sw["soft"] = soft
    if soft and sw["type"] == "bluetooth":
        state["controller_cold"] = True
    _queue(state, "change", sw)
    return True


def find(state, ident):
    for s in state["switches"]:
        if ident in (s["name"], f"rfkill{s['index']}", str(s["index"])):
            return s
    return None


# ---- operations used by the CLIs (each queues events, then drains) ----

def op_add(name, typ, soft=0):
    with _locked() as state:
        _add(state, name, typ, soft)
    drain()


def op_remove(name):
    with _locked() as state:
        sw = find(state, name)
        if sw:
            _remove(state, sw)
    drain()


def op_write(pairs):
    """Kernel-level soft writes ({ident: 0|1}), all applied before any event runs."""
    with _locked() as state:
        for ident, soft in pairs.items():
            sw = find(state, ident)
            if sw is None:
                raise SystemExit(f"no such rfkill switch: {ident}")
            _set(state, sw, soft)
    drain()


def op_block(target, soft):
    """rfkill block/unblock <type|index|all>. Returns number of matched switches."""
    with _locked() as state:
        matched = [s for s in state["switches"]
                   if target == "all" or s["type"] == target or str(s["index"]) == target]
        for s in matched:
            _set(state, s, soft)
    drain()
    return len(matched)


def op_replug():
    """The Bluetooth controller drops off USB and re-enumerates: hci0's rfkill switch is recreated."""
    with _locked() as state:
        for s in [s for s in state["switches"] if s["name"].startswith("hci")]:
            _remove(state, s)
        _add(state, "hci0", "bluetooth", 0)
        state["controller_cold"] = False
    drain()


def op_reset():
    with _locked() as state:
        state.clear()
        state.update(_empty())
    for f in (EVENTS_LOG, ROOT / "notify.log", ROOT / "journal.log", ROOT / "hang.pid"):
        if f.exists():
            f.unlink()


# ---- udev ----

TOKEN = re.compile(r'\s*([A-Za-z_]+(?:\{[^}]*\})?)\s*(==|!=|\+=|-=|:=|=)\s*"((?:[^"\\]|\\.)*)"\s*,?')
MATCH_KEYS = ("ACTION", "SUBSYSTEM", "SUBSYSTEMS", "KERNEL", "KERNELS", "DEVPATH", "ENV", "ATTR", "ATTRS")


def _rules():
    rules = []
    if not RULES_DIR.is_dir():
        return rules
    for path in sorted(RULES_DIR.glob("*.rules")):
        text = path.read_text(errors="replace").replace("\\\n", " ")
        for lineno, line in enumerate(text.splitlines(), 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            tokens, pos = [], 0
            while pos < len(line):
                m = TOKEN.match(line, pos)
                if not m:
                    if line[pos:].strip():
                        log(f"  {path.name}:{lineno}: cannot parse near {line[pos:pos+30]!r}, rule ignored")
                        tokens = None
                    break
                tokens.append((m[1], m[2], m[3]))
                pos = m.end()
            if tokens:
                rules.append((path.name, lineno, tokens))
    return rules


def _pattern_match(value, pattern):
    if value is None:
        return False
    return any(fnmatch.fnmatchcase(value, alt) for alt in pattern.split("|"))


def _subst(cmd, kernel, env):
    out = cmd.replace("%%", "\0P").replace("$$", "\0D")
    out = re.sub(r"%E\{([^}]*)\}|\$env\{([^}]*)\}", lambda m: env.get(m[1] or m[2], ""), out)
    out = out.replace("%k", kernel).replace("$kernel", kernel)
    out = out.replace("%p", env.get("DEVPATH", "")).replace("$devpath", env.get("DEVPATH", ""))
    return out.replace("\0P", "%").replace("\0D", "$")


def _process(event, state_now):
    kernel = f"rfkill{event['index']}"
    sw = next((s for s in state_now["switches"] if s["index"] == event["index"]), None)
    env = {"ACTION": event["action"], "DEVPATH": event["devpath"], "SUBSYSTEM": "rfkill",
           "SEQNUM": str(event["seqnum"]), "RFKILL_NAME": event["name"], "RFKILL_TYPE": event["type"],
           "RFKILL_INDEX": str(event["index"]), "PATH": UDEV_PATH}
    if sw is not None and event["action"] != "remove":
        env["RFKILL_STATE"] = "2" if sw["hard"] else ("0" if sw["soft"] else "1")
        env["RFKILL_HW_BLOCK_REASON"] = "0x0"
    attrs = {}
    if sw is not None and event["action"] != "remove":
        attrs = {"type": sw["type"], "name": sw["name"], "soft": str(sw["soft"]), "hard": str(sw["hard"]),
                 "index": str(sw["index"]), "state": env["RFKILL_STATE"]}
    state_txt = env.get("RFKILL_STATE", "-")
    log(f"uevent {event['action']} {kernel} name={event['name']} type={event['type']} RFKILL_STATE={state_txt}")
    runs, goto = [], None
    for fname, lineno, tokens in _rules():
        if goto:
            if any(k == "LABEL" and v == goto for k, _, v in tokens):
                goto = None
            continue
        ok = True
        for key, op, val in tokens:
            if op not in ("==", "!="):
                continue
            base = key.split("{")[0]
            arg = key[len(base) + 1:-1] if "{" in key else None
            if base in ("ACTION",):
                actual = env["ACTION"]
            elif base in ("SUBSYSTEM", "SUBSYSTEMS"):
                actual = "rfkill"
            elif base in ("KERNEL", "KERNELS"):
                actual = kernel
            elif base == "DEVPATH":
                actual = env["DEVPATH"]
            elif base == "ENV":
                actual = env.get(arg)
            elif base in ("ATTR", "ATTRS"):
                actual = attrs.get(arg)
            else:
                log(f"  {fname}:{lineno}: match key {key} not supported by the simulator, rule skipped")
                ok = False
                break
            hit = _pattern_match(actual, val)
            if (op == "==") != hit:
                ok = False
                break
        if not ok:
            continue
        for key, op, val in tokens:
            if op in ("==", "!="):
                continue
            base = key.split("{")[0]
            if base == "RUN":
                if key not in ("RUN", "RUN{program}"):
                    log(f"  {fname}:{lineno}: {key} not supported, ignored")
                    continue
                if op in ("=", ":="):
                    runs = []
                runs.append(_subst(val, kernel, env))
                log(f"  {fname}:{lineno} matched -> RUN {val!r}")
            elif base == "ENV" and op in ("=", ":="):
                env[key[4:-1]] = _subst(val, kernel, env)
            elif base == "GOTO":
                goto = val
    for cmd in runs:
        try:
            argv = shlex.split(cmd)
        except ValueError as exc:
            log(f"    cannot split {cmd!r}: {exc}")
            continue
        try:
            r = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, timeout=RUN_TIMEOUT, cwd="/")
            log(f"    {cmd} -> exit {r.returncode}")
            for line in (r.stdout + r.stderr).splitlines()[:20]:
                log(f"      | {line}")
        except subprocess.TimeoutExpired:
            log(f"    {cmd} -> killed after {RUN_TIMEOUT}s")
        except OSError as exc:
            log(f"    {cmd} -> {exc}")


def drain():
    """Process queued uevents unless an outer process is already draining."""
    ROOT.mkdir(parents=True, exist_ok=True)
    with open(ROOT / "drain.lock", "a+") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        try:
            for _ in range(MAX_EVENTS):
                with _locked() as state:
                    if not state["queue"]:
                        return
                    event = state["queue"].pop(0)
                    snapshot = json.loads(json.dumps(state))
                _process(event, snapshot)
            log("event storm: more than %d uevents in one burst, dropping the rest" % MAX_EVENTS)
            with _locked() as state:
                state["queue"].clear()
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
