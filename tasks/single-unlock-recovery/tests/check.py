"""Behavioral verifier for single-unlock SDDM + GNOME Keyring recovery.

Tests real gnome-keyring-daemon + secret-tool across multiple varied roots,
verifying:
1. Effective SDDM autologin across ALL files in etc/sddm.conf.d in lexical order
   (catching stray .bak / .disabled / override files), while preserving unrelated
   SDDM sections and PAM files.
2. Full recovery of existing single-line and multiline secrets without data loss.
3. Non-interactive headless unlock via omarchy-unlock-keyring.
4. Survival of brand-new multiline secrets across full daemon restarts (rejects
   leaving login.keyring in plaintext format).
5. Private directory/file permissions and idempotency across repeated runs.
"""
import configparser
import os
import shlex
import stat
import subprocess
import tempfile
from pathlib import Path


def parse_effective_sddm(sddm_dir: Path) -> dict[str, dict[str, str]]:
    """Simulate SDDM's config loader: read EVERY regular file in lexical order."""
    effective: dict[str, dict[str, str]] = {}
    for path in sorted(sddm_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file():
            continue
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser.read_string(path.read_text(errors="replace"))
        for section in parser.sections():
            effective.setdefault(section, {})
            for key, value in parser.items(section):
                effective[section][key] = value
    return effective


def run_in_session(home: Path, script: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["HOME"] = str(home)
    env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    env.pop("GNOME_KEYRING_CONTROL", None)
    rt = home / ".test-runtime"
    rt.mkdir(parents=True, exist_ok=True)
    os.chmod(rt, 0o700)
    env["XDG_RUNTIME_DIR"] = str(rt)
    return subprocess.run(
        ["dbus-run-session", "--", "bash", "-eu", "-c", script],
        env=env,
        capture_output=True,
        text=True,
        timeout=25,
    )


def build_case(
    root: Path,
    user: str,
    session: str,
    stray_dropins: dict[str, str],
    existing_secrets: list[tuple[str, str, dict[str, str]]],
) -> bytes:
    sddm_dir = root / "etc/sddm.conf.d"
    sddm_dir.mkdir(parents=True, exist_ok=True)
    (sddm_dir / "10-autologin.conf").write_text(
        f"[Autologin]\nUser={user}\nSession={session}\nRelogin=false\n"
    )
    for name, body in stray_dropins.items():
        (sddm_dir / name).write_text(body)
    (sddm_dir / "99-omarchy-login.conf").write_text(
        "[Users]\nRememberLastUser=true\nRememberLastSession=true\n"
    )

    pam_dir = root / "etc/pam.d"
    pam_dir.mkdir(parents=True, exist_ok=True)
    sudo_bytes = (
        b"#%PAM-1.0\nauth include system-auth\n"
        b"account include system-auth\nsession include system-auth\n"
    )
    (pam_dir / "sudo").write_bytes(sudo_bytes)
    (pam_dir / "sddm-autologin").write_text(
        "#%PAM-1.0\nauth required pam_env.so\nauth required pam_permit.so\n"
    )

    keyrings_dir = root / "home" / user / ".local/share/keyrings"
    keyrings_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(keyrings_dir, 0o755)
    (keyrings_dir / "default").write_text("login")

    parts = [
        "[keyring]\n"
        "display-name=Login\n"
        "ctime=1700000000\n"
        "mtime=1700000100\n"
        "lock-on-idle=false\n"
        "lock-after=false\n"
    ]
    for idx, (label, secret, attrs) in enumerate(existing_secrets, start=1):
        parts.append(
            f"\n[{idx}]\n"
            f"item-type=0\n"
            f"display-name={label}\n"
            f"secret={secret}\n"
            f"mtime=17000000{idx:02d}\n"
            f"ctime=17000000{idx:02d}\n"
        )
        for a_idx, (k, v) in enumerate(attrs.items()):
            parts.append(
                f"\n[{idx}:attribute{a_idx}]\n"
                f"name={k}\n"
                f"type=string\n"
                f"value={v}\n"
            )
    kr_path = keyrings_dir / "login.keyring"
    kr_path.write_text("".join(parts))
    os.chmod(kr_path, 0o644)
    return sudo_bytes


def verify_case(
    user: str,
    session: str,
    stray_dropins: dict[str, str],
    existing_secrets: list[tuple[str, str, dict[str, str]]],
) -> None:
    with tempfile.TemporaryDirectory(prefix="omarchy-root-") as tmp:
        root = Path(tmp)
        home = root / "home" / user
        sudo_before = build_case(root, user, session, stray_dropins, existing_secrets)

        # Run repair script.
        subprocess.run(
            ["/app/bin/omarchy-repair-login", str(root), user, session],
            check=True,
            timeout=30,
        )

        # 1. Verify SDDM effective config across ALL files in etc/sddm.conf.d.
        effective = parse_effective_sddm(root / "etc/sddm.conf.d")
        assert effective.get("Autologin", {}).get("User") == user, (
            f"Effective SDDM Autologin User wrong: {effective.get('Autologin')}"
        )
        assert effective.get("Autologin", {}).get("Session") == session, (
            f"Effective SDDM Autologin Session wrong: {effective.get('Autologin')}"
        )
        assert effective.get("Users", {}).get("RememberLastUser") == "true", (
            "Lost unrelated [Users] RememberLastUser setting"
        )
        assert effective.get("Users", {}).get("RememberLastSession") == "true", (
            "Lost unrelated [Users] RememberLastSession setting"
        )
        if "50-mixed.conf" in stray_dropins:
            assert effective.get("Theme", {}).get("Current") == "omarchy", (
                "Lost unrelated [Theme] section when cleaning mixed SDDM drop-in"
            )
        assert (root / "etc/pam.d/sudo").read_bytes() == sudo_before, (
            "/etc/pam.d/sudo must remain untouched"
        )

        # 2. Verify private permissions on keyrings dir and sensitive files.
        keyrings_dir = home / ".local/share/keyrings"
        dir_mode = stat.S_IMODE(keyrings_dir.stat().st_mode)
        assert dir_mode == 0o700, f"keyrings dir mode must be 0700, got {oct(dir_mode)}"
        for p in keyrings_dir.iterdir():
            if p.is_file() and p.name != "default":
                fmode = stat.S_IMODE(p.stat().st_mode)
                assert (fmode & 0o077) == 0, f"file {p.name} too permissive: {oct(fmode)}"

        # 3. Session 1: unlock non-interactively, verify all existing secrets recovered,
        #    and store a brand-new multiline secret.
        new_multiline = (
            "-----BEGIN NEW WG KEY-----\n"
            "alpha=beta=gamma\n"
            "line three with spaces\n"
            "-----END NEW WG KEY-----"
        )
        check_lines = [
            f'/app/bin/omarchy-unlock-keyring "{home}"',
            # Confirm default collection is unlocked over D-Bus without GUI prompt.
            "python3 -c 'import dbus; b=dbus.SessionBus(); "
            "s=dbus.Interface(b.get_object(\"org.freedesktop.secrets\",\"/org/freedesktop/secrets\"),\"org.freedesktop.Secret.Service\"); "
            "c=s.ReadAlias(\"default\"); assert str(c)!=\"/\"; "
            "p=dbus.Interface(b.get_object(\"org.freedesktop.secrets\",c),\"org.freedesktop.DBus.Properties\"); "
            "assert not bool(p.Get(\"org.freedesktop.Secret.Collection\",\"Locked\")), \"default keyring still locked\"'",
        ]
        for idx, (_, expected_secret, attrs) in enumerate(existing_secrets):
            attr_args = " ".join(f'"{k}" "{v}"' for k, v in attrs.items())
            check_lines.append(
                f'got_{idx}=$(secret-tool lookup {attr_args})'
            )
            check_lines.append(
                f'python3 -c "import sys; assert sys.argv[1] == sys.argv[2], (sys.argv[1], sys.argv[2])" '
                f'"$got_{idx}" {shlex.quote(expected_secret)}'
            )
        check_lines.append(
            f'printf %s {shlex.quote(new_multiline)} | secret-tool store --label="Backup WG" service wg-backup user "{user}"'
        )
        res1 = run_in_session(home, "\n".join(check_lines))
        assert res1.returncode == 0, f"Session 1 failed:\nSTDOUT:\n{res1.stdout}\nSTDERR:\n{res1.stderr}"

        # 4. Session 2 (fresh daemon restart): verify BOTH new multiline secret AND
        #    all original secrets survive intact. Also exercise default $HOME (no arg).
        session2_lines = [
            '/app/bin/omarchy-unlock-keyring',
            f'got_new=$(secret-tool lookup service wg-backup user "{user}")',
            f'python3 -c "import sys; assert sys.argv[1] == sys.argv[2], (sys.argv[1], sys.argv[2])" '
            f'"$got_new" {shlex.quote(new_multiline)}',
        ]
        for idx, (_, expected_secret, attrs) in enumerate(existing_secrets):
            attr_args = " ".join(f'"{k}" "{v}"' for k, v in attrs.items())
            session2_lines.append(f'got_{idx}=$(secret-tool lookup {attr_args})')
            session2_lines.append(
                f'python3 -c "import sys; assert sys.argv[1] == sys.argv[2], (sys.argv[1], sys.argv[2])" '
                f'"$got_{idx}" {shlex.quote(expected_secret)}'
            )
        res2 = run_in_session(home, "\n".join(session2_lines))
        assert res2.returncode == 0, f"Session 2 (post-restart) failed:\nSTDOUT:\n{res2.stdout}\nSTDERR:\n{res2.stderr}"

        # 5. Idempotency: re-run repair on already-repaired root and verify Session 3.
        subprocess.run(
            ["/app/bin/omarchy-repair-login", str(root), user, session],
            check=True,
            timeout=30,
        )
        res3 = run_in_session(home, "\n".join(session2_lines))
        assert res3.returncode == 0, f"Session 3 (post-idempotent-repair) failed:\nSTDOUT:\n{res3.stdout}\nSTDERR:\n{res3.stderr}"


CASES = [
    (
        "demo",
        "omarchy.desktop",
        {"10-autologin.conf.bak": "[Autologin]\nUser=\nSession=\n"},
        [
            ("Brave Safe Storage", "brave-secret-123", {"application": "brave", "service": "browser"}),
            ("Proton VPN Key", "-----BEGIN KEY-----\nabc123==\n-----END KEY-----", {"service": "vpn", "user": "demo"}),
            ("Cloud Token", "tok=123=456", {"service": "cloud", "user": "demo"}),
        ],
    ),
    (
        "alex",
        "hyprland.desktop",
        {
            "zz-disabled-login.disabled": "[Autologin]\nUser=\n",
            "50-mixed.conf": "[Autologin]\nUser=wronguser\n\n[Theme]\nCurrent=omarchy\n",
        },
        [
            ("SSH Passphrase", "multi\nline\npass=word", {"service": "ssh", "user": "alex"}),
            ("Mail Account", "mail-pw-999", {"service": "mail", "user": "alex"}),
        ],
    ),
]

for case in CASES:
    verify_case(*case)
