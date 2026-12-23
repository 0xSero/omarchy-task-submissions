On an Omarchy desktop with an AMD Ryzen CPU (integrated graphics) and a discrete
RTX 5090, `/etc/limine-entry-tool.d/amd-gpu-memory.conf` ended up with
`KERNEL_CMDLINE[default]+=" ttm.pages_limit=13750539"` even though the machine
uses a discrete GPU.

Three related problems keep showing up on real systems:

1. Adding a discrete GPU to an APU system (or downgrading RAM to 16 GiB or less)
   leaves the old `amd-gpu-memory.conf` drop-in behind instead of removing it.
2. A machine with an AMD APU or Intel integrated GPU *plus* a discrete NVIDIA or
   discrete Intel display controller still gets `ttm.pages_limit` raised.
3. On a host managing both `limine` and `systemd-boot` (or after a partial
   update where one backend already has the new value and the other is stale or
   missing), `omarchy-apply-gpu-memory` reports the cap is already configured
   and leaves the stale bootloader out of sync.

Fix `/app/bin/omarchy-apply-gpu-memory` and `/app/bin/omarchy-boot-cmdline`.
You can reproduce the failure locally against the synthetic host fixture in
`/app/fixtures/hybrid-desktop`.

Requirements:
- Raise `ttm.pages_limit` to `(MemTotal_KiB - 8 GiB) / page_kib` (when strictly
  greater than half of `MemTotal_KiB / page_kib`, using `getconf PAGESIZE`)
  **only** when the system has at least one eligible unified GPU (an AMD APU
  with `vendor=0x1002` and a `vddnb` label under `hwmon/hwmon*/in1_label`, or
  Intel integrated graphics at `0000:00:02.0` with `vendor=0x8086` bound to the
  `xe` driver) **and** no discrete display controller (`class` starting with
  `0x03`) of any vendor (AMD non-APU, NVIDIA `0x10de`, Intel `0x8086` at any
  PCI address other than `0000:00:02.0`, or any other discrete `0x03*` device).
  Non-display PCI functions (such as `0x04*` audio or `0x0c*` USB controllers)
  must not disqualify an eligible unified GPU.
- Whenever a machine is ineligible (discrete display controller present, no
  eligible unified GPU, an unbound Intel `0000:00:02.0`, or RAM at or below the
  half-RAM threshold), remove any stale `amd-gpu-memory` drop-in across
  bootloader directories and exit 0. Leave unrelated drop-in files untouched.
- When a machine is eligible, ensure **every** managed bootloader backend
  reported by `omarchy-boot-backend --managed` (`limine` and/or `systemd-boot`,
  defaulting to `limine` when `none` or empty) has the exact target
  `ttm.pages_limit=<pages>` drop-in. Skip rewriting (and report that the GPU
  can already map that size) only when every managed backend already matches
  the target value.
- Keep the existing environment seams working: `OMARCHY_AMD_GPU_MEMORY_CONF`,
  `OMARCHY_BOOT_LIMINE_DROPINS`, `OMARCHY_BOOT_CMDLINE_DIR`,
  `OMARCHY_BOOT_BACKENDS`, `OMARCHY_PCI_DEVICES_PATH`, and `OMARCHY_MEMINFO`.
  Keep `omarchy-boot-cmdline set|unset|get` valid for standalone callers too.
