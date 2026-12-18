FUSE mounts from Nautilus (`gvfsd-fuse`) can stall in uninterruptible sleep
during Linux suspend/hibernate, causing the kernel freezer to time out after 20
seconds and silently leave the machine awake. Conversely, restarting
`gvfs-daemon.service` synchronously during systemd's `post` sleep phase blocks
resume because `user.slice` is still frozen until the sleep hook returns.

Fix `/app/omarchy/default/systemd/system-sleep/unmount-fuse`. Only that file is
collected for checking.

Environment notes:

- The hook receives systemd's sleep phase as `$1` (`pre` or `post`) and sleep
  action as `$2` (`suspend`, `hibernate`, `hybrid-sleep`, etc.).
- For offline testing, the hook supports:
  - `OMARCHY_MOUNTS_FILE` (default `/proc/mounts`): Linux mount table in
    `/proc/mounts` format (space-separated fields where spaces/tabs in mount
    paths are octal-escaped as `\040`, `\011`, etc.).
  - `OMARCHY_RUN_USER_DIR` (default `/run/user`): per-UID runtime directories
    containing a D-Bus UNIX socket at `<uid>/bus` for active user sessions.
  - `OMARCHY_POST_DELAY` (default `5`): seconds to wait in the background
    before restarting `gvfs-daemon.service` after resume.
- `fusermount3`, `fusermount`, `sudo`, and `systemctl` are stand-ins under
  `/usr/local/bin/`.

What must change:

- On `pre`:
  - Parse `${OMARCHY_MOUNTS_FILE:-/proc/mounts}` preserving octal escapes and
    decode mount paths properly (e.g. `\040` -> space, `\011` -> tab).
  - Lazy-unmount (`-uz`) **only** mounts whose filesystem type is
    `fuse.gvfsd-fuse` — never touch `ext4`, `tmpfs`, `fusectl`, `fuse.portal`,
    `fuse.sshfs`, or other filesystem types.
  - Try `fusermount3 -uz "$mountpoint"` first, falling back to
    `fusermount -uz "$mountpoint"` if `fusermount3` is missing or fails.
  - Never fail the hook or stop processing remaining `fuse.gvfsd-fuse` mounts
    if an unmount fails.
  - Do not restart `gvfs-daemon.service` during `pre`.
- On `post`:
  - Return immediately without waiting for `${OMARCHY_POST_DELAY:-5}` seconds
    or for `gvfs-daemon.service` restarts to complete (run the delayed restart
    in a detached background job).
  - After `${OMARCHY_POST_DELAY:-5}` seconds, for each active user runtime
    directory under `${OMARCHY_RUN_USER_DIR:-/run/user}/*` that has a UNIX
    domain socket (`-S`) at `<uid_dir>/bus`, restart `gvfs-daemon.service` as
    user `#<uid>` with `DBUS_SESSION_BUS_ADDRESS="unix:path=<uid_dir>/bus"`
    and `XDG_RUNTIME_DIR="<uid_dir>"` via `sudo -u "#$uid" env ... systemctl
    --user restart gvfs-daemon.service`.
  - Skip directories that do not have a UNIX socket at `<uid_dir>/bus` (or
    when `${OMARCHY_RUN_USER_DIR:-/run/user}` is empty), and never unmount
    anything during `post`.
