#!/bin/bash
set -euo pipefail

cat <<'EOF' >/app/omarchy/bin/omarchy-hw-intel-vaapi-driver
#!/bin/bash

# omarchy:summary=Print the VAAPI package for each needed Intel GPU driver, if any
# omarchy:hidden=true

pci_devices_path="${OMARCHY_PCI_DEVICES_PATH:-/sys/bus/pci/devices}"

shopt -s nullglob

intel_vaapi_package() {
  local id=$1

  [[ $id =~ ^0x[0-9a-fA-F]+$ ]] || return 1

  local n=$((id))

  # CherryView / Braswell (Gen 8 Atom): i965 only, not iHD.
  if (( n >= 0x22b0 && n <= 0x22b3 )); then
    echo libva-intel-driver
    return 0
  fi

  # GM45 and 4 Series (G45/G43/G41/Q45/B43): first gens in i965's table.
  if (( (n >= 0x2a40 && n <= 0x2a4f) || (n >= 0x2e00 && n <= 0x2e9f) )); then
    echo libva-intel-driver
    return 0
  fi

  # Ironlake, Sandy Bridge, Ivy Bridge, Bay Trail (0x0f30 is not in i965).
  if (( (n >= 0x0040 && n <= 0x004f) || (n >= 0x0100 && n <= 0x016f) || (n >= 0x0f31 && n <= 0x0f33) )); then
    echo libva-intel-driver
    return 0
  fi

  # Haswell (0x04xx / 0x0axx / 0x0cxx / 0x0dxx). Broxton 0x0a84 is not Haswell.
  if (( (n >= 0x0400 && n <= 0x042f) || (n >= 0x0a00 && n <= 0x0a2f) || (n >= 0x0c00 && n <= 0x0c2f) || (n >= 0x0d00 && n <= 0x0d2f) )); then
    echo libva-intel-driver
    return 0
  fi

  # Broadwell: first iHD generation.
  if (( n >= 0x1600 && n <= 0x16ff )); then
    echo intel-media-driver
    return 0
  fi

  # Broxton 0x0a84.
  if (( n == 0x0a84 )); then
    echo intel-media-driver
    return 0
  fi

  # Pre-Broadwell leftovers whose IDs sit above 0x1600. Neither package.
  if (( (n >= 0x2500 && n <= 0x29ff) || (n >= 0x2a00 && n <= 0x2a1f) || (n >= 0x3500 && n <= 0x35ff) || (n >= 0x4100 && n <= 0x41ff) || (n >= 0x8100 && n <= 0x81ff) || (n >= 0xa000 && n <= 0xa0ff) )); then
    return 1
  fi

  # Skylake and later.
  if (( n >= 0x1900 )); then
    echo intel-media-driver
    return 0
  fi

  return 1
}

need_ihd=0
need_i965=0

for device in "$pci_devices_path"/*; do
  [[ -r $device/vendor && -r $device/class && -r $device/device ]] || continue

  vendor=$(< "$device/vendor")
  class=$(< "$device/class")
  devid=$(< "$device/device")

  [[ $vendor == "0x8086" ]] || continue
  [[ $class == 0x03* ]] || continue

  package=$(intel_vaapi_package "$devid") || continue

  if [[ $package == "intel-media-driver" ]]; then
    need_ihd=1
  else
    need_i965=1
  fi
done

if (( need_ihd )); then
  echo intel-media-driver
fi
if (( need_i965 )); then
  echo libva-intel-driver
fi
if (( !need_ihd && !need_i965 )); then
  exit 1
fi
EOF

cat <<'EOF' >/app/omarchy/install/hardware/intel/video-acceleration.sh
# This installs hardware video acceleration for Intel GPUs by PCI device ID.

while IFS= read -r driver; do
  [[ -n $driver ]] || continue
  if [[ $driver == "intel-media-driver" ]]; then
    OMARCHY_PKG_DEFER=1 omarchy-pkg-add intel-media-driver libvpl vpl-gpu-rt
  elif [[ $driver == "libva-intel-driver" ]]; then
    OMARCHY_PKG_DEFER=1 omarchy-pkg-add libva-intel-driver
  fi
done < <(omarchy-hw-intel-vaapi-driver || true)
EOF

chmod 0755 /app/omarchy/bin/omarchy-hw-intel-vaapi-driver
bash -n /app/omarchy/bin/omarchy-hw-intel-vaapi-driver
bash -n /app/omarchy/install/hardware/intel/video-acceleration.sh
