# Repair the Omarchy ARM package upgrade

I am running an ARM64 Omarchy VM with systemd-boot and Arch Linux ARM. I want the same package-owned stable Omarchy release as my x86_64 machine. During the upgrade, the Omarchy runtime package wanted Limine integration packages unavailable on ARM. I bypassed that dependency check temporarily to inspect the settings package. The next kernel upgrade could not generate its initramfs:

```
==> ERROR: Hook 'btrfs-overlayfs' cannot be found
==> ERROR: module not found: 'thunderbolt'
==> WARNING: errors were encountered during the build
```

Fix the two Bash PKGBUILD recipes under `/app/recipes`. The offline reproduction is `bash /app/reproduce.sh`; it stages both target architectures from a small representative source tree and reports package dependencies, backup paths and initramfs compatibility. It models the relevant package and kernel behavior from the incident without booting a VM.

Requirements:

- On aarch64, the runtime package must retain Snapper and common desktop dependencies but install without requiring the Limine stack. Keep the exact-version dependency on its sibling settings package.
- ARM must retain its native kernel/initramfs configuration. Do not ship the two incompatible Omarchy initramfs drop-ins or declare nonexistent package files as backup paths.
- Preserve all unrelated settings, including the Snapper template, and keep the existing x86_64 Limine dependencies, both initramfs drop-ins and their backup declarations intact.
- Settings must remain independently installable in the live environment without pulling in the bootloader integration.
- Build the correct target even when the build machine has a different architecture. Packaging must leave the source tree unchanged so the other target can be built from it afterward.

Only the two recipes are the deliverables. The verifier stages fresh packages with independent source fixtures and checks their effective metadata and installed files. There is no need for networking, privileged operations, an actual kernel upgrade or a reboot.
