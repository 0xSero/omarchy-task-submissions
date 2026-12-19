After Omarchy migrates a workstation from Limine to `systemd-boot`, the EDID
override installer in `/app/bin/drmcru-boot-apply` and
`/app/lib/transaction_common.sh` still misbehaves across six failure modes:

1. If a stale Limine drop-in exists at `$LIMINE_DROPIN`, the installer updates
   that dead file instead of asking `omarchy-boot-backend` which boot loader
   Omarchy manages. It also fails to refuse unsupported backends cleanly.
2. Connector and path validation misses Linux DRM prefix collisions (for example
   mapping `DP-1` when `DP-10` is present), duplicate connector names across
   multiple DRM cards, path traversal in firmware names, symlinks on managed
   directories/files, oversized (> 32 KiB) or empty EDIDs, and `EDID_SHA256`
   mismatches.
3. The script overwrites `$CMDLINE_DIR/drmcru-edid.conf` even when the user
   placed unrelated kernel parameters in it, and proceeds even when another
   kernel command-line source already defines `drm.edid_firmware=` (the kernel
   honors only the last occurrence).
4. Initramfs verification checks only that a file exists after `lsinitcpio
   --extract`, missing firmware byte mismatches against a pre-rebuild private
   snapshot, symlink escapes outside the extraction directory, boot images
   outside `$BOOT_STORE/images/`, `manifest` `CMDLINE=` mismatches, zero
   produced boot images, `omarchy-boot-sync verify` failures, and post-rebuild
   tampering with installed firmware.
5. On failure after `omarchy-boot-rebuild` has run, rollback restores config and
   firmware files but does not rebuild and verify the restored boot images,
   leaves temporary backup/new files behind, or deletes `$PACKAGE_LOCK` even
   when another process owns the lock.
6. Removing one connector's override deletes the EDID firmware file even when
   another connector mapping in `drmcru-edid.conf` still references that same
   file (and fails to ensure removed unshared firmware is absent from rebuilt
   initramfs images).

Repair `/app/lib/transaction_common.sh` and `/app/bin/drmcru-boot-apply`.

CLI and environment contract:

- Invocation:
  `/app/bin/drmcru-boot-apply <add|remove> <connector> <edid_name> [edid_source]`
- Configurable paths (all honored via environment variables, defaulting to
  standard paths under `ROOT_DIR=/`):
  - `DRM_ROOT` (default `/sys/class/drm`)
  - `BOOT_STORE` (default `$ROOT_DIR/var/lib/omarchy/boot`)
  - `CMDLINE_DIR` (default `$ROOT_DIR/etc/cmdline.d`)
  - `MKINIT_DROPIN_DIR` (default `$ROOT_DIR/etc/mkinitcpio.conf.d`)
  - `FIRMWARE_ROOT` (default `$ROOT_DIR/usr/lib/firmware`)
  - `PACKAGE_LOCK` (default `$ROOT_DIR/var/lib/pacman/db.lck`)
  - `LIMINE_DROPIN` (default `$ROOT_DIR/etc/limine-entry-tool.d/drmcru.conf`)
  - `EDID_SHA256` (optional expected SHA-256 hex digest for `edid_source` on `add`)
- Tools on `PATH`:
  - `omarchy-boot-backend` prints the active boot loader (`systemd-boot` or another value).
  - `omarchy-boot-sync cmdline` prints the assembled kernel command line;
    `omarchy-boot-sync verify` verifies published boot images.
  - `omarchy-boot-rebuild` builds boot images under `$BOOT_STORE/images/` and
    updates `$BOOT_STORE/current/*` symlinks (each pointing to a directory
    containing `manifest` with a `CMDLINE=...` line and `initramfs.img`).
  - `lsinitcpio --extract <image>` extracts `initramfs.img` into the current
    working directory.
- Managed files:
  - `$CMDLINE_DIR/drmcru-edid.conf` holds a single `drm.edid_firmware=...`
    parameter with comma-separated `<connector>:edid/<file>` mappings (or is
    removed when no mappings remain).
  - `$MKINIT_DROPIN_DIR/drmcru-edid.conf` holds a `FILES=(...)` array listing
    the absolute firmware paths (`$FIRMWARE_ROOT/edid/<file>`) currently
    referenced by `drmcru-edid.conf` (or is removed when empty).
  - `$FIRMWARE_ROOT/edid/<edid_name>` stores the installed EDID binary.
- Must acquire `$PACKAGE_LOCK` atomically (`noclobber`) with a PID marker and
  remove it on exit only if this process created it.
- Keep healthy `add`, multi-connector `add`/update, shared-firmware `remove`,
  and final `remove` workflows working cleanly.
