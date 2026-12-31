#!/bin/bash
set -euo pipefail

python3 - <<'PY'
from pathlib import Path

path = Path("/app/omarchy-drive-unmount")
text = path.read_text()

old_sys_fn = 'is_system_mountpoint() {'
new_sys_fn = '''is_nonblock_fstype() {
  case ${1,,} in
    tmpfs | devtmpfs | overlay | overlayfs | ramfs | proc | sysfs | \\
    securityfs | debugfs | tracefs | configfs | pstore | autofs | \\
    mqueue | hugetlbfs | devpts | pipefs | sockfs | nsfs | \\
    binfmt_misc | efivarfs | cgroup | cgroup* | nfs | nfs* | \\
    cifs | sshfs | virtiofs | fuse | fuse.* | fusectl | 9p | vboxsf | smb3)
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

is_system_mountpoint() {'''

assert text.count(old_sys_fn) == 1, f"Expected is_system_mountpoint once, found {text.count(old_sys_fn)}"
text = text.replace(old_sys_fn, new_sys_fn, 1)

old_findmnt = '''  device=$(findmnt -n -o SOURCE --mountpoint "$1" | head -n1) || { echo "omarchy-drive-unmount: not a mounted drive: $1" >&2; exit 1; }
  device=${device%%\\[*}
  if [[ $device != /dev/* ]] || ! lsblk -dno TYPE "$device" >/dev/null 2>&1; then
    echo "omarchy-drive-unmount: not a block device mount: $1 ($device)" >&2
    exit 1
  fi'''

new_findmnt = '''  if ! findmnt_json=$(findmnt --list -J -o ID,PARENT,SOURCE,FSTYPE --mountpoint "$1"); then
    echo "omarchy-drive-unmount: not a mounted drive: $1" >&2
    exit 1
  fi
  if ! top_info=$(python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(1)
rows = data.get("filesystems")
if not isinstance(rows, list) or not rows:
    sys.exit(1)
parsed = []
for row in rows:
    if not isinstance(row, dict) or row.get("id") is None or row.get("parent") is None:
        sys.exit(1)
    src = "" if row.get("source") is None else row.get("source")
    fst = "" if row.get("fstype") is None else row.get("fstype")
    if not isinstance(src, str) or not isinstance(fst, str):
        sys.exit(1)
    parsed.append((str(row["id"]), str(row["parent"]), src, fst))
parents = {p for _, p, _, _ in parsed}
leaves = [r for r in parsed if r[0] not in parents]
if len(leaves) != 1:
    sys.exit(1)
_, _, src, fst = leaves[0]
dev = src.split("[", 1)[0]
if "\\n" in dev or "\\n" in fst:
    sys.exit(1)
print(dev)
print(fst)
' <<<"$findmnt_json"); then
    echo "omarchy-drive-unmount: not a mounted drive: $1" >&2
    exit 1
  fi
  mapfile -t _top_fields <<<"$top_info"
  device=${_top_fields[0]:-}
  fstype=${_top_fields[1]:-}
  if [[ -z $device ]] || is_nonblock_fstype "$fstype" || [[ $device != /dev/* ]] || ! lsblk -dno TYPE "$device" >/dev/null 2>&1; then
    echo "omarchy-drive-unmount: not a block device mount: $1 ($device)" >&2
    exit 1
  fi'''

assert text.count(old_findmnt) == 1, f"Expected exact findmnt block once, found {text.count(old_findmnt)}"
text = text.replace(old_findmnt, new_findmnt, 1)

old_mapfile = '''mapfile -t mountpoints < <(lsblk -dno MOUNTPOINTS "$device" | awk 'NF')'''
new_mapfile = '''if ! raw_mountpoints=$(lsblk -dno MOUNTPOINTS "$device"); then
  echo "omarchy-drive-unmount: failed to query mountpoints for $device" >&2
  exit 1
fi
mapfile -t mountpoints < <(awk 'NF' <<<"$raw_mountpoints")'''

assert text.count(old_mapfile) == 1, f"Expected exact mapfile line once, found {text.count(old_mapfile)}"
text = text.replace(old_mapfile, new_mapfile, 1)

path.write_text(text)
PY

chmod 755 /app/omarchy-drive-unmount
