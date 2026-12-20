import json
import os
from pathlib import Path
import shlex
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, "/app")
from windows import menu, run


X86, ARM = "x86_64", "aarch64"
BASE = "-rtc base=localtime,clock=host"
SLEW = BASE + ",driftfix=slew"


def custom(env, arch):
    doc = {
        "services": {
            "windows": {
                "image": "windows:custom",
                "environment": env,
                "volumes": ["./my disk:/storage", "./public:/share:ro"],
                "labels": {"note": SLEW},
            },
            "helper": {"environment": {"ARGUMENTS": BASE}},
        },
        "x-display": ["night", 3],
    }
    if arch is not None:
        doc["x-guest-arch"] = arch
    return doc


def normalize(doc):
    # Quoting is immaterial only inside the managed argument string.
    env = doc["services"]["windows"]["environment"]
    if isinstance(env, dict):
        env["ARGUMENTS"] = shlex.split(env["ARGUMENTS"])
    else:
        for i, item in enumerate(env):
            if item.startswith("ARGUMENTS="):
                env[i] = shlex.split(item.removeprefix("ARGUMENTS="))
    return doc


def snapshot():
    return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns) for p in root.iterdir()}


def unchanged(expected, func, *args):
    if path.exists():
        os.utime(path, (1234567890, 1234567890))
    before = snapshot()
    result = func(root, *args)
    assert result == expected, (func.__name__, args, result, expected)
    assert snapshot() == before, ("unexpected file change", func.__name__, args)


def success(arch, action, status, expected):
    result = run(root, arch, True, action)
    assert result == status, (arch, action, result, status)
    actual = normalize(json.loads(path.read_text(encoding="utf-8")))
    assert actual == normalize(expected), (arch, action, actual, expected)
    assert set(root.iterdir()) == {path, note} and note.read_text() == "keep"
    unchanged("disabled", menu, arch)
    unchanged("launched", run, arch, True, "launch")
    unchanged("reused", run, arch, True, "install")


def migrate(arch, action, before, after, *, legacy=False):
    marker = None if legacy else arch
    path.write_text(json.dumps(custom(before, marker)))
    status = "launched" if action == "launch" else "reused"
    success(arch, action, status, custom(after, marker))


def gates(installed):
    for cpu in ("armv7l", "riscv64", "aarch64-extra", "amd64"):
        unchanged("hidden", menu, cpu)
        for action in ("install", "launch"):
            for kvm in (True, False):
                unchanged("unsupported", run, cpu, kvm, action)
    for arch, hint in ((X86, "need-bios"), (ARM, "need-el2")):
        unchanged("disabled" if installed else "enabled", menu, arch)
        for action in ("install", "launch"):
            unchanged(hint, run, arch, False, action)


with TemporaryDirectory(prefix="vm profile ") as folder:
    root = Path(folder)
    path = root / "compose.json"
    note = root / "notes.txt"
    note.write_text("keep")
    gates(False)
    for arch, rtc in ((X86, SLEW), (ARM, BASE)):
        unchanged("not-installed", run, arch, True, "launch")
        service = {
            "image": "windows:11",
            "environment": {"VERSION": "11", "RAM_SIZE": "4G", "CPU_CORES": "2",
                            "DISK_SIZE": "64G", "ARGUMENTS": rtc},
            "devices": ["/dev/kvm"],
            "volumes": ["./storage:/storage"],
        }
        success(arch, "install", "installed", {"x-guest-arch": arch, "services": {"windows": service}})
        path.unlink()

    prefix = "-name 'Desk -rtc test' -device 'board,driftfix=slew' "
    suffix = " -append 'tag=a b' -serial none"
    extras = {"RAM_SIZE": "9G", "MORE_ARGUMENTS": SLEW}
    migrate(ARM, "launch",
            {**extras, "ARGUMENTS": prefix + SLEW + suffix},
            {**extras, "ARGUMENTS": prefix + BASE + suffix})
    migrate(ARM, "install",
            ["A=1", "ARGUMENTS=-rtc driftfix=none,clock=vm,mode=a=b,driftfix=slew", "NEXT"],
            ["A=1", "ARGUMENTS=-rtc clock=vm,mode=a=b,base=localtime", "NEXT"])
    migrate(X86, "launch",
            ["ARGUMENTS=-rtc base=utc,driftfix=none,offset=2 -nodefaults", "EXTRA=" + BASE],
            ["ARGUMENTS=-rtc base=utc,offset=2,clock=host,driftfix=slew -nodefaults", "EXTRA=" + BASE],
            legacy=True)
    migrate(X86, "install", {"ARGUMENTS": prefix}, {"ARGUMENTS": prefix + SLEW})
    migrate(ARM, "launch", ["OTHER_ARGUMENTS=no", "DISPLAY"],
            ["OTHER_ARGUMENTS=no", "DISPLAY", "ARGUMENTS=" + BASE])
    migrate(X86, "launch", extras, {**extras, "ARGUMENTS": SLEW})
    migrate(ARM, "install", ["ARGUMENTS="], ["ARGUMENTS=" + BASE])

    # Correct user-authored files are not an invitation to reformat JSON or shell words.
    healthy = custom({"ARGUMENTS": ' -name "quiet desk"   -rtc "clock=vm,base=utc" '}, ARM)
    path.write_text(json.dumps(healthy, indent=4))
    unchanged("reused", run, ARM, True, "install")
    unchanged("launched", run, ARM, True, "launch")

    for host, marker in ((ARM, X86), (ARM, None), (X86, ARM), (X86, "other")):
        for doc in (custom({"ARGUMENTS": SLEW}, marker), {"x-guest-arch": marker} if marker else {}):
            path.write_text(json.dumps(doc))
            for action in ("launch", "install"):
                unchanged("foreign-guest", run, host, True, action)

    path.write_text("{broken")
    gates(True)
    malformed = [b"{broken", b"\xff", b"[]", b'{}', b'{"services":{"windows":null}}']
    bad_args = ["-rtc", "-rtc=base=utc", "-rtc base=", "-rtc =host", "-rtc a=b,c",
                "-rtc a=b,", BASE + " " + BASE, "-name 'unterminated", None, 12]
    bad_envs = [None, "ARGUMENTS=", [None], ["ARGUMENTS"], ["ARGUMENTS=", "ARGUMENTS=" + BASE]]
    bad_envs.extend({"ARGUMENTS": arg} for arg in bad_args)
    malformed.extend(json.dumps(custom(env, X86)).encode() for env in bad_envs)
    for data in malformed:
        path.write_bytes(data)
        for action in ("install", "launch"):
            unchanged("invalid", run, X86, True, action)
