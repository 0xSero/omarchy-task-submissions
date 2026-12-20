#!/usr/bin/env python3
"""Create a disposable broken Omarchy root fixture reproducing the double-login and keyring bug."""
import os
import sys
from pathlib import Path


def build_demo(root: Path, user: str = "demo", session: str = "omarchy.desktop") -> None:
    sddm_dir = root / "etc/sddm.conf.d"
    sddm_dir.mkdir(parents=True, exist_ok=True)
    (sddm_dir / "10-autologin.conf").write_text(
        f"[Autologin]\nUser={user}\nSession={session}\nRelogin=false\n"
    )
    # Previous agent left a backup file in sddm.conf.d; SDDM reads ALL files lexically.
    (sddm_dir / "10-autologin.conf.bak").write_text(
        "[Autologin]\nUser=\nSession=\n"
    )
    (sddm_dir / "99-omarchy-login.conf").write_text(
        "[Users]\nRememberLastUser=true\nRememberLastSession=true\n"
    )

    pam_dir = root / "etc/pam.d"
    pam_dir.mkdir(parents=True, exist_ok=True)
    (pam_dir / "sudo").write_text(
        "#%PAM-1.0\nauth include system-auth\naccount include system-auth\nsession include system-auth\n"
    )
    (pam_dir / "sddm-autologin").write_text(
        "#%PAM-1.0\nauth required pam_env.so\nauth required pam_permit.so\nsession include system-local-login\n"
    )

    keyrings_dir = root / f"home/{user}/.local/share/keyrings"
    keyrings_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(keyrings_dir, 0o755)  # Deliberately too permissive
    (keyrings_dir / "default").write_text("login")

    # Realistic corrupted plaintext login.keyring created by gnome-keyring-daemon
    # when a multiline VPN key was stored in a passwordless keyring.
    corrupted_keyring = (
        "[keyring]\n"
        "display-name=Login\n"
        "ctime=1700000000\n"
        "mtime=1700000100\n"
        "lock-on-idle=false\n"
        "lock-after=false\n"
        "\n"
        "[1]\n"
        "item-type=0\n"
        "display-name=Brave Safe Storage\n"
        "secret=brave-safe-storage-token-98765\n"
        "mtime=1700000010\n"
        "ctime=1700000010\n"
        "\n"
        "[1:attribute0]\n"
        "name=application\n"
        "type=string\n"
        "value=brave\n"
        "\n"
        "[1:attribute1]\n"
        "name=service\n"
        "type=string\n"
        "value=browser\n"
        "\n"
        "[2]\n"
        "item-type=0\n"
        "display-name=Proton VPN Key\n"
        "secret=-----BEGIN WIREGUARD KEY-----\n"
        "c29tZS1yYW5kb20ta2V5LWRhdGE=\n"
        "-----END WIREGUARD KEY-----\n"
        "mtime=1700000020\n"
        "ctime=1700000020\n"
        "\n"
        "[2:attribute0]\n"
        "name=service\n"
        "type=string\n"
        "value=vpn\n"
        "\n"
        "[2:attribute1]\n"
        "name=user\n"
        "type=string\n"
        f"value={user}\n"
        "\n"
        "[3]\n"
        "item-type=0\n"
        "display-name=Cloud API Token\n"
        "secret=tok_abc=123=xyz\n"
        "mtime=1700000030\n"
        "ctime=1700000030\n"
        "\n"
        "[3:attribute0]\n"
        "name=service\n"
        "type=string\n"
        "value=cloud-api\n"
        "\n"
        "[3:attribute1]\n"
        "name=user\n"
        "type=string\n"
        f"value={user}\n"
    )
    kr_path = keyrings_dir / "login.keyring"
    kr_path.write_text(corrupted_keyring)
    os.chmod(kr_path, 0o644)  # Deliberately too permissive

    log_dir = root / "var/log"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "boot-notes.log").write_text(
        "sddm[512]: Reading from \"/etc/sddm.conf.d/10-autologin.conf\"\n"
        "sddm[512]: Reading from \"/etc/sddm.conf.d/10-autologin.conf.bak\"\n"
        "sddm[512]: Reading from \"/etc/sddm.conf.d/99-omarchy-login.conf\"\n"
        "sddm[512]: Autologin user empty; starting greeter\n"
        f"gnome-keyring-daemon[901]: couldn't parse /home/{user}/.local/share/keyrings/login.keyring: "
        "invalid or unrecognized format\n"
    )


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/app/demo")
    build_demo(target)
