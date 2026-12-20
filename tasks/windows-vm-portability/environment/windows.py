import compose


def menu(root, arch):
    if arch != "x86_64":
        return "hidden"
    return "disabled" if (root / "compose.json").exists() else "enabled"


def run(root, arch, kvm, action):
    if arch != "x86_64":
        return "unsupported"
    if not kvm:
        return "need-bios"
    return compose.prepare(root / "compose.json", action)
