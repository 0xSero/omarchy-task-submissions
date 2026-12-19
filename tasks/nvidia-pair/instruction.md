# The second kernel blocks my Omarchy update

I kept Arch Linux as a fallback. After a promotion my update stalls on an
NVIDIA dependency. A later repair migration never gets a chance to run.
On another machine the preview succeeds but the installer picks the wrong
build. Keep both kernels bootable.

Repair /app/preflight.py and /app/transaction.py in this offline model.
Keep the existing function signatures. Both stages receive the same
priority-ordered list of sync records and a mapping of installed kernel
names to target versions. The queue handles empty and DKMS-only systems
as successful no-ops (dkms=True means DKMS covers every installed kernel).

* Each record has repo, name, version and depends (a list of strings).
  The first nvidia-utils record sets the target. Drop only its final
  pkgrel (last hyphen and suffix). Keep epochs. Never downgrade to fit a module.
* For linux use nvidia-open, for linux-omarchy use linux-omarchy-nvidia-open.
  For each installed kernel require exact dependency tokens for both its
  supplied version and nvidia-utils at the target. Other dependencies are
  irrelevant. Module package versions need not match userspace.
* Use the first compatible record per module. A missing userspace or any
  missing match must defer the whole update, including on a direct retry
  of the transaction stage. Never alter the inputs.
* ready(rows, kernels, dkms=False) returns a bool. targets(rows, kernels,
  dkms=False) returns None to defer or a list of repo/name strings in
  kernel mapping order (empty for a no-op). Bare names select the first
  repository. The two stages must agree even when called independently.

This is a synthetic package queue. No real package manager is required.
