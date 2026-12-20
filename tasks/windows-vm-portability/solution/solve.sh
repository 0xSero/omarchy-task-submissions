#!/bin/bash
set -eu
cat > /app/windows.py <<'PY'
import compose


SUPPORTED = {"x86_64", "aarch64"}


def menu(root, arch):
    if arch not in SUPPORTED:
        return "hidden"
    return "disabled" if (root / "compose.json").exists() else "enabled"


def run(root, arch, kvm, action):
    if arch not in SUPPORTED:
        return "unsupported"
    if not kvm:
        return "need-bios" if arch == "x86_64" else "need-el2"
    return compose.prepare(root / "compose.json", arch, action)
PY
cat > /app/compose.py <<'PY'
import json
import shlex


def defaults(arch):
    service = {
        "image": "windows:11",
        "environment": {
            "VERSION": "11",
            "RAM_SIZE": "4G",
            "CPU_CORES": "2",
            "DISK_SIZE": "64G",
            "ARGUMENTS": arguments("", arch),
        },
        "devices": ["/dev/kvm"],
        "volumes": ["./storage:/storage"],
    }
    return {"x-guest-arch": arch, "services": {"windows": service}}


def arguments(raw, arch):
    if not isinstance(raw, str):
        raise ValueError
    words = shlex.split(raw)
    if words.count("-rtc") > 1 or any(word.startswith("-rtc=") for word in words):
        raise ValueError

    fields = []
    names = set()
    at = len(words)
    if "-rtc" in words:
        at = words.index("-rtc")
        if at + 1 == len(words):
            raise ValueError
        for field in words[at + 1].split(","):
            name, _, value = field.partition("=")
            if not name or not value:
                raise ValueError
            if name != "driftfix":
                fields.append(field)
                names.add(name)

    if "base" not in names:
        fields.append("base=localtime")
    if "clock" not in names:
        fields.append("clock=host")
    if arch == "x86_64":
        fields.append("driftfix=slew")

    pair = ["-rtc", ",".join(fields)]
    if words[at:at + 2] == pair:
        return raw
    words[at:at + 2] = pair
    return shlex.join(words)


def update_environment(env, arch):
    if isinstance(env, dict):
        raw = env.get("ARGUMENTS", "")
        updated = arguments(raw, arch)
        if updated == raw:
            return False
        env["ARGUMENTS"] = updated
        return True

    if not isinstance(env, list) or not all(isinstance(item, str) for item in env):
        raise ValueError
    slot = None
    for i, item in enumerate(env):
        key, sep, value = item.partition("=")
        if key == "ARGUMENTS":
            if not sep or slot is not None:
                raise ValueError
            slot = i
            raw = value
    if slot is None:
        env.append("ARGUMENTS=" + arguments("", arch))
        return True
    updated = arguments(raw, arch)
    if updated == raw:
        return False
    env[slot] = "ARGUMENTS=" + updated
    return True


def prepare(path, arch, action):
    if not path.exists():
        if action == "launch":
            return "not-installed"
        path.write_text(json.dumps(defaults(arch), indent=2), encoding="utf-8")
        return "installed"

    try:
        profile = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(profile, dict):
            return "invalid"
        if profile.get("x-guest-arch", "x86_64") != arch:
            return "foreign-guest"
        env = profile["services"]["windows"]["environment"]
        changed = update_environment(env, arch)
    except (ValueError, TypeError, KeyError):
        return "invalid"
    if changed:
        path.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return "reused" if action == "install" else "launched"
PY
