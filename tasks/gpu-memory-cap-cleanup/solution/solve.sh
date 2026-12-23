#!/bin/bash
set -euo pipefail

cat > /app/bin/omarchy-boot-cmdline <<'EOF'
#!/bin/bash

# omarchy:summary=Set, remove or show a named group of kernel command line parameters
# omarchy:args=set NAME PARAMS... | unset NAME | get NAME
# omarchy:hidden=true
# omarchy:requires-sudo=true

set -euo pipefail

LIMINE_DIR=${OMARCHY_BOOT_LIMINE_DROPINS:-/etc/limine-entry-tool.d}
CMDLINE_DIR=${OMARCHY_BOOT_CMDLINE_DIR:-/etc/cmdline.d}

usage() {
  echo "Usage: omarchy-boot-cmdline set NAME PARAMS... | unset NAME | get NAME" >&2
  exit 2
}

(($# >= 2)) || usage
action=$1 name=$2
shift 2
(LC_ALL=C; [[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]) || { echo "Invalid group name: $name" >&2; exit 2; }

mapfile -t backends < <(omarchy-boot-backend --managed)
[[ ${backends[*]} == "none" || ${#backends[@]} == 0 ]] && backends=(limine)

read_backend() {
  local backend=$1
  case $backend in
  limine)
    [[ -f $LIMINE_DIR/$name.conf ]] || return 1
    sed -n 's/^KERNEL_CMDLINE\[default\]+="[[:space:]]*\(.*\)"[[:space:]]*$/\1/p' "$LIMINE_DIR/$name.conf" | paste -sd' ' - | tr -s '[:space:]' ' ' | sed 's/^ //; s/ $//'
    ;;
  systemd-boot)
    [[ -f $CMDLINE_DIR/$name.conf ]] || return 1
    { grep -v '^[[:space:]]*#' "$CMDLINE_DIR/$name.conf" || true; } | tr -s '[:space:]' ' ' | sed 's/^ //; s/ $//'
    ;;
  *)
    return 1
    ;;
  esac
}

case $action in
set)
  (($#)) || usage
  params="$*"
  [[ $params != *'"'* && $params != *$'\n'* ]] || { echo "Parameters cannot contain quotes or newlines" >&2; exit 2; }
  for backend in "${backends[@]}"; do
    case $backend in
    limine)
      mkdir -p "$LIMINE_DIR"
      printf 'KERNEL_CMDLINE[default]+=" %s"\n' "$params" >"$LIMINE_DIR/$name.conf.new"
      mv -f "$LIMINE_DIR/$name.conf.new" "$LIMINE_DIR/$name.conf"
      ;;
    systemd-boot)
      mkdir -p "$CMDLINE_DIR"
      printf '%s\n' "$params" >"$CMDLINE_DIR/$name.conf.new"
      mv -f "$CMDLINE_DIR/$name.conf.new" "$CMDLINE_DIR/$name.conf"
      ;;
    esac
  done
  ;;
unset)
  (($# == 0)) || usage
  rm -f "$LIMINE_DIR/$name.conf" "$CMDLINE_DIR/$name.conf"
  ;;
get)
  (($# == 0)) || usage
  first=""
  have_first=false
  for backend in "${backends[@]}"; do
    if ! val=$(read_backend "$backend"); then
      exit 0
    fi
    if [[ $have_first == false ]]; then
      first=$val
      have_first=true
    elif [[ $val != "$first" ]]; then
      exit 0
    fi
  done
  if [[ $have_first == true && -n $first ]]; then
    printf '%s\n' "$first"
  fi
  ;;
*)
  usage
  ;;
esac
EOF

cat > /app/bin/omarchy-apply-gpu-memory <<'EOF'
#!/bin/bash

# omarchy:summary=Let an integrated AMD or Intel GPU map all of RAM but 8 GiB from the next boot
# omarchy:requires-sudo=true
# omarchy:hidden=true

set -euo pipefail

if [[ -n ${OMARCHY_AMD_GPU_MEMORY_CONF:-} ]]; then
  drop_in="$OMARCHY_AMD_GPU_MEMORY_CONF"
  limine_dir="$(dirname "$drop_in")"
  group_name="$(basename "$drop_in" .conf)"
else
  limine_dir="${OMARCHY_BOOT_LIMINE_DROPINS:-/etc/limine-entry-tool.d}"
  group_name="amd-gpu-memory"
fi

pci_devices_path="${OMARCHY_PCI_DEVICES_PATH:-/sys/bus/pci/devices}"
meminfo="${OMARCHY_MEMINFO:-/proc/meminfo}"
reserve_kib=$(( 8 * 1024 * 1024 ))

cmdline() {
  OMARCHY_BOOT_LIMINE_DROPINS="$limine_dir" omarchy-boot-cmdline "$1" "$group_name" "${@:2}"
}

amd_apu() {
  local label

  for label in "$1"/hwmon/hwmon*/in1_label; do
    [[ -r $label && $(< "$label") == "vddnb" ]] && return 0
  done
  return 1
}

unified_gpu() {
  local device vendor drv unified=false

  shopt -s nullglob
  for device in "$pci_devices_path"/*; do
    [[ -r $device/class && -r $device/vendor ]] || continue
    [[ $(< "$device/class") == 0x03* ]] || continue
    vendor=$(< "$device/vendor")
    if [[ $vendor == "0x1002" ]]; then
      amd_apu "$device" || return 1
      unified=true
    elif [[ $vendor == "0x8086" && ${device##*/} == "0000:00:02.0" ]]; then
      if [[ -e $device/driver ]]; then
        drv=$(basename "$(readlink -f "$device/driver")")
        [[ $drv == "xe" ]] && unified=true
      fi
    else
      # Any other display controller (NVIDIA 0x10de, discrete Intel Arc, etc.) is discrete.
      return 1
    fi
  done
  [[ $unified == "true" ]]
}

if ! unified_gpu; then
  cmdline unset
  exit 0
fi

total_kib=$(awk '$1 == "MemTotal:" { print $2 }' "$meminfo")
page_kib=$(( $(getconf PAGESIZE) / 1024 ))
pages=$(( (total_kib - reserve_kib) / page_kib ))

if (( pages <= total_kib / 2 / page_kib )); then
  cmdline unset
  exit 0
fi

if [[ $(cmdline get) == "ttm.pages_limit=$pages" ]]; then
  echo "The GPU can already map $(( pages * page_kib / 1024 / 1024 )) GiB"
else
  cmdline set "ttm.pages_limit=$pages"
  echo "Letting the GPU map $(( pages * page_kib / 1024 / 1024 )) GiB from the next boot"
fi
EOF

chmod +x /app/bin/omarchy-apply-gpu-memory /app/bin/omarchy-boot-cmdline
