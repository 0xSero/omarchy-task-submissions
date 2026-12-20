import json


def defaults():
    service = {
        "image": "windows:11",
        "environment": {
            "VERSION": "11",
            "RAM_SIZE": "4G",
            "CPU_CORES": "2",
            "DISK_SIZE": "64G",
            "ARGUMENTS": "-rtc base=localtime,clock=host,driftfix=slew",
        },
        "devices": ["/dev/kvm"],
        "volumes": ["./storage:/storage"],
    }
    return {"x-guest-arch": "x86_64", "services": {"windows": service}}


def prepare(path, action):
    if path.exists():
        return "reused" if action == "install" else "launched"
    if action == "launch":
        return "not-installed"
    path.write_text(json.dumps(defaults(), indent=2), encoding="utf-8")
    return "installed"
