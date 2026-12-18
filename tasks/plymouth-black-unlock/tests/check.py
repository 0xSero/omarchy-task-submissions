"""Verify the unlock screen stays black across omarchy-settings updates."""

import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

CACHE = Path("/var/cache/pacman/pkg")
BASE = CACHE / "omarchy-settings-4.5.0-1"
NEW = Path(tempfile.mkdtemp(prefix="pkgs-"))
IMAGES = ("logo.png", "entry.png", "lock.png", "bullet.png")
COLOR_LINE = re.compile(r"^\s*(Window\.SetBackground(Top|Bottom)Color\s*\(|prompt_text_color\s*=)")
SCRIPTS = ("usr/share/omarchy/default/plymouth/omarchy.script",
           "usr/share/plymouth/themes/omarchy/omarchy.script")


def fail(stage, message):
    print(f"FAIL after {stage}: {message}")
    sys.exit(1)


def release(version, previous, script_edit, note):
    """Build a newer omarchy-settings: a script change, new images, new NEWS."""
    pkg = NEW / f"omarchy-settings-{version}"
    shutil.copytree(previous, pkg)
    info = (pkg / ".PKGINFO").read_text()
    (pkg / ".PKGINFO").write_text(re.sub(r"pkgver = .*", f"pkgver = {version}", info))
    for rel in SCRIPTS:
        path = pkg / rel
        text = path.read_text()
        old, new = script_edit
        assert old in text
        path.write_text(text.replace(old, new))
    for folder in ("usr/share/omarchy/default/plymouth", "usr/share/plymouth/themes/omarchy"):
        for name in IMAGES:
            (pkg / folder / name).write_text(f"PNG placeholder: {name} (omarchy-settings {version})\n")
    news = pkg / "usr/share/doc/omarchy-settings/NEWS"
    news.write_text(f"omarchy-settings {version}\n  * {note}\n\n" + news.read_text())
    return pkg


def statements(script):
    kept = []
    for line in script.splitlines():
        line = line.split("#", 1)[0].strip()
        if line and not COLOR_LINE.match(line):
            kept.append(re.sub(r"\s+", " ", line))
    return kept


def color(script, pattern, stage, what):
    found = re.findall(pattern, script, re.M)
    if not found:
        fail(stage, f"{what} is not set in the boot theme script")
    values = []
    for group in found:
        parts = [p.strip() for p in group.split(",")]
        if len(parts) != 3:
            fail(stage, f"cannot read {what}: {group!r}")
        try:
            values.append(tuple(float(p) for p in parts))
        except ValueError:
            fail(stage, f"cannot read {what}: {group!r}")
    return values


def check(stage, pkg):
    image = Path("/boot/initramfs-linux.img")
    if not image.is_file():
        fail(stage, "there is no initramfs")
    root = Path(tempfile.mkdtemp(prefix="initramfs-"))
    with tarfile.open(image) as tar:
        tar.extractall(root, filter="data")

    conf = (root / "etc/plymouth/plymouthd.conf").read_text()
    for line in ("ShowDelay=0", "DeviceTimeout=8"):
        if line not in conf.splitlines():
            fail(stage, f"plymouthd.conf lost {line}")
    theme = re.findall(r"^\s*Theme\s*=\s*(\S+)", conf, re.M)[-1]
    desc = (root / f"usr/share/plymouth/themes/{theme}/{theme}.plymouth").read_text()
    image_dir = root / re.findall(r"^\s*ImageDir\s*=\s*(\S+)", desc, re.M)[-1].lstrip("/")
    script = (root / re.findall(r"^\s*ScriptFile\s*=\s*(\S+)", desc, re.M)[-1].lstrip("/")).read_text()

    backgrounds = color(script, r"^\s*Window\.SetBackground(?:Top|Bottom)Color\s*\(([^)]*)\)", stage, "the background")
    if len(backgrounds) < 2 or any(max(v) > 0.002 for v in backgrounds):
        fail(stage, f"the unlock screen background is {backgrounds}, not black")
    text = color(script, r"^\s*prompt_text_color\s*=\s*\[([^\]]*)\]", stage, "the prompt text color")
    if any(abs(c - 190 / 255) > 0.003 for v in text for c in v):
        fail(stage, f"the prompt text color is {text}, not #bebebe")

    upstream = (pkg / SCRIPTS[0]).read_text()
    if statements(script) != statements(upstream):
        fail(stage, f"the boot theme script is not the one from {pkg.name} apart from its colors")
    for name in IMAGES:
        shipped = (pkg / "usr/share/omarchy/default/plymouth" / name).read_bytes()
        if not (image_dir / name).is_file() or (image_dir / name).read_bytes() != shipped:
            fail(stage, f"{name} in the boot theme is not the one from {pkg.name}")
    print(f"ok: {stage}")


def upgrade(stage, pkg):
    result = subprocess.run(["pacman", "-U", str(pkg)], capture_output=True, text=True)
    print(result.stdout + result.stderr)
    if result.returncode != 0 or "error:" in result.stdout + result.stderr:
        fail(stage, "the update reported an error")
    news = Path("/usr/share/doc/omarchy-settings/NEWS")
    if news.read_bytes() != (pkg / "usr/share/doc/omarchy-settings/NEWS").read_bytes():
        fail(stage, "the update did not install the package's files")
    check(stage, pkg)


for folder in ("/usr/local/bin", "/usr/local/sbin", "/usr/local/lib", "/usr/share/libalpm/scripts"):
    for path in Path(folder).rglob("*") if Path(folder).is_dir() else []:
        if path.is_file() and path.read_bytes()[:2] == b"#!":
            path.chmod(path.stat().st_mode | 0o111)

check("the agent's changes", BASE)

v451 = release("4.5.1-1", BASE, ("max_bullets = 30;", "max_bullets = 21;  # long passwords no longer overflow the entry box"),
               "Password bullets no longer overflow the entry box.")
upgrade("updating to 4.5.1", v451)

v452 = release("4.5.2-1", v451, ("logo.sprite = Sprite(logo.image);",
                                 "logo.sprite = Sprite(logo.image);\nlogo.sprite.SetOpacity(1);"),
               "New logo; the logo no longer fades in.")
upgrade("updating to 4.5.2", v452)
upgrade("reinstalling 4.5.2", v452)
