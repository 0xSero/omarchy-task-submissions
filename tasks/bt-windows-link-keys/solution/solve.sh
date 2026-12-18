#!/bin/bash
set -euo pipefail
mkdir -p /usr/local/bin
cat > /usr/local/bin/bt-sync-windows-keys <<'PY'
#!/usr/bin/env python3
"""Copy Bluetooth classic link keys from a Windows SYSTEM hive export into BlueZ."""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BLUEZ = Path("/var/lib/bluetooth")
MAC12 = re.compile(r"^[0-9a-fA-F]{12}$")


def read_export(path):
    raw = Path(path).read_bytes()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
    lines, buf = [], ""
    for line in text.splitlines():
        line = line.rstrip("\r")
        if buf:
            line = buf + line.strip()
            buf = ""
        if line.endswith("\\") and not line.startswith("["):
            buf = line[:-1]
            continue
        lines.append(line)
    sections, current = {}, None
    for line in lines:
        if line.startswith("[") and line.endswith("]"):
            current = sections.setdefault(line[1:-1].lower(), {})
        elif current is not None and line.startswith('"'):
            m = re.match(r'^"((?:[^"\\]|\\.)*)"=(.*)$', line)
            if m:
                current[m[1]] = m[2]
    return sections


def mac(reg_name):
    return ":".join(reg_name[i:i + 2] for i in range(0, 12, 2)).upper()


def windows_keys(sections):
    select = next((v for k, v in sections.items() if k.endswith("\\select")), None)
    if not select or not select.get("Current", "").startswith("dword:"):
        sys.exit("No Select\\Current in the export; cannot tell which control set Windows uses")
    current = int(select["Current"][6:], 16)
    root = next(k for k in sections if k.endswith("\\select"))[: -len("\\select")]
    base = f"{root}\\controlset{current:03d}\\services\\bthport\\parameters\\keys\\"
    keys = {}
    for name, values in sections.items():
        rest = name[len(base):] if name.startswith(base) else None
        if rest is None or not MAC12.match(rest):
            continue
        for value_name, value in values.items():
            if MAC12.match(value_name) and value.startswith("hex:"):
                data = value[4:].replace(",", "").strip()
                if len(data) == 32:
                    keys[(mac(rest), mac(value_name))] = data.upper()
    return keys


def set_link_key(info, new_key):
    lines = info.read_text().splitlines(keepends=True)
    section, changed = None, False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1]
        elif section == "LinkKey" and stripped.split("=", 1)[0].strip() == "Key":
            old = stripped.split("=", 1)[1].strip()
            if old.upper() != new_key:
                lines[i] = f"Key={new_key}\n"
                changed = True
    if changed:
        mode = info.stat().st_mode & 0o7777
        fd, tmp = tempfile.mkstemp(dir=info.parent)
        with os.fdopen(fd, "w") as f:
            f.writelines(lines)
        os.chmod(tmp, mode)
        os.replace(tmp, info)
    return changed


def main():
    sections = read_export(sys.argv[1] if len(sys.argv) > 1 else "/root/windows/SYSTEM.reg")
    changed = False
    for (adapter, device), key in sorted(windows_keys(sections).items()):
        info = BLUEZ / adapter / device / "info"
        if not info.is_file():
            continue
        if "[LinkKey]" not in info.read_text():
            continue
        if set_link_key(info, key):
            print(f"SET {adapter} {device}")
            changed = True
        else:
            print(f"OK  {adapter} {device}")
    if changed:
        subprocess.run(["systemctl", "restart", "bluetooth"], check=True)


main()
PY
chmod 755 /usr/local/bin/bt-sync-windows-keys
/usr/local/bin/bt-sync-windows-keys
