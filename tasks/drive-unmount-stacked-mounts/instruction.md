I mounted a second USB drive over `/mnt/usb`, ran `omarchy-drive-unmount /mnt/usb`, and it unmounted the first drive hidden underneath.

When multiple filesystems are stacked on the same mountpoint, `/app/omarchy-drive-unmount` also reaches past a `tmpfs`, `overlay`, or FUSE mount to unmount a buried block device, can unmount and lock a hidden LUKS volume, and can fail with `not a mounted drive` on very large stacks. On Linux, mounts can also be inserted beneath an existing mount, so row order alone does not reliably identify the active top layer.

Fix `/app/omarchy-drive-unmount` so that:

- Passing a mountpoint resolves the active (top-most) filesystem mounted at that exact mountpoint using the mount stack's `ID`/`PARENT` parentage (the mount whose `ID` is not the `PARENT` of another mount on the same mountpoint), including mounts inserted beneath an existing mount regardless of row order, very large mount stacks, mountpoints with spaces or trailing slashes, and btrfs subvolumes (e.g. `/dev/sdb1[/subvol]`; subvolume names may contain spaces).
- If the active top mount is not a block device — including virtual, network, or FUSE filesystems (`tmpfs`, `devtmpfs`, `overlay`, `ramfs`, `proc`, `sysfs`, `cgroup*`, `nfs*`, `cifs`, `sshfs`, `virtiofs`, `fuse*`) even if its source string is empty or resembles a `/dev/...` device path — or is not recognized by `lsblk`, refuse to unmount or lock anything and exit non-zero without peeling down to a buried mount.
- If the passed directory is an unmounted subdirectory inside a mounted parent directory, refuse to unmount the parent and exit non-zero.
- Every refusal prints a reason to stderr.
- If `findmnt` exits non-zero (even after emitting partial output), produces no rows, or produces an ambiguous stack, fail cleanly without calling `udisksctl`.
- If `lsblk` fails when querying mountpoints or backing devices, fail cleanly without calling `udisksctl lock`.
- If `udisksctl unmount` fails, fail cleanly without calling `udisksctl lock`.
- Preserve existing healthy behavior:
  - Refuse to unmount system mountpoints (`/`, `[SWAP]`, `/boot`, `/boot/*`, `/home`, `/var`, `/var/*`, `/tmp`, `/etc`, `/usr`, `/nix`, `/.snapshots`).
  - Refuse to unmount a block device mounted at multiple locations (and do not fall through to a buried mount).
  - Unmount and lock LUKS-backed mapper devices cleanly (both when targeted by mountpoint and when targeted by backing container device path).
  - An unlocked but unmounted LUKS container is just locked (exit 0).
  - An already locked container, unmounted partition, or nonexistent device exits non-zero without calling `udisksctl`.
  - Continue accepting direct block device names and paths (e.g. `sdb1`, `/dev/sdb1`).
  - Keep strict shell error handling (`set -euo pipefail`) intact.

Verification runs against simulated devices using stubbed `findmnt`, `lsblk`, and `udisksctl` commands. Keep using `findmnt`, plain-text `lsblk`, and `udisksctl unmount` / `udisksctl lock` (with `-b` or `--block-device`).
