import json
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, "/app")
from machine import Machine


# Use a new interpreter for each entry point, including retries.
if len(sys.argv) > 1:
    import hook
    import policy

    root, operation, mode, fail = sys.argv[1:]
    host = Machine(root, fail)
    if operation in ("prepare", "finish"):
        result = getattr(hook, operation)(host, mode)
    else:
        result = getattr(policy, operation)(host)
    print("\n" + json.dumps([result, host.calls]))
    sys.exit(0)


IMAGE = "/pool/nap.1"
SPARE = "/pool/napX1"
OTHER = (
    f"  # {IMAGE} none swap defaults 0 0\n\n"
    f"{IMAGE}.old none swap defaults 0 0\n"
    f"{IMAGE} /archive ext4 defaults 0 0\n"
    f"{SPARE} none swap defaults,pri=7 0 0\n"
)
LEFT = OTHER + f" \t{IMAGE}\tnone  swap\t"
RIGHT = "   0\t0  # keep auto in this comment\n\n"
FLAGS = ["defaults", "pri=3", "x-note=auto", "nofail"]
LEGACY = LEFT + "defaults,auto,pri=3,x-note=auto,nofail" + RIGHT
READY = LEFT + "noauto,pri=3" + RIGHT
PARTS = ("hook", "bypass")
ON = f"swapon {IMAGE}"
OFF = f"swapoff {IMAGE}"


@contextmanager
def fixture(table=READY, *, target=IMAGE, image=True, active=False, parts=PARTS):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "run").mkdir()
        (root / "fstab").write_text(table)
        (root / "resume").write_text(target + "\n")
        if image:
            (root / "image").touch()
        for part in parts:
            (root / part).touch()
        live = {"/ram/zram0": 1, SPARE: 2, IMAGE + ".old": 3}
        if active:
            live[IMAGE] = 4
        (root / "swaps.json").write_text(json.dumps({"serial": 4, "active": live}))
        yield root


def call(root, operation, ok, *expected, mode="hibernate", fail=""):
    context = f"{operation} ({mode}, fault={fail or 'none'})"
    host = Machine(root)
    table = (root / "fstab").read_bytes()
    installed = {part for part in PARTS if host.installed(part)}
    live = json.loads((root / "swaps.json").read_text())["active"]
    output = subprocess.check_output(
        [sys.executable, "-I", __file__, root, operation, mode, fail], text=True
    )
    result, calls = json.loads(output.splitlines()[-1])
    assert result is ok, f"{context}: expected {ok}, got {result!r}"
    assert calls == list(expected), f"{context}: expected actions {expected}, got {calls}"

    completed = expected[:-1] if fail else expected
    if "fstab" not in completed:
        assert (root / "fstab").read_bytes() == table, f"{context}: unexpected fstab edit"
    installed.update(set(PARTS).intersection(completed))
    assert {p for p in PARTS if host.installed(p)} == installed, f"{context}: wrong installed parts"
    current = json.loads((root / "swaps.json").read_text())["active"]
    if ON in completed:
        assert IMAGE in current, f"{context}: no active image"
        del current[IMAGE]
    if OFF in completed:
        del live[IMAGE]
    assert live == current, f"{context}: unexpected active swap set or activation changed"


def converted(root):
    # A new noauto can go anywhere among the original non-boot options.
    table = Machine(root).fstab
    assert any(
        table == LEFT + ",".join(FLAGS[:i] + ["noauto"] + FLAGS[i:]) + RIGHT
        for i in range(len(FLAGS) + 1)
    ), "Expected only the image's boot options to change, preserving formatting and other flags"


# The first boot may still be paging to the image. Interrupt each migration step.
with fixture(LEGACY, active=True, parts=()) as root:
    call(root, "available", True)
    call(root, "setup", False, "hook", fail="hook")
    call(root, "setup", False, "hook", "bypass", fail="bypass")
    call(root, "setup", False, "bypass", "fstab", fail="fstab")
    call(root, "setup", True, "fstab")
    converted(root)
    call(root, "setup", True)
    call(root, "prepare", True)
    call(root, "finish", True)

for flags in ("defaults,pri=3,x-note=auto,nofail", "noauto,defaults,pri=3,auto,x-note=auto,noauto,nofail"):
    with fixture(LEFT + flags + RIGHT, parts=()) as root:
        call(root, "available", True)
        call(root, "setup", True, "hook", "bypass", "fstab")
        converted(root)
        call(root, "setup", True)

with fixture("/batch/slot[2] swap swap auto 0 0", target="/batch/slot[2]") as root:
    call(root, "setup", True, "fstab")
    assert Machine(root).fstab == "/batch/slot[2] swap swap noauto 0 0", "Changed an unterminated row"

for missing in PARTS:
    with fixture(parts=set(PARTS) - {missing}) as root:
        call(root, "available", True)
        call(root, "prepare", False)
        call(root, "setup", True, missing)
        call(root, "setup", True)

for invalid in ({"target": ""}, {"image": False}, {"table": OTHER},
                {"table": READY + f"{IMAGE} none swap defaults 0 0\n"}):
    with fixture(active=True, **invalid) as root:
        call(root, "available", False)
        call(root, "setup", False)
        call(root, "prepare", False)

for mode in ("hibernate", "hybrid-sleep", "suspend-then-hibernate"):
    with fixture() as root:
        call(root, "available", True)
        call(root, "prepare", True, mode="suspend")
        call(root, "prepare", True, ON, mode=mode)
        call(root, "prepare", True, mode=mode)
        call(root, "finish", True, mode="suspend")
        call(root, "finish", True, OFF, mode=mode)
        call(root, "finish", True, mode=mode)
        Machine(root).swapon(IMAGE)
        call(root, "prepare", True, mode=mode)
        call(root, "finish", True, mode=mode)

with fixture() as root:
    call(root, "prepare", False, ON, fail="swapon")
    Machine(root).swapon(IMAGE)
    call(root, "finish", True)
    Machine(root).swapoff(IMAGE)
    call(root, "prepare", False, ON, fail="swapon")
    call(root, "prepare", True, ON)
    (root / "resume").write_text(SPARE)
    (root / "image").unlink()
    call(root, "finish", False, OFF, fail="swapoff")
    call(root, "finish", True, OFF)
    call(root, "finish", True)

# An operator can retire or replace the activation before the post-sleep job.
for replace in (False, True):
    with fixture() as root:
        call(root, "prepare", True, ON)
        Machine(root).swapoff(IMAGE)
        if replace:
            Machine(root).swapon(IMAGE)
        call(root, "finish", True)
