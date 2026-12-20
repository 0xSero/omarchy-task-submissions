On an encrypted-disk Omarchy machine, booting is supposed to ask for a passphrase once (LUKS unlock), log straight into the desktop via SDDM autologin, and leave the GNOME Keyring unlocked for apps like Brave and VPN clients.

Instead, two things keep breaking:

1. Booting asks for a login password a second time at the display manager even though `10-autologin.conf` still configures autologin.
2. GNOME Keyring fails to load `login.keyring` (`invalid or unrecognized format`), prompting apps to create a new keyring. Even after repairing the plaintext file, storing a multiline VPN key and restarting the session corrupts `login.keyring` all over again.

Repair `/app/bin/omarchy-repair-login` and `/app/bin/omarchy-unlock-keyring`. `/app/demo` is a disposable broken installation root built by `/app/make-demo.py` (inspect `/app/demo/var/log/boot-notes.log` for symptoms).

Requirements:
- `omarchy-repair-login ROOT USER [SESSION]` (default session `omarchy.desktop`) must repair the installation under `ROOT` without requiring root privileges or a display server:
  - Ensure SDDM's effective `[Autologin]` configuration in `ROOT/etc/sddm.conf.d/` resolves to `User=USER` and `Session=SESSION`. Preserve unrelated SDDM settings (such as `[Users]` or `[Theme]` options) and leave `ROOT/etc/pam.d/sudo` untouched.
  - Recover all existing credentials from the user's broken `login.keyring` (including single-line and multiline secrets, preserving labels and attributes) without losing any saved items.
  - Ensure that storing new single-line or multiline secrets via `secret-tool` and restarting `gnome-keyring-daemon` never breaks the keyring again.
  - Enforce private permissions (`0700` on the `keyrings` directory, no group/other access on keyring or unlock-key files inside it).
  - Running `omarchy-repair-login` again on an already-repaired installation must be safe and preserve all existing and newly added secrets.
- `omarchy-unlock-keyring [HOME_DIR]` (defaulting to `$HOME`) runs inside an active D-Bus session (e.g. `dbus-run-session`), starts `gnome-keyring-daemon` for secrets if needed, and unlocks the user's default keyring non-interactively with no GUI prompt so `secret-tool lookup` and `secret-tool store` work immediately.
