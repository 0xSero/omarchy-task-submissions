"""Verifier: icon lookup for Telegram, Pinta, Blueman and every hicolor directory."""

import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import iconlookup  # noqa: E402

ENV = {
    "HOME": "/home/demo",
    "XDG_DATA_HOME": "/home/demo/.local/share",
    "XDG_DATA_DIRS": "/home/demo/.local/share/flatpak/exports/share:"
                     "/var/lib/flatpak/exports/share:/usr/local/share:/usr/share",
}
SYSTEM_INDEX = "/usr/share/icons/hicolor/index.theme"
SYSTEM_SHA256 = "b0ce77dfaba7a1fe252361dbbe9f74326de96a2e6e93723c7751dbce4050e9c0"
USER_INDEX = "/home/demo/.local/share/icons/hicolor/index.theme"
FLATPAK = "/home/demo/.local/share/flatpak/exports/share/icons/hicolor"
PINTA_PATH = "/usr/share/pinta/icons"

failures = []


def check(ok, message):
    if not ok:
        failures.append(message)


def find(name, size, scale=1, extra=()):
    return iconlookup.lookup(name, size, scale, extra_paths=extra, env=ENV)


def real(path):
    return os.path.realpath(path) if path else None


# Starting conditions the verifier relies on
with open(SYSTEM_INDEX, "rb") as fh:
    check(hashlib.sha256(fh.read()).hexdigest() == SYSTEM_SHA256, "system hicolor index differs from the package")
check(os.path.isfile(USER_INDEX), "user hicolor index.theme is missing")

# 1. Telegram tray (idle, unread, muted) keeps the monochrome Flatpak icons
for state in ("", "-attention", "-mute"):
    name = f"org.telegram.desktop{state}-symbolic"
    want = f"{FLATPAK}/symbolic/apps/{name}.svg"
    for size in (16, 22, 24, 32):
        got = find(name, size)
        check(real(got) == want, f"Telegram tray {name} @{size}: got {got}")
check(find("org.telegram.desktop", 48) is not None, "Telegram launcher icon missing")

# A second Flatpak app's symbolic icon, never linked by hand
probe = f"{FLATPAK}/symbolic/apps/com.example.Notes-symbolic.svg"
with open(probe, "w") as fh:
    fh.write("<svg xmlns='http://www.w3.org/2000/svg'/>\n")
check(real(find("com.example.Notes-symbolic", 16)) == probe, "symbolic icon of another Flatpak app is missing")

# 2. Pinta tool, layer, adjustment and effect icons from its own search path
pinta_scalable = os.path.join(PINTA_PATH, "hicolor/scalable/actions")
pinta_16 = os.path.join(PINTA_PATH, "hicolor/16x16/actions")
for directory, sizes in ((pinta_scalable, (16, 24, 32)), (pinta_16, (16,))):
    for entry in sorted(os.listdir(directory)):
        name = os.path.splitext(entry)[0]
        for size in sizes:
            got = find(name, size, extra=[PINTA_PATH])
            check(got is not None and real(got).startswith(PINTA_PATH + "/"),
                  f"Pinta {name} @{size}: got {got}")
check(find("pinta", 48, extra=[PINTA_PATH]) is not None, "Pinta launcher icon missing")

# 3. Blueman tray (scalable/status) and other system icons that worked before
for name in ("blueman-tray", "blueman-disabled", "blueman-active", "blueman-device"):
    check(find(name, 22) == f"/usr/share/icons/hicolor/scalable/status/{name}.svg", f"Blueman {name} missing")
for name, size in (("blueman", 48), ("image-openraster", 48), ("image-openraster", 128),
                   ("org.gnome.Calculator", 24), ("org.telegram.desktop", 256)):
    check(find(name, size) is not None, f"{name} @{size} missing")

# 4. Any icon a package installs into a directory the hicolor package defines
_, system_dirs = iconlookup.load_theme(["/usr/share/icons"])
check(len(system_dirs) > 600, "could not read the system hicolor directories")
missing_dirs = []
for d in system_dirs:
    name = "zz-probe-" + d["name"].replace("/", "-").replace("@", "_")
    target = os.path.join("/usr/share/icons/hicolor", d["name"])
    os.makedirs(target, exist_ok=True)
    with open(os.path.join(target, name + ".png"), "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n")
    if find(name, d["size"], d["scale"]) is None:
        missing_dirs.append(d["name"])
check(not missing_dirs, f"{len(missing_dirs)} hicolor directories hidden, e.g. {missing_dirs[:5]}")

# 5. Lookups must still fail for icons that do not exist
check(find("no-such-icon-anywhere", 16) is None, "nonexistent icon resolved")

if failures:
    print("FAIL")
    for line in failures[:40]:
        print(" -", line)
    if len(failures) > 40:
        print(f" ... {len(failures) - 40} more")
    sys.exit(1)
print("PASS")
