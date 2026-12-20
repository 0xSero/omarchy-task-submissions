#!/bin/bash
set -eu

cat > /app/bin/omarchy-repair-login <<'PY'
#!/usr/bin/env python3
"""Repair SDDM autologin drop-ins and migrate corrupted plaintext keyrings safely."""
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

BINARY_MAGIC = b"GnomeKeyring\n\r\x00\n"
ITEM_HEADER_RE = re.compile(r"^\[(\d+)\]$")
ATTR_HEADER_RE = re.compile(r"^\[(\d+):attribute\d+\]$")
KNOWN_ITEM_KEYS = ("item-type=", "display-name=", "secret=", "mtime=", "ctime=")


def strip_autologin_section(text: str) -> tuple[bool, str]:
    """Remove any [Autologin] section while preserving all other sections and comments."""
    lines = text.splitlines(keepends=True)
    out = []
    in_autologin = False
    found = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if stripped.lower() == "[autologin]":
                in_autologin = True
                found = True
                continue
            in_autologin = False
        if not in_autologin:
            out.append(line)
    return found, "".join(out)


def repair_sddm(root: Path, user: str, session: str) -> None:
    sddm_dir = root / "etc/sddm.conf.d"
    sddm_dir.mkdir(parents=True, exist_ok=True)
    backup_dir = root / "var/backups/sddm.conf.d"

    # SDDM parses every regular file in /etc/sddm.conf.d in lexical order regardless of suffix.
    for path in sorted(sddm_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file():
            continue
        text = path.read_text(errors="replace")
        found, remainder = strip_autologin_section(text)
        if not found:
            continue
        if remainder.strip():
            path.write_text(remainder)
        else:
            backup_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(backup_dir / path.name))

    # Write canonical autologin drop-in so no other file can shadow [Autologin].
    target = sddm_dir / "90-omarchy-autologin.conf"
    target.write_text(
        f"[Autologin]\nUser={user}\nSession={session}\nRelogin=false\n"
    )


def parse_corrupted_plaintext_keyring(text: str) -> list[dict]:
    """Parse a GNOME Keyring plaintext file even when secret= contains raw newlines."""
    items: dict[str, dict] = {}
    attrs: dict[str, list[dict]] = {}

    lines = text.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        m_item = ITEM_HEADER_RE.match(line.strip())
        m_attr = ATTR_HEADER_RE.match(line.strip())
        if m_item:
            item_id = m_item.group(1)
            item = {"label": "", "secret": "", "attributes": {}}
            i += 1
            while i < n:
                cur = lines[i]
                if cur.strip().startswith("[") and cur.strip().endswith("]"):
                    break
                if cur.startswith("display-name="):
                    item["label"] = cur[len("display-name="):]
                    i += 1
                elif cur.startswith("secret="):
                    secret_lines = [cur[len("secret="):]]
                    i += 1
                    while i < n:
                        nxt = lines[i]
                        if nxt.strip().startswith("[") and nxt.strip().endswith("]"):
                            break
                        if nxt.startswith(KNOWN_ITEM_KEYS):
                            break
                        # Stop before trailing blank lines separating sections
                        if nxt == "" and (i + 1 >= n or lines[i + 1].strip().startswith("[") or lines[i + 1].startswith(KNOWN_ITEM_KEYS)):
                            break
                        secret_lines.append(nxt)
                        i += 1
                    item["secret"] = "\n".join(secret_lines)
                else:
                    i += 1
            items[item_id] = item
        elif m_attr:
            item_id = m_attr.group(1)
            attr = {}
            i += 1
            while i < n:
                cur = lines[i]
                if cur.strip().startswith("[") and cur.strip().endswith("]"):
                    break
                if "=" in cur:
                    k, v = cur.split("=", 1)
                    attr[k.strip()] = v
                i += 1
            if "name" in attr and "value" in attr:
                attrs.setdefault(item_id, []).append(attr)
        else:
            i += 1

    result = []
    for item_id, item in items.items():
        for a in attrs.get(item_id, []):
            item["attributes"][a["name"]] = a["value"]
        result.append(item)
    return result


def enforce_permissions(keyrings_dir: Path) -> None:
    os.chmod(keyrings_dir, 0o700)
    for p in keyrings_dir.iterdir():
        if p.is_file() and p.name != "default":
            os.chmod(p, 0o600)


def migrate_keyring(root: Path, user: str) -> None:
    home = root / "home" / user
    keyrings_dir = home / ".local/share/keyrings"
    keyrings_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(keyrings_dir, 0o700)

    default_file = keyrings_dir / "default"
    default_name = default_file.read_text().strip() if default_file.exists() else "login"
    if not default_name:
        default_name = "login"
    kr_path = keyrings_dir / f"{default_name}.keyring"
    key_path = keyrings_dir / ".auto-unlock-key"

    # Idempotent fast path: already encrypted binary keyring with unlock key present.
    if kr_path.exists() and key_path.exists():
        raw = kr_path.read_bytes()
        if raw.startswith(BINARY_MAGIC):
            enforce_permissions(keyrings_dir)
            return

    recovered_items = []
    if kr_path.exists():
        raw = kr_path.read_bytes()
        if not raw.startswith(BINARY_MAGIC):
            recovered_items = parse_corrupted_plaintext_keyring(raw.decode("utf-8", errors="replace"))
            backup_dir = home / ".local/share/keyrings-backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(backup_dir, 0o700)
            shutil.copy2(kr_path, backup_dir / f"{kr_path.name}.plaintext.bak")
            kr_path.unlink()

    if key_path.exists():
        unlock_key = key_path.read_text().strip()
    else:
        unlock_key = secrets.token_hex(32)
        key_path.write_text(unlock_key)
    os.chmod(key_path, 0o600)

    # Create encrypted binary keyring and populate recovered items via real gnome-keyring-daemon.
    import json

    payload = json.dumps({
        "unlock_key": unlock_key,
        "label": "login",
        "items": recovered_items,
    })

    helper_code = r"""
import json, sys, dbus
data = json.loads(sys.stdin.read())
bus = dbus.SessionBus()
svc = bus.get_object("org.freedesktop.secrets", "/org/freedesktop/secrets")
iface = dbus.Interface(svc, "org.freedesktop.Secret.Service")
_, sess_path = iface.OpenSession("plain", dbus.String(""))
internal = dbus.Interface(svc, "org.gnome.keyring.InternalUnsupportedGuiltRiddenInterface")
master_secret = (
    dbus.ObjectPath(sess_path),
    dbus.ByteArray(b""),
    dbus.ByteArray(data["unlock_key"].encode("utf-8")),
    "text/plain",
)
col_path = internal.CreateWithMasterPassword(
    dbus.Dictionary({"org.freedesktop.Secret.Collection.Label": data["label"]}, signature="sv"),
    master_secret,
)
iface.SetAlias("default", col_path)
col_obj = bus.get_object("org.freedesktop.secrets", col_path)
col_iface = dbus.Interface(col_obj, "org.freedesktop.Secret.Collection")
for item in data["items"]:
    props = dbus.Dictionary({
        "org.freedesktop.Secret.Item.Label": dbus.String(item["label"]),
        "org.freedesktop.Secret.Item.Attributes": dbus.Dictionary(
            {str(k): str(v) for k, v in item["attributes"].items()},
            signature="ss",
        ),
    }, signature="sv")
    sec = (
        dbus.ObjectPath(sess_path),
        dbus.ByteArray(b""),
        dbus.ByteArray(item["secret"].encode("utf-8")),
        "text/plain",
    )
    col_iface.CreateItem(props, sec, True)
"""

    env = os.environ.copy()
    env["HOME"] = str(home)
    env.pop("GNOME_KEYRING_CONTROL", None)
    env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    env["XDG_RUNTIME_DIR"] = str(home / ".runtime")
    (home / ".runtime").mkdir(parents=True, exist_ok=True)
    os.chmod(home / ".runtime", 0o700)

    cmd = [
        "dbus-run-session", "--", "bash", "-c",
        "gnome-keyring-daemon --start --daemonize --components=secrets >/dev/null 2>&1 && python3 -c \"$HELPER\""
    ]
    env["HELPER"] = helper_code
    subprocess.run(cmd, input=payload.encode("utf-8"), env=env, check=True)
    shutil.rmtree(home / ".runtime", ignore_errors=True)
    enforce_permissions(keyrings_dir)


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit("Usage: omarchy-repair-login ROOT USER [SESSION]")
    root = Path(sys.argv[1]).resolve()
    user = sys.argv[2]
    session = sys.argv[3] if len(sys.argv) > 3 else "omarchy.desktop"
    repair_sddm(root, user, session)
    migrate_keyring(root, user)


if __name__ == "__main__":
    main()
PY
chmod +x /app/bin/omarchy-repair-login

cat > /app/bin/omarchy-unlock-keyring <<'PY'
#!/usr/bin/env python3
"""Start gnome-keyring-daemon for secrets and unlock the default keyring non-interactively."""
import os
import subprocess
import sys
from pathlib import Path
import dbus


def main() -> None:
    home = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 and sys.argv[1] else Path.home()
    os.environ["HOME"] = str(home)
    subprocess.run(
        ["gnome-keyring-daemon", "--start", "--daemonize", "--components=secrets"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )

    key_path = home / ".local/share/keyrings/.auto-unlock-key"
    if not key_path.exists():
        return
    unlock_key = key_path.read_text().strip().encode("utf-8")

    bus = dbus.SessionBus()
    svc = bus.get_object("org.freedesktop.secrets", "/org/freedesktop/secrets")
    iface = dbus.Interface(svc, "org.freedesktop.Secret.Service")
    col_path = iface.ReadAlias("default")
    if str(col_path) == "/":
        col_path = dbus.ObjectPath("/org/freedesktop/secrets/collection/login")
    col_obj = bus.get_object("org.freedesktop.secrets", col_path)
    props = dbus.Interface(col_obj, "org.freedesktop.DBus.Properties")
    if bool(props.Get("org.freedesktop.Secret.Collection", "Locked")):
        _, sess_path = iface.OpenSession("plain", dbus.String(""))
        internal = dbus.Interface(svc, "org.gnome.keyring.InternalUnsupportedGuiltRiddenInterface")
        secret = (
            dbus.ObjectPath(sess_path),
            dbus.ByteArray(b""),
            dbus.ByteArray(unlock_key),
            "text/plain",
        )
        internal.UnlockWithMasterPassword(col_path, secret)


if __name__ == "__main__":
    main()
PY
chmod +x /app/bin/omarchy-unlock-keyring
