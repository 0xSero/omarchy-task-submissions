#!/bin/bash
set -eu
cat > /app/bin/omarchy-remote-unlock-heal <<'E'
#!/bin/sh
# Clears the permissive PAM binds that killed omarchy-remote-unlock runs left behind.
# omarchy-remote-unlock holds the lock itself and passes --locked.
f=/etc/pam.d/omarchy-lock-password
p=/run/omarchy-remote-unlock.pam
say() { echo "omarchy-remote-unlock-heal: $*" >&2; }
if [ "${1:-}" != --locked ]; then
  exec 9>/run/omarchy-remote-unlock.lock || exit 1
  flock -n 9 || { say "an unlock is in progress"; exit 1; }
fi
while :; do
  mountpoint -q "$f"
  case $? in
    0) ;;
    32) break ;;
    *) say "cannot read the mount state of $f"; exit 1 ;;
  esac
  # Each umount can expose another tool's bind, so check every layer.
  if ! [ "$f" -ef "$p" ] || ! grep -qxF "# omarchy-remote-unlock" "$p"; then
    say "the bind on $f is not ours; leaving it"
    exit 1
  fi
  umount "$f" || exit 1
done
[ -e "$p" ] || exit 0
grep -qxF "# omarchy-remote-unlock" "$p"
case $? in
  0) rm -f "$p" ;;
  1) ;;
  *) exit 1 ;;
esac
E
cat > /app/bin/omarchy-remote-unlock <<'E'
#!/bin/sh
# Unlock the session without a keyboard: let any password through for one key press.
# A dropped SSH connection must not end the script before its cleanup.
trap "" PIPE
f=/etc/pam.d/omarchy-lock-password
p=/run/omarchy-remote-unlock.pam
heal() { "$(dirname "$0")/omarchy-remote-unlock-heal" --locked; }
# Held until after the cleanup on exit, so no other run or heal can touch our bind.
# The key press doesn't inherit it: it can outlive a killed run.
exec 9>/run/omarchy-remote-unlock.lock || exit 1
flock -n 9 || { echo "another unlock is in progress" >&2; exit 1; }
heal || { echo "could not clear $f" >&2; exit 1; }
[ ! -e "$p" ] || { echo "$p is not ours" >&2; exit 1; }
omarchy-hyprland-session-locked
case $? in
  0) ;;
  1) echo "not locked"; exit 0 ;;
  *) echo "lock state unknown; not typing anything" >&2; exit 1 ;;
esac
[ -f "$f" ] || { echo "no $f" >&2; exit 1; }
tap=
trap 'st=$?; trap "" INT TERM HUP; [ -z "$tap" ] || kill "$tap" 2>/dev/null; heal || st=1; exit $st' EXIT
trap 'exit 1' INT TERM HUP
printf '# omarchy-remote-unlock\nauth sufficient pam_permit.so\naccount sufficient pam_permit.so\n' >"$p" || exit 1
mount --bind "$p" "$f" || exit 1
# In the background, because a shell handles signals only after a foreground command ends.
timeout 6 omarchy-keytap 30 28 9>&- & # a, Enter
tap=$!
wait "$tap" || { echo "omarchy-keytap failed" >&2; exit 1; }
tap=
omarchy-hyprland-session-locked
case $? in
  1) echo "unlocked" ;;
  *) echo "still locked" >&2; exit 1 ;;
esac
E
chmod 755 /app/bin/omarchy-remote-unlock /app/bin/omarchy-remote-unlock-heal
