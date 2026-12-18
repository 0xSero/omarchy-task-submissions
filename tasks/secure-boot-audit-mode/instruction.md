On firmware that only supports UEFI Audit Mode (for example, certain Dell
InsydeH2O systems), clearing Secure Boot keys leaves `SetupMode` absent—or sets
`SetupMode=0` with `AuditMode=1`, `SecureBoot=0`, and no Platform Key (`PK`).
Running `omarchy-security-secure-boot` gets stuck telling the user to enter
UEFI Setup Mode instead of enrolling keys. And when a machine already has
`secure_boot=enabled` in its boot state after keys are cleared, the script
still reports that keys are enrolled (or needs attention without offering
re-enrollment) instead of offering to re-enroll Secure Boot keys.

Fix `/app/omarchy/bin/omarchy-security-secure-boot`. Only that file is
collected for checking.

Environment notes:

- `/app/omarchy/bin/omarchy-security-secure-boot` is the stock Omarchy script.
  When invoked as a non-root user (such as `demo`) with
  `OMARCHY_SECURE_BOOT_TEST_ROOT=<dir>`, it reads EFI variables from
  `<dir>/sys/firmware/efi/efivars`, boot state from
  `<dir>/var/lib/omarchy/boot/state`, DMI data from `<dir>/sys/class/dmi/id`,
  and sbctl keys under `<dir>`.
- `sudo`, `gum`, `omarchy-boot-secure`, `omarchy-boot-backend`,
  `omarchy-system`, `omarchy-provision-next-boot`, `omarchy-hw-aarch64`,
  `omarchy-hw-match-device-tree`, `efibootmgr`, `sbctl`, and `systemctl` are
  offline stand-ins under `/usr/local/bin/`.
- EFI variable files under `efivars/` use the standard Linux efivarfs format
  (4-byte attribute header followed by a 1-byte value `0` or `1` for boolean
  variables; `PK-8be4df61-93ca-11d2-aa0d-00e098032b8c` exists when a Platform
  Key is present).

What must change:

- Recognize keyless Audit Mode as writable for key enrollment: when
  `SecureBoot=0` and no `PK` exists, and either `SetupMode` is absent or
  `SetupMode=0` with `AuditMode=1`, allow enrollment (`omarchy-boot-secure
  enable --yes`) instead of looping back to UEFI Setup Mode instructions.
- Audit Mode enrollment writes a new `PK`, so post-enrollment reboot must use
  a normal reboot (`omarchy-system reboot`), not a UEFI firmware reboot
  (unless hardware-specific firmware reboot rules apply).
- Do **not** treat missing `SetupMode` or `AuditMode=1` as writable for Audit
  Mode enrollment when `PK` is present or `SecureBoot=1`.
- Do **not** allow the existing-`sbctl`-keys User Mode fallback unless
  `SetupMode=0`; allow the already-enrolled-CA fallback only when `SetupMode=0`
  or `PK` is present.
- In `handle_configured` (`secure_boot=enabled` in boot state):
  - Only report that keys are enrolled / waiting for reboot or UEFI enable when
    `PK` actually exists.
  - When `PK` is missing and firmware is in `SetupMode=1` or keyless Audit
    Mode, tell the user keys are missing and offer `"Re-enroll Secure Boot
    keys"` (alongside `"Turn off Secure Boot"` and `"Done"`) so choosing
    re-enrollment runs enrollment.

What must keep working:

- Standard `SetupMode=1` enrollment and normal post-enrollment reboot.
- Active Secure Boot (`SecureBoot=1` with `PK` and passing checks), enrolled
  with `SecureBoot=0` and `PK` present (both pending-reboot and UEFI-enable
  paths), existing `sbctl` keys with `SetupMode=0`, already-enrolled CA
  re-enable (including with `SetupMode` absent when `PK` is present), and
  propagating fatal `omarchy-boot-secure status` errors.
