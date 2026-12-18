When the Omarchy shell freezes (for example, its event loop wedges or the
process is stopped with `SIGSTOP`), running `omarchy-restart-shell` waits out
its timeouts and then fails with `Omarchy shell did not become ready after
restart.`, leaving the frozen shell stuck on screen.

Fix `/app/omarchy/bin/omarchy-restart-shell`. Only that file is collected for
checking.

Environment notes:

- `/app/omarchy/bin/omarchy-restart-shell` and
  `/app/omarchy/bin/omarchy-launch-shell` are the real Omarchy scripts.
- This container has no Wayland compositor: `quickshell`, `omarchy-shell`,
  `hyprctl`, `systemctl`, `busctl`, `omarchy-hyprland-session-locked`,
  `systemd-cat`, and `logger` are stand-ins under `/usr/local/bin/`.
- The `quickshell` stand-in runs real processes registered under
  `$XDG_RUNTIME_DIR/qs-instances/`, answers IPC `kill` and `ping` over a UNIX
  socket, and enforces `-n` (refusing to start a new Omarchy shell while an
  earlier Omarchy shell instance is still running).
- The `hyprctl` stand-in dispatches `omarchy-launch-shell` in a new session,
  which supervises `quickshell` and relaunches it after a signal death unless
  the launcher itself is told to stand down.

What must change:

- After the polite IPC stop attempts and their wait finish, any Omarchy shell
  instance still running (including a frozen/SIGSTOP-stopped session shell or a
  frozen stray shell from a deleted worktree) must be forcibly terminated so a
  fresh shell can start cleanly.
- If a stuck shell is supervised by `omarchy-launch-shell`, stop that launcher
  before killing the stuck shell so the old launcher stands down instead of
  treating the kill as a crash and relaunching a duplicate shell.
- Wait for the forcibly terminated shell(s) to disappear before launching the
  replacement shell.

What must keep working:

- Healthy shells (including ones that take a moment to shut down after an IPC
  `kill`) must still be allowed to exit politely via IPC rather than being
  immediately `SIGKILL`ed.
- Unrelated non-Omarchy `quickshell` instances must never be killed.
- A live locked session (`omarchy-hyprland-session-locked` with an active
  locker reporting `secure` or `requested`) must still refuse to restart and
  exit non-zero without killing the shell or launcher.
- After restart completes, exactly one fresh `omarchy-launch-shell` and one
  fresh Omarchy `quickshell` instance must be running and answering `ping`.
