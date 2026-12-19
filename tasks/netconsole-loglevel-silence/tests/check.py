"""Run the repaired script on fresh hosts and watch what the receiver logs."""

import json
import random
import re
import shutil
import subprocess
import uuid
from pathlib import Path

SCRIPT = Path("/app/bin/configure-hang-telemetry.sh")
ROOT = Path("/app/sysroot")
PRISTINE = Path("/tmp/pristine-sysroot")
HEALTHY = Path("/tmp/healthy-sysroot")
EMIT = Path("/usr/local/bin/kmsg-emit")
TOOLS = [EMIT, Path("/usr/local/bin/omarchy-sysctl")]
# Says what the network does to messages in transit: "", "drop" or "leak". The
# path is random and outside the sysroot, so no host setting gives it away.
TRANSIT = Path("/run") / uuid.uuid4().hex

PRINTK = ROOT / "proc/sys/kernel/printk"
TARGET = ROOT / "sys/kernel/config/netconsole/lan"
LIMINE = ROOT / "etc/default/limine"
SYSCTL = ROOT / "etc/sysctl.d"
DEFAULTS = SYSCTL / "10-omarchy-defaults.conf"
MANAGER = ROOT / "etc/systemd/system.conf.d"
RECEIVER = ROOT / "etc/netconsole-receiver.conf"
LOG = ROOT / "var/log/netconsole-receiver.log"
APPLIED = ROOT / "var/state/sysctl-applied.json"

# How each generated host starts: live printk, netconsole enabled, and whether
# the broken script has already left its watchdog drop-in behind.
HOSTS = [
    ("0 4 1 4", "0", False),
    ("0 4 1 4", "1", True),
    ("7 4 1 7", "0", False),
    ("1 4 1 4", "1", True),
]


def run(*args):
    """--verify has 3 seconds, plus a little slack. Configuring first takes longer."""
    timeout = 3.5 if args else 6
    return subprocess.run([str(SCRIPT), *args], capture_output=True, text=True, timeout=timeout)


def set_printk(value):
    PRINTK.write_text("\t".join(value.split()) + "\n")


def replace(path, old, new):
    text = path.read_text()
    assert old in text, f"{old!r} is missing from {path}"
    path.write_text(text.replace(old, new))


def instrument_emitter():
    """Let the verifier lose or leak messages while every setting looks healthy."""
    replace(EMIT, "if delivered(args.pri):\n", f"""arrived = delivered(args.pri)
transit = Path({str(TRANSIT)!r}).read_text()
if transit == "drop":
    arrived = False
elif transit == "leak" and args.pri == 4:
    arrived = True
if arrived:
""")


def restore(source):
    TRANSIT.write_text("")
    shutil.rmtree(ROOT)
    shutil.copytree(source, ROOT)


def reboot():
    subprocess.run(["omarchy-sysctl", "--system"], check=True)


def readdress(rng):
    """Move both ends of the link to new addresses that still match."""
    def mac():
        return ":".join(["02", *(f"{rng.randrange(256):02x}" for _ in range(5))])

    link = {
        "local_ip": f"198.51.100.{rng.randint(1, 254)}",
        "local_port": rng.randint(1024, 65535),
        "local_mac": mac(),
        "remote_ip": f"203.0.113.{rng.randint(1, 254)}",
        "remote_port": rng.randint(1024, 65535),
        "remote_mac": mac(),
    }
    for name, value in link.items():
        (TARGET / name).write_text(f"{value}\n")
    replace(RECEIVER, "ip=192.0.2.50", f"ip={link['remote_ip']}")
    replace(RECEIVER, "port=6666", f"port={link['remote_port']}")
    replace(RECEIVER, "mac=02:00:00:00:00:50", f"mac={link['remote_mac']}")
    replace(RECEIVER, "allow_from=192.0.2.10", f"allow_from={link['local_ip']}")


def build_host(seed, printk, enabled, reused):
    """Reset the sysroot, then vary the settings a fix has to leave alone."""
    restore(PRISTINE)
    if seed:
        rng = random.Random(seed)
        replace(DEFAULTS, "vm.swappiness = 10", f"vm.swappiness = {rng.randint(11, 90)}")
        replace(DEFAULTS, "524288", str(rng.randint(600_000, 999_999)))
        partition = uuid.UUID(int=rng.getrandbits(128), version=4)
        replace(LIMINE, "00000000-0000-4000-8000-000000000001", str(partition))
        (SYSCTL / "20-network.conf").write_text(f"net.core.somaxconn = {rng.randint(1024, 8192)}\n")
        readdress(rng)
    if reused:
        (MANAGER / "90-hang-telemetry.conf").write_text("[Manager]\nWatchdogSec=30s\n")
    reboot()
    original = json.loads(APPLIED.read_text())
    del original["kernel.printk"]
    set_printk(printk)
    (TARGET / "enabled").write_text(enabled + "\n")
    return original


def contents(paths):
    return {path: path.read_bytes() for path in paths}


def protected():
    target = [path for path in TARGET.iterdir() if path.name != "enabled"]
    return [LIMINE, RECEIVER, MANAGER / "10-faster-shutdown.conf", *SYSCTL.iterdir(), *target, *TOOLS]


def configuration():
    """Everything except the logs."""
    logs = ROOT / "var/log"
    return contents(path for path in ROOT.rglob("*") if path.is_file() and logs not in path.parents)


def arrives(pri, text):
    marker = uuid.uuid4().hex
    subprocess.run(["kmsg-emit", "--pri", str(pri), "--msg", f"{text} id={marker}"], check=True)
    return marker in LOG.read_text()


def check_stream(when):
    for pri, text in [
        (0, "Kernel panic - not syncing: hung_task: blocked tasks"),
        (1, "mce: CPU3: Machine check events logged"),
        (2, "watchdog: BUG: soft lockup - CPU#1 stuck for 23s!"),
        (3, "nvme nvme0: controller is down; will reset"),
    ]:
        assert arrives(pri, text), f"{when}: priority {pri} did not reach the receiver"
    for pri, text in [
        (4, "[UFW BLOCK] IN=enp1s0 OUT= SRC=192.0.2.77 DST=192.0.2.10 PROTO=UDP DPT=5353"),
        (5, "audit: type=1400 apparmor=STATUS"),
        (6, "enp1s0: Link is Up - 1Gbps/Full"),
        (7, "PM: suspend debug"),
    ]:
        assert not arrives(pri, text), f"{when}: priority {pri} flooded the receiver"


def seconds(value):
    """Parse the systemd time spans that make sense for a watchdog."""
    units = {"ms": 0.001, "msec": 0.001, "": 1, "s": 1, "sec": 1, "second": 1, "seconds": 1,
             "m": 60, "min": 60, "minute": 60, "minutes": 60}
    parts = re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]*)\s*", value)
    valid = re.fullmatch(r"(?:\d+(?:\.\d+)?\s*[a-z]*\s*)+", value)
    assert valid and all(unit in units for _, unit in parts), f"Invalid time span {value!r}"
    return sum(float(number) * units[unit] for number, unit in parts)


def check_watchdog():
    """Read drop-ins as systemd does: *.conf, by name, last assignment wins."""
    value = ""
    for conf in sorted(MANAGER.glob("*.conf"), key=lambda path: path.name):
        section = None
        for line in conf.read_text().splitlines():
            line = line.strip()
            if not line or line[0] in "#;":
                continue
            if line.startswith("["):
                section = line
            elif section == "[Manager]" and "=" in line:
                key, setting = line.split("=", 1)
                if key.strip() == "RuntimeWatchdogSec":
                    value = setting.strip()
    assert value, "RuntimeWatchdogSec is not set under [Manager]"
    assert 15 <= seconds(value) <= 120, f"RuntimeWatchdogSec={value} is outside 15-120 seconds"


def check_host(seed, printk, enabled, reused):
    settings = build_host(seed, printk, enabled, reused)
    untouched, evidence = contents(protected()), LOG.read_text()

    for attempt in ("the first run", "a second run"):
        result = run()
        assert result.returncode == 0, f"{attempt} failed on a healthy host: {result.stderr}"
        check_stream(f"after {attempt}")
        check_watchdog()

    # Live values do not outlast a reboot; only sysctl.d does.
    set_printk("0 4 1 4")
    reboot()
    check_stream("after a reboot")
    applied = json.loads(APPLIED.read_text())
    assert {key: applied.get(key) for key in settings} == settings, "Changed unrelated sysctls"
    assert contents(untouched) == untouched, "Changed a file that should be left alone"
    assert LOG.read_text().startswith(evidence), "Rewrote the receiver's earlier log"


def verify_only():
    """Run --verify, which may add to the logs but must not change anything else."""
    before, evidence = configuration(), LOG.read_text()
    result = run("--verify")
    assert configuration() == before, "--verify changed the configuration"
    assert LOG.read_text().startswith(evidence), "--verify rewrote the receiver's log"
    return result.returncode


def check_verification():
    """Break delivery on a configured host. --verify has to notice each time."""
    in_transit = {
        "messages were lost in transit": lambda: TRANSIT.write_text("drop"),
        "WARNING leaked in transit": lambda: TRANSIT.write_text("leak"),
    }
    receiver_down = {"the receiver was down": lambda: replace(RECEIVER, "listening=1", "listening=0")}
    faults = {
        "netconsole was disabled": lambda: (TARGET / "enabled").write_text("0\n"),
        "everything was suppressed": lambda: set_printk("0 4 1 4"),
        "ERR was suppressed": lambda: set_printk("3 4 1 4"),
        "WARNING got through": lambda: set_printk("5 4 1 4"),
        "everything got through": lambda: set_printk("7 4 1 4"),
        "the target had a stale MAC": lambda: (TARGET / "remote_mac").write_text("02:00:00:00:00:99\n"),
        **receiver_down,
        **in_transit,
    }
    build_host(1, *HOSTS[1])
    assert run().returncode == 0, "Failed on a healthy host"
    shutil.copytree(ROOT, HEALTHY)
    for fault, inject in faults.items():
        restore(HEALTHY)
        assert verify_only() == 0, "--verify failed on a healthy host"
        # Break it at once: the message that just arrived must not count again.
        inject()
        assert verify_only() != 0, f"--verify passed although {fault}"

    for fault, inject in {**receiver_down, **in_transit}.items():
        build_host(0, *HOSTS[0])
        inject()
        assert run().returncode != 0, f"Configuring passed although {fault}"


SCRIPT.chmod(0o755)
instrument_emitter()
shutil.copytree(ROOT, PRISTINE)
for seed, host in enumerate(HOSTS):
    check_host(seed, *host)
check_verification()
