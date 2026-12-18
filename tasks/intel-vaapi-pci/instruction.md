Hardware video acceleration setup for Intel GPUs misses several Intel iGPUs
(such as Haswell `8086:0416`, which `lspci` names `"4th Gen Core Processor
Integrated Graphics Controller"` without `"HD Graphics"`), wakes
runtime-suspended GPUs by invoking `lspci`, and misclassifies non-monotonic
Intel PCI device IDs.

Fix both files (both are collected for checking):

- `/app/omarchy/bin/omarchy-hw-intel-vaapi-driver`
- `/app/omarchy/install/hardware/intel/video-acceleration.sh`

Environment notes:

- `omarchy-hw-intel-vaapi-driver` reads PCI sysfs entries from
  `${OMARCHY_PCI_DEVICES_PATH:-/sys/bus/pci/devices}` (`<slot>/vendor`,
  `<slot>/class`, `<slot>/device` in standard Linux hex format like `0x8086`,
  `0x030000`, `0x0416`).
- `install/hardware/intel/video-acceleration.sh` is sourced during setup and
  queues packages via `OMARCHY_PKG_DEFER=1 omarchy-pkg-add ...`.
- `omarchy-pkg-add` and `lspci` are stand-ins under `/usr/local/bin/`.

What must change:

- `omarchy-hw-intel-vaapi-driver` must inspect cached sysfs PCI files under
  `${OMARCHY_PCI_DEVICES_PATH:-/sys/bus/pci/devices}` (never calling `lspci`),
  consider only Intel (`0x8086`) display controllers (`class` starting with
  `0x03`), ignore missing/non-hex `device` files, and print one unique package
  name per line (`intel-media-driver` and/or `libva-intel-driver`), exiting `0`
  if at least one driver is needed or `1` (with no stdout) if none is needed:
  - `libva-intel-driver` (i965): GM45 & 4-Series (`0x2a40`-`0x2a4f`,
    `0x2e00`-`0x2e9f`), Ironlake (`0x0040`-`0x004f`), Sandy/Ivy Bridge
    (`0x0100`-`0x016f`), Bay Trail (`0x0f31`-`0x0f33`; note `0x0f30` is not
    supported), Haswell (`0x0400`-`0x042f`, `0x0a00`-`0x0a2f`,
    `0x0c00`-`0x0c2f`, `0x0d00`-`0x0d2f`), and CherryView/Braswell
    (`0x22b0`-`0x22b3`).
  - `intel-media-driver` (iHD): Broadwell (`0x1600`-`0x16ff`), Broxton
    (`0x0a84`), and Skylake+ (`>= 0x1900`), **excluding** pre-Broadwell
    chipsets whose IDs sit above `0x1600`: 915/945/946/G965/G33
    (`0x2500`-`0x29ff`), GM965 (`0x2a00`-`0x2a1f`), 852/855GM
    (`0x3500`-`0x35ff`), Atom E6xx (`0x4100`-`0x41ff`), Poulsbo
    (`0x8100`-`0x81ff`), and Pineview (`0xa000`-`0xa0ff`).
  - Unsupported pre-GM45 parts, non-Intel GPUs, and non-display Intel devices
    must produce no output and exit `1`.
  - Hybrid Intel+NVIDIA/AMD machines must still output the Intel driver; a
    dual-Intel machine needing both drivers (e.g. Haswell iGPU + Arc dGPU) must
    print both `intel-media-driver` and `libva-intel-driver` (each at most
    once, even if multiple matching GPUs exist).
- `install/hardware/intel/video-acceleration.sh` must use
  `omarchy-hw-intel-vaapi-driver` (not `lspci`) and queue:
  - `intel-media-driver libvpl vpl-gpu-rt` (with `OMARCHY_PKG_DEFER=1`) when
    `intel-media-driver` is reported
  - `libva-intel-driver` (with `OMARCHY_PKG_DEFER=1`) when `libva-intel-driver`
    is reported
  - Nothing (and succeed cleanly) when no Intel VAAPI driver is needed.
