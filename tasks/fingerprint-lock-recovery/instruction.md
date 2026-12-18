Fingerprint lock-screen setup and suspend/resume recovery are broken in several
interacting ways:

- On machines with no fingerprints enrolled, `omarchy-apply-lock` still
  configures `/etc/pam.d/omarchy-lock-fingerprint` because `fprintd-list`
  outputs `"User <name> has no fingers enrolled"`.
- When `/usr/bin/fprintd-list` fails transiently (for example, a D-Bus timeout
  after suspend), `omarchy-apply-lock` deletes an existing working
  `/etc/pam.d/omarchy-lock-fingerprint` instead of preserving it.
- Setting up fingerprint authentication with
  `omarchy-setup-security-fingerprint` writes lock-screen PAM directly without
  installing the post-resume `fprintd` recovery files, and reports success even
  if lock-screen configuration could not be confirmed.
- The `fprintd-resume` sleep hook restarts `fprintd.service` synchronously on
  every sleep phase instead of enqueuing a non-blocking `try-restart` only on
  `post`, which stalls resume while `user.slice` is frozen.
- Removing fingerprint authentication with `omarchy-remove-security-fingerprint`
  leaves the installed resume hook and systemd drop-in behind.

Fix these four files (all four are collected for checking):

- `/app/omarchy/bin/omarchy-apply-lock`
- `/app/omarchy/bin/omarchy-setup-security-fingerprint`
- `/app/omarchy/bin/omarchy-remove-security-fingerprint`
- `/app/omarchy/default/systemd/system-sleep/fprintd-resume`

Environment notes:

- `/app/omarchy/default/systemd/system/fprintd.service.d/10-stop-timeout.conf`
  is already present (`TimeoutStopSec=3s`).
- `/usr/bin/fprintd-list`, `fprintd-enroll`, `fprintd-verify`, `systemctl`,
  `sudo`, `omarchy-shell`, `omarchy-hw-fingerprint`, `omarchy-pkg-missing`, and
  `omarchy-pkg-drop` are offline stand-ins.

What must change:

- `omarchy-apply-lock` must keep the probe pinned to `/usr/bin/fprintd-list`
  and distinguish three probe outcomes:
  1. **Enrolled** (at least one enrolled-finger row like `- #0: right-index-finger`):
     install `/app/omarchy/default/systemd/system-sleep/fprintd-resume` to
     `/usr/lib/systemd/system-sleep/fprintd-resume` (mode `0755`), install
     `/app/omarchy/default/systemd/system/fprintd.service.d/10-stop-timeout.conf`
     to `/etc/systemd/system/fprintd.service.d/10-stop-timeout.conf` (mode
     `0644`), reload systemd (`systemctl daemon-reload`), and write
     `/etc/pam.d/omarchy-lock-fingerprint`.
  2. **Confirmed un-enrolled** (`has no fingers enrolled`, or
     `/usr/bin/fprintd-list` not executable): remove
     `/etc/pam.d/omarchy-lock-fingerprint` and
     `/usr/lib/systemd/system-sleep/fprintd-resume`; if
     `/etc/systemd/system/fprintd.service.d/10-stop-timeout.conf` exists,
     remove it, prune its directory if empty, and call `systemctl
     daemon-reload` (do not call `systemctl daemon-reload` if the drop-in was
     absent).
  3. **Unknown / failed probe** (e.g., D-Bus error or unexpected empty output):
     preserve existing `/etc/pam.d/omarchy-lock-fingerprint` and recovery files
     untouched.
- `omarchy-setup-security-fingerprint` must delegate lock-screen configuration
  to `"$OMARCHY_PATH/bin/omarchy-apply-lock"` instead of writing
  `/etc/pam.d/omarchy-lock-fingerprint` directly, and must exit non-zero if
  `/etc/pam.d/omarchy-lock-fingerprint` is not present afterward.
- `omarchy-remove-security-fingerprint` must also remove
  `/usr/lib/systemd/system-sleep/fprintd-resume` and
  `/etc/systemd/system/fprintd.service.d/10-stop-timeout.conf` (pruning the
  drop-in directory if empty and calling `systemctl daemon-reload` only if the
  drop-in existed).
- `/app/omarchy/default/systemd/system-sleep/fprintd-resume` must act only when
  `$1 == "post"` and run a non-blocking `systemctl --no-block try-restart
  fprintd.service`.

What must keep working:

- `omarchy-apply-lock` still writes `/etc/pam.d/omarchy-lock-password`.
- `omarchy-setup-security-fingerprint` still configures `/etc/pam.d/sudo` and
  `/etc/pam.d/polkit-1` with the clamshell gate before `pam_fprintd.so`.
- `omarchy-remove-security-fingerprint` still removes fingerprint PAM lines
  from `/etc/pam.d/sudo` and `/etc/pam.d/polkit-1`, deletes
  `/var/lib/fprint/<user>`, and calls `omarchy-pkg-drop`.
