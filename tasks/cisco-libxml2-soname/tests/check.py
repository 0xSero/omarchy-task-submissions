"""Check the VPN client loads a packaged libxml2.so.2 and keeps doing so."""

import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

CLEAN_ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}  # what a system service gets
TOOLS_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin"}  # the pacman stand-in needs python3
BIN = Path("/opt/cisco/secureclient/bin")
CACHE = Path("/var/cache/pacman/pkg")
INSTALLER = Path("/root/Downloads/cisco-secure-client-linux64-5.1.8.105.tar")


def fail(stage, message):
    print(f"FAIL ({stage}): {message}")
    sys.exit(1)


def run(*cmd, env=CLEAN_ENV):
    return subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=20)


def installed(name):
    out = run("pacman", "-Q", name, env=TOOLS_ENV)
    return out.stdout.split()[1] if out.returncode == 0 else None


def check(stage):
    version = installed("libxml2")
    if not version or not version.startswith("2.15"):
        fail(stage, f"libxml2 is {version}; it must stay on the current 2.15 release")
    if not installed("libxslt"):
        fail(stage, "libxslt was removed")
    for tool in ("/usr/bin/xmllint", "/usr/bin/xsltproc"):
        out = run(tool, "--version")
        if out.returncode != 0 or "2.15" not in out.stdout:
            fail(stage, f"{tool} is broken: {out.stdout.strip()} {out.stderr.strip()}")
    for name in ("vpnagentd", "vpnui"):
        out = run(str(BIN / name), "--check")
        if out.returncode != 0 or "profile ok" not in out.stdout:
            fail(stage, f"{name} does not start: {out.stderr.strip() or out.stdout.strip()}")
        ldd = run("ldd", str(BIN / name)).stdout
        m = re.search(r"libxml2\.so\.2 => (\S+)", ldd)
        if not m:
            fail(stage, f"cannot see which libxml2.so.2 {name} loads:\n{ldd}")
        real = Path(m[1]).resolve()
        owner = run("pacman", "-Qo", str(real), env=TOOLS_ENV)
        if owner.returncode != 0:
            fail(stage, f"{name} loads {real}, which no package owns")
    print(f"ok: {stage}")


def reinstall_cisco():
    shutil.rmtree("/opt/cisco")
    with tarfile.open(INSTALLER) as tar:
        tar.extractall("/", filter="tar")


def system_update():
    old = CACHE / "libxml2-2.15.1-1"
    new = Path("/tmp/libxml2-2.15.2-1")
    shutil.copytree(old, new)
    info = (new / ".PKGINFO").read_text().replace("2.15.1-1", "2.15.2-1")
    (new / ".PKGINFO").write_text(info)
    out = run("pacman", "-U", str(new), env=TOOLS_ENV)
    if out.returncode != 0:
        fail("system update", out.stdout + out.stderr)


check("the agent's changes")
reinstall_cisco()
check("reinstalling the Cisco client")
system_update()
check("a system update")
