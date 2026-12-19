After a Snapper restore on Omarchy, the OS went back to the right version but
the orders database in a Docker volume went back months too. The snapshot
predates a change that moved Docker storage into its own Btrfs subvolume.
Repair both ends of this upgrade in `/app/bin/omarchy-docker-subvol-migrate`
and `/app/lib/restore_stage.py`. Only these two files carry over.

Run `/app/reproduce.sh` to see the issue on a disposable copy. The offline
model combines restore staging and the offline boot handoff in one command.
It uses ordinary directories plus a registry, so real mounts, systemd and
inode 256 are unavailable. To experiment from /app in Bash, use a fresh copy:

```bash
work=$(mktemp -d)
cp -a fixtures/sample/. "$work/"
export TOP="$work/top" OMARCHY_BTRFS_STATE="$work/state.json"
export ROOT="$TOP/@"
omarchy-docker-subvol-migrate
omarchy-boot-sync restore-stage 12 20261219090000
btrfs subvolume list "$TOP"
```

## Migration

- If `$ROOT/var/lib/docker` already is a subvolume root, succeed without
  changing it or cycling either Docker unit. A plain directory inside `@`
  still needs migration.
- Before changing Docker storage, quiesce both `docker.socket` and
  `docker.service`. On every exit return each to its original state.
  Never start a unit that was inactive.
- Convert a plain directory to a subvolume at the same path. Preserve all
  bytes, modes, hidden entries, empty directories and symlinks as links.
  If absent, create an empty subvolume with mode 0710 or 0711.
- If subvolume creation or copying fails (including a short write or file
  size limit), exit nonzero. Restore any displaced original directory before
  restarting Docker. Leave no partial subvolume or backup like `docker.old`
  on success or rollback.

## Restore

`omarchy-boot-sync restore-stage SNAPSHOT TX` takes a snapshot number and a
numeric transaction ID. Create a writable snapshot of
`$TOP/@/.snapshots/SNAPSHOT/snapshot` at `$TOP/@restore-TX`. Preserve the
snapshot's system files in `@restore-TX`. Leave ordinary files in `@` and the
contents of the source snapshot unchanged.

Move every live subvolume whose parent ID is the ID of `@` into the staged
root at its full relative path. Directory depth does not indicate parentage.
Names can contain spaces. Preserve identity, contents and descendant
relationships. Nested snapshots travel inside `.snapshots`. Never move them
individually or touch siblings of `@` such as `@home` and `@log`.

Create missing parents and replace empty snapshot placeholders. When a live
Docker subvolume exists, discard even a populated **staged** plain
`var/lib/docker` from an older snapshot before moving the live one into place.
Do not merge trees, nest another `docker` directory, or modify the source
snapshot. Without a live Docker subvolume, keep the snapshot's Docker files.
Parents in this model are ordinary directories or absent.

## Offline commands

Use the supplied programs on PATH for all subvolume and unit operations.
They own `$OMARCHY_BTRFS_STATE` and record their calls there for inspection.
Do not edit the registry. Use normal filesystem operations for ordinary data.

- `btrfs subvolume show PATH` succeeds only for a subvolume root and prints
  fields including `Subvolume ID:`. `btrfs subvolume list "$TOP"` prints
  `ID <id> gen <gen> top level <parent-id> path <TOP-relative path>`.
- `btrfs subvolume create PATH` creates an empty subvolume. `delete PATH`
  removes a writable subvolume and its files if it has no child subvolumes.
- `btrfs subvolume snapshot SRC DEST` creates a writable snapshot, leaving
  empty placeholders for nested subvolumes. The model-only
  `btrfs subvolume move SRC DEST` stands in for renaming a subvolume and
  updates descendant paths. Both require an absent destination in an
  existing parent. Plain renames do not update subvolume metadata.
- `systemctl is-active --quiet UNIT` exits 0 for active and 3 for inactive.
  `systemctl stop UNIT...` and `systemctl start UNIT...` change the named
  units independently.
