"""Verify the boot menu shows Windows and survives limine-update and migrations."""

import re
import subprocess
import sys
from pathlib import Path

CONF = Path("/boot/limine.conf")
MIGRATION = "/usr/share/omarchy/migrations/1791898365.sh"
WINDOWS_EFI = "boot():/efi/microsoft/boot/bootmgfw.efi"
CMDLINE = ("cryptdevice=UUID=0f3c1e52-7a1d-4c2e-9b1a-2d4c5e6f7a8b:root root=/dev/mapper/root "
           "zswap.enabled=0 rootflags=subvol=@ rw rootfstype=btrfs quiet splash")
KEPT_OPTIONS = {
    "default_entry": "2",
    "interface_branding": "Omarchy Bootloader",
    "interface_branding_color": "2",
    "hash_mismatch_panic": "no",
    "term_background": "1a1b26",
    "backdrop": "1a1b26",
}


def fail(stage, message):
    print(f"FAIL after {stage}: {message}")
    print(CONF.read_text() if CONF.exists() else "(no limine.conf)")
    sys.exit(1)


def parse(text):
    options, entries = {}, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        heading = re.match(r"^(/+)(\+?)(.*)$", line)
        if heading:
            entries.append({"depth": len(heading[1]), "title": heading[3].strip(), "props": {}})
            continue
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key, value = key.strip().lower(), value.strip()
        if entries:
            entries[-1]["props"][key] = value
        else:
            options[key] = value
    return options, entries


def run(stage, *cmd):
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        fail(stage, f"{' '.join(cmd)} exited {result.returncode}: {result.stderr.strip()}")


def check(stage, kernels=("linux",)):
    if not CONF.is_file():
        fail(stage, "limine.conf is missing")
    options, entries = parse(CONF.read_text())

    if options.get("quiet", "no").lower() not in ("no", "false"):
        fail(stage, "the menu is hidden (quiet)")
    timeout = options.get("timeout", "5")
    if not timeout.isdigit() or not 3 <= int(timeout) <= 30:
        fail(stage, f"timeout {timeout!r} is not between 3 and 30 seconds")
    for key, value in KEPT_OPTIONS.items():
        if options.get(key) != value:
            fail(stage, f"global option {key} changed to {options.get(key)!r}")

    windows = [e for e in entries if e["props"].get("protocol", "").lower() == "efi"
               and e["props"].get("path", "").lower() == WINDOWS_EFI]
    if len(windows) != 1:
        fail(stage, f"expected one Windows Boot Manager entry, found {len(windows)}")
    if windows[0]["depth"] != 1:
        fail(stage, "Windows entry is nested inside another entry")

    if not entries or entries[0]["depth"] != 1 or entries[0]["title"] != "Omarchy":
        fail(stage, "the Omarchy entries are no longer first, so default_entry no longer starts Omarchy")
    linux = {e["title"]: e["props"] for e in entries if e["props"].get("protocol") == "linux"}
    if entries[1]["props"].get("protocol") != "linux":
        fail(stage, "entry 2 (the default) is not an Omarchy kernel")
    for name in kernels:
        props = linux.get(name)
        if props is None:
            fail(stage, f"kernel entry {name} is missing")
        if props.get("kernel_path") != f"boot():/vmlinuz-{name}":
            fail(stage, f"kernel entry {name} has the wrong kernel_path")
        if props.get("module_path") != f"boot():/initramfs-{name}.img":
            fail(stage, f"kernel entry {name} has the wrong module_path")
        if props.get("cmdline") != CMDLINE:
            fail(stage, f"kernel entry {name} has a changed cmdline: {props.get('cmdline')!r}")
    print(f"ok: {stage}")


check("the agent's changes")

run("a kernel update", "limine-update")
check("a kernel update")

Path("/boot/vmlinuz-linux-lts").write_text("fake lts kernel\n")
Path("/boot/initramfs-linux-lts.img").write_text("fake lts initramfs\n")
run("installing linux-lts", "limine-update")
check("installing linux-lts", kernels=("linux", "linux-lts"))

run("migrations running again", "bash", MIGRATION)
check("migrations running again", kernels=("linux", "linux-lts"))

run("another kernel update", "limine-update")
check("another kernel update", kernels=("linux", "linux-lts"))
