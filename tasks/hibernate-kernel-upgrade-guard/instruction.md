A pacman kernel upgrade can replace `/usr/lib/modules/$(uname -r)/modules.builtin` while the old kernel is still running. Hibernating before reboot then attempts to write a resume image for a kernel that no longer matches, and can corrupt or fail resume on next boot.

Repair hibernation management in `/app` so a running-kernel replacement pauses disk-backed sleep for this boot while still allowing ordinary suspend:

- Existing scripts: `/app/bin/omarchy-hibernation-available`, `/app/bin/omarchy-hibernation-setup`, `/app/bin/omarchy-hibernation-remove`
- Add `/app/bin/omarchy-hibernation-kernel-guard`
- Add `/app/default/libalpm/hooks/90-omarchy-hibernation-kernel.hook`
- Add `/app/migrations/1797565506.sh`

Behavioral contract:

- `omarchy-hibernation-kernel-guard` runs as a pacman PreTransaction target hook for `usr/lib/modules/*/modules.builtin` upgrades/removals. Only when the target list includes the currently running kernel (`uname -r`) does it create a `0644` sleep drop-in owned by the invoking user (root in real pacman/sudo runs; the unprivileged verifier runs as `nobody`) that disables `Hibernation`, `HybridSleep`, and `SuspendThenHibernate`; it must not disable `Suspend`.
- `--check-installed` covers the first update that delivers the hook: it writes the same pause policy if the running kernel's `modules.builtin` is missing or `pacman -Qo` does not report it owned (including a `pacman -Qo` failure); if the file exists and `pacman -Qo` reports it owned, it leaves sleep available. An invalid argument exits 2, and chroot execution (`systemd-detect-virt --chroot`) exits without pausing.
- The hook file at `/app/default/libalpm/hooks/90-omarchy-hibernation-kernel.hook` must match running-kernel module paths and invoke the installed guard via `Exec = /usr/bin/omarchy-hibernation-kernel-guard` (the source lives at `/app/bin/omarchy-hibernation-kernel-guard`). It must contain the exact trigger/action lines: `[Trigger]`, `Operation = Upgrade` and `Operation = Remove` on separate lines, `Type = Path`, `Target = usr/lib/modules/*/modules.builtin`, `[Action]`, `When = PreTransaction`, `NeedsTargets`, and `AbortOnFail`.
- `omarchy-hibernation-available` must report unavailable while the pause policy exists (honor `OMARCHY_HIBERNATION_PAUSE_FILE` if set), while preserving its existing checks for disk sleep state, swap size vs image size, and resume configuration.
- `omarchy-hibernation-setup` must install the hook drop-in and run the guard's `--check-installed` path both when hibernation is already configured and after fresh setup, so a kernel already replaced before setup cannot remain unguarded.
- `omarchy-hibernation-remove` must treat an existing hook/pause as hibernation state, remove both only after the resume configuration teardown succeeds, and leave them in place if teardown fails.
- The migration installs the hook for previously configured hibernation, is idempotent, and when the hook/guard assets are unavailable prints a waiting-for-package message and exits **75** without installing a hook.

Environment note: tests supply offline stubs for runtime tools (`pacman`, `systemd-detect-virt`, `omarchy-boot-*`, and the kernel module path under `/usr/lib/modules/...`); those tools/paths are not present in the task container, so do not spend turns probing for them.

Preserve existing setup/remove behavior: resume device/offset handling, fstab/swap cleanup, initramfs rebuild prompts, failure exits, and "Hibernation is not set up" behavior when nothing is configured.
