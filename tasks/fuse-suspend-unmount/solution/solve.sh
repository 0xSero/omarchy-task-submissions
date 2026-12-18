#!/bin/bash
set -euo pipefail

cat <<'EOF' >/app/omarchy/default/systemd/system-sleep/unmount-fuse
#!/bin/bash

# Lazy-unmount gvfsd-fuse filesystems before suspend/hibernate to prevent the
# kernel's process freeze from timing out. After wake, restart gvfs in the
# background so user.slice thaw is never blocked.

MOUNTS_FILE="${OMARCHY_MOUNTS_FILE:-/proc/mounts}"
RUN_USER_DIR="${OMARCHY_RUN_USER_DIR:-/run/user}"
POST_DELAY="${OMARCHY_POST_DELAY:-5}"

if [[ ${1:-} == "pre" ]]; then
  if [[ -r $MOUNTS_FILE ]]; then
    while IFS=' ' read -r _ mountpoint fstype _; do
      if [[ $fstype == "fuse.gvfsd-fuse" ]]; then
        mountpoint=$(printf '%b' "$mountpoint")
        fusermount3 -uz "$mountpoint" 2>/dev/null || fusermount -uz "$mountpoint" 2>/dev/null || true
      fi
    done < "$MOUNTS_FILE"
  fi
fi

if [[ ${1:-} == "post" ]]; then
  (
    sleep "$POST_DELAY"
    shopt -s nullglob
    for uid_dir in "$RUN_USER_DIR"/*; do
      [[ -d $uid_dir ]] || continue
      uid=$(basename "$uid_dir")
      [[ $uid =~ ^[0-9]+$ ]] || continue
      if [[ -S $uid_dir/bus ]]; then
        sudo -u "#$uid" env \
          DBUS_SESSION_BUS_ADDRESS="unix:path=$uid_dir/bus" \
          XDG_RUNTIME_DIR="$uid_dir" \
          systemctl --user restart gvfs-daemon.service 2>/dev/null || true
      fi
    done
  ) </dev/null >/dev/null 2>&1 &
  disown 2>/dev/null || true
fi

exit 0
EOF

chmod 0755 /app/omarchy/default/systemd/system-sleep/unmount-fuse
bash -n /app/omarchy/default/systemd/system-sleep/unmount-fuse
