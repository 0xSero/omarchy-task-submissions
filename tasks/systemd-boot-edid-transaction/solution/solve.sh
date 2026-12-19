#!/bin/bash
set -eu

cat > /app/lib/transaction_common.sh <<'SH'
#!/bin/bash
# Shared helpers for drmcru boot transactions.

BACKUP_SUFFIX=".drmcru.$(date +%Y%m%d-%H%M%S-%N)-$$.bak"

die() {
  echo "[ERR] $*" >&2
  exit 1
}

backup_file() {
  local file="$1"
  local previous
  [[ ! -L $file ]] || die "Configuration or firmware is a symlink: $file"
  for previous in "${BACKUP_ORIGINALS[@]:-}" "${NEW_PATHS[@]:-}"; do
    [[ -n $previous && $previous == "$file" ]] && return 0
  done
  if [[ -e $file ]]; then
    [[ -f $file && ! -L $file ]] || die "Not a regular configuration file: $file"
    cp -a -- "$file" "${file}${BACKUP_SUFFIX}"
    BACKUP_ORIGINALS+=("$file")
    BACKUP_PATHS+=("${file}${BACKUP_SUFFIX}")
  else
    NEW_PATHS+=("$file")
  fi
}

check_mapping() {
  local mapping="$1"
  local name file path other
  local matches=0

  name="${mapping%%:*}"
  file="${mapping#*:}"
  [[ $mapping == "$file" ]] && name=""

  [[ $file =~ ^[A-Za-z0-9_./-]+$ ]] \
    && [[ $file != /* && "/$file/" != *"/../"* && "/$file/" != *"/./"* ]] \
    || die "Unsafe firmware mapping: $mapping"

  if [[ -n $name ]]; then
    [[ $name =~ ^[A-Za-z0-9._-]+$ ]] || die "Unsafe connector name: $name"
    for path in "$DRM_ROOT"/card*-*/status; do
      [[ -e $path ]] || continue
      other="${path%/status}"
      other="${other##*/}"
      other="${other#*-}"
      if [[ $other == "$name"* ]]; then
        [[ $other == "$name" ]] || die "Connector mapping $name also matches $other in Linux"
        matches=$((matches + 1))
      fi
    done
    (( matches <= 1 )) || die "Connector $name exists on multiple DRM devices"
    if [[ $OPERATION == add && $name == "$CONNECTOR" ]]; then
      (( matches == 1 )) || die "Connector $name is not available"
    fi
  fi
}
SH

cat > /app/bin/drmcru-boot-apply <<'SH'
#!/bin/bash
set -Eeuo pipefail
shopt -s nullglob
shopt -s inherit_errexit

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/transaction_common.sh
source "$SCRIPT_DIR/../lib/transaction_common.sh"

OPERATION="${1:-}"
CONNECTOR="${2:-}"
EDID_NAME="${3:-}"
EDID_SOURCE="${4:-}"

[[ $OPERATION == add || $OPERATION == remove ]] || die "Operation must be add or remove"
[[ -n $CONNECTOR && -n $EDID_NAME ]] || die "Usage: drmcru-boot-apply <add|remove> <connector> <edid_name> [edid_source]"
[[ $CONNECTOR =~ ^[A-Za-z0-9._-]+$ && $EDID_NAME =~ ^[A-Za-z0-9._-]+$ && $EDID_NAME != . && $EDID_NAME != .. ]] \
  || die "Unsafe connector or EDID file name"

ROOT_DIR="${ROOT_DIR:-/}"
ROOT_DIR="${ROOT_DIR%/}"
DRM_ROOT="${DRM_ROOT:-/sys/class/drm}"
BOOT_STORE="${BOOT_STORE:-${ROOT_DIR}/var/lib/omarchy/boot}"
CMDLINE_DIR="${CMDLINE_DIR:-${ROOT_DIR}/etc/cmdline.d}"
MKINIT_DROPIN_DIR="${MKINIT_DROPIN_DIR:-${ROOT_DIR}/etc/mkinitcpio.conf.d}"
FIRMWARE_ROOT="${FIRMWARE_ROOT:-${ROOT_DIR}/usr/lib/firmware}"
PACKAGE_LOCK="${PACKAGE_LOCK:-${ROOT_DIR}/var/lib/pacman/db.lck}"

CMDLINE_DROPIN="${CMDLINE_DIR}/drmcru-edid.conf"
MKINIT_DROPIN="${MKINIT_DROPIN_DIR}/drmcru-edid.conf"
FIRMWARE_TARGET="${FIRMWARE_ROOT}/edid/${EDID_NAME}"

declare -a BACKUP_ORIGINALS=() BACKUP_PATHS=() NEW_PATHS=() NEW_DIRS=()
MUTATED=0
REBUILT=0
COMMITTED=0
PACKAGE_LOCK_OWNED=0
TX=""

finish() {
  local status="$?" failed=0 i
  trap - EXIT HUP INT TERM
  set +e
  if [[ $COMMITTED -eq 0 && $MUTATED -eq 1 ]]; then
    for (( i = ${#BACKUP_ORIGINALS[@]} - 1; i >= 0; i-- )); do
      cp -a --remove-destination -- "${BACKUP_PATHS[$i]}" "${BACKUP_ORIGINALS[$i]}" || failed=1
      cmp -s -- "${BACKUP_PATHS[$i]}" "${BACKUP_ORIGINALS[$i]}" || failed=1
    done
    for i in "${NEW_PATHS[@]}"; do
      rm -f -- "$i" || failed=1
    done
    for (( i = ${#NEW_DIRS[@]} - 1; i >= 0; i-- )); do
      rmdir -- "${NEW_DIRS[$i]}" 2>/dev/null || true
    done
    if [[ $REBUILT -eq 1 && $failed -eq 0 ]]; then
      omarchy-boot-rebuild >&2 || failed=1
      [[ $failed -ne 0 ]] || omarchy-boot-sync verify >&2 || failed=1
    fi
    if [[ $failed -eq 0 ]]; then
      for i in "${BACKUP_PATHS[@]}"; do
        rm -f -- "$i" || true
      done
    else
      status=1
    fi
  fi
  if [[ $PACKAGE_LOCK_OWNED -eq 1 && "$(cat "$PACKAGE_LOCK" 2>/dev/null)" == "drmcru-$$" ]]; then
    rm -f -- "$PACKAGE_LOCK"
  fi
  if [[ -n $TX && $failed -eq 0 ]]; then
    rm -rf -- "$TX"
  fi
  exit "$status"
}
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

edid_parameters() {
  { printf '%s\n' "$1" | grep -oE '(^|[[:space:]])["'\'']?drm\.edid_firmware=' || true; } | wc -l
}

strip_edid_params() {
  awk '
    {
      for (i = 1; i <= NF; i++) {
        tok = $i
        gsub(/^["'\'']|["'\'']$/, "", tok)
        if (tok !~ /^drm\.edid_firmware=/) {
          print $i
        }
      }
    }
  ' <<<"$1"
}

extract_mappings() {
  awk '
    {
      for (i = 1; i <= NF; i++) {
        tok = $i
        gsub(/^["'\'']|["'\'']$/, "", tok)
        if (tok ~ /^drm\.edid_firmware=/) {
          val = substr(tok, length("drm.edid_firmware=") + 1)
          n = split(val, parts, ",")
          for (j = 1; j <= n; j++) {
            if (parts[j] != "") print parts[j]
          }
        }
      }
    }
  ' <<<"$1"
}

check_image() {
  local image="$1" name="$2" extract="$TX/extract" file actual resolved
  [[ -s $image ]] || die "Boot image $name has no initramfs"
  rm -rf -- "$extract"
  mkdir -p -- "$extract"
  (cd "$extract" && lsinitcpio --extract "$image" >/dev/null)
  for file in "${FIRMWARE_FILES[@]}"; do
    actual="$extract/usr/lib/firmware/$file"
    [[ -e $actual || -L $actual ]] || actual="$extract/lib/firmware/$file"
    resolved="$(realpath -e -- "$actual")" || die "Boot image $name lacks firmware: $file"
    [[ $resolved == "$extract/"* ]] || die "Firmware escapes extracted image: $file"
    cmp -s -- "$TX/firmware/$file" "$resolved" || die "Boot image $name contains mismatched firmware: $file"
  done
  if [[ $OPERATION == remove && $KEEP_FIRMWARE -eq 0 ]]; then
    [[ ! -e "$extract/usr/lib/firmware/edid/$EDID_NAME" \
      && ! -L "$extract/usr/lib/firmware/edid/$EDID_NAME" \
      && ! -e "$extract/lib/firmware/edid/$EDID_NAME" \
      && ! -L "$extract/lib/firmware/edid/$EDID_NAME" ]] \
      || die "Boot image $name still contains removed EDID: $EDID_NAME"
  fi
  rm -rf -- "$extract"
}

for tool in omarchy-boot-backend omarchy-boot-sync omarchy-boot-rebuild lsinitcpio sha256sum realpath; do
  command -v "$tool" >/dev/null || die "Required tool missing: $tool"
done

backend="$(omarchy-boot-backend)" || die "Could not determine active Omarchy boot backend"
[[ $backend == systemd-boot ]] || die "Unsupported boot backend: $backend"
[[ -d "$BOOT_STORE/current" ]] || die "Omarchy boot store missing: $BOOT_STORE"

if [[ $OPERATION == add ]]; then
  [[ -n $EDID_SOURCE && -f $EDID_SOURCE && ! -L $EDID_SOURCE && -s $EDID_SOURCE ]] \
    || die "EDID source must be a non-empty regular file: $EDID_SOURCE"
fi

for directory in "$CMDLINE_DIR" "$MKINIT_DROPIN_DIR" "$FIRMWARE_ROOT" "${FIRMWARE_TARGET%/*}"; do
  [[ ! -L $directory ]] || die "Managed directory is a symlink: $directory"
done
for path in "$CMDLINE_DROPIN" "$MKINIT_DROPIN" "$FIRMWARE_TARGET"; do
  [[ ! -L $path ]] || die "Managed path is a symlink: $path"
done
[[ ! -e $CMDLINE_DROPIN || -f $CMDLINE_DROPIN ]] || die "$CMDLINE_DROPIN must be a regular file"
[[ ! -e $MKINIT_DROPIN || -f $MKINIT_DROPIN ]] || die "$MKINIT_DROPIN must be a regular file"

if [[ $OPERATION == add ]]; then
  check_mapping "${CONNECTOR}:edid/${EDID_NAME}"
fi

mkdir -p -- "$(dirname "$PACKAGE_LOCK")"
(
  set -o noclobber
  printf 'drmcru-%s' "$$" >"$PACKAGE_LOCK"
) 2>/dev/null || die "Another package or boot transaction holds $PACKAGE_LOCK"
PACKAGE_LOCK_OWNED=1

TX="$(mktemp -d)"
chmod 700 "$TX"
mkdir -p -- "$TX/firmware"

if [[ $OPERATION == add ]]; then
  head -c 32769 -- "$EDID_SOURCE" >"$TX/edid.bin"
  edid_size="$(stat -c %s "$TX/edid.bin")"
  (( edid_size > 0 && edid_size <= 32768 )) || die "EDID size out of bounds (1..32768 bytes)"
  if [[ -n ${EDID_SHA256:-} ]]; then
    actual_sha="$(sha256sum "$TX/edid.bin" | awk '{print $1}')"
    [[ $actual_sha == "$EDID_SHA256" ]] || die "EDID source SHA-256 mismatch"
  fi
fi

owned=""
if [[ -f $CMDLINE_DROPIN ]]; then
  owned="$(grep -v '^[[:space:]]*#' "$CMDLINE_DROPIN" | tr -s '[:space:]' ' ' | sed 's/^ //; s/ $//' || true)"
fi
[[ -z $(strip_edid_params "$owned") ]] \
  || die "$CMDLINE_DROPIN holds settings other than drm.edid_firmware"

assembled="$(omarchy-boot-sync cmdline)" || die "Could not read assembled kernel command line"
[[ $(edid_parameters "$assembled") -eq $(edid_parameters "$owned") ]] \
  || die "Another kernel command-line source already defines drm.edid_firmware"

declare -a new_mappings=()
while IFS= read -r item; do
  [[ -n $item ]] || continue
  if [[ ${item%%:*} != "$CONNECTOR" ]]; then
    new_mappings+=("$item")
  fi
done < <(extract_mappings "$owned")

if [[ $OPERATION == add ]]; then
  new_mappings+=("${CONNECTOR}:edid/${EDID_NAME}")
fi

KEEP_FIRMWARE=0
declare -a FIRMWARE_FILES=()
declare -A seen_fw=()
for item in "${new_mappings[@]}"; do
  check_mapping "$item"
  rel="${item#*:}"
  if [[ -z ${seen_fw[$rel]+x} ]]; then
    seen_fw["$rel"]=1
    FIRMWARE_FILES+=("$rel")
  fi
  if [[ $rel == "edid/${EDID_NAME}" ]]; then
    KEEP_FIRMWARE=1
  fi
done

for directory in "$CMDLINE_DIR" "$MKINIT_DROPIN_DIR" "${FIRMWARE_TARGET%/*}"; do
  if [[ ! -d $directory ]]; then
    NEW_DIRS+=("$directory")
  fi
done

MUTATED=1
backup_file "$CMDLINE_DROPIN"
backup_file "$MKINIT_DROPIN"
if [[ $OPERATION == add || $KEEP_FIRMWARE -eq 0 ]]; then
  backup_file "$FIRMWARE_TARGET"
fi

mkdir -p -- "$CMDLINE_DIR" "$MKINIT_DROPIN_DIR" "${FIRMWARE_TARGET%/*}"

if (( ${#new_mappings[@]} > 0 )); then
  joined=$(IFS=','; printf '%s' "${new_mappings[*]}")
  printf '# EDID overrides managed by drmcru: one mapping per connector.\ndrm.edid_firmware=%s\n' "$joined" >"$TX/cmdline-dropin"
  install -m 0644 -- "$TX/cmdline-dropin" "$CMDLINE_DROPIN"
else
  rm -f -- "$CMDLINE_DROPIN"
fi

if [[ $OPERATION == add ]]; then
  install -D -m 0644 -- "$TX/edid.bin" "$FIRMWARE_TARGET"
elif [[ $KEEP_FIRMWARE -eq 0 ]]; then
  rm -f -- "$FIRMWARE_TARGET"
fi

declare -a fw_abs=()
for rel in "${FIRMWARE_FILES[@]}"; do
  [[ -f "$FIRMWARE_ROOT/$rel" && ! -L "$FIRMWARE_ROOT/$rel" ]] \
    || die "Referenced EDID firmware is missing: $rel"
  mkdir -p -- "$(dirname "$TX/firmware/$rel")"
  cp -- "$FIRMWARE_ROOT/$rel" "$TX/firmware/$rel"
  if [[ $OPERATION == add && $rel == "edid/${EDID_NAME}" ]]; then
    cmp -s -- "$TX/edid.bin" "$TX/firmware/$rel" || die "Installed firmware differs from authorized EDID"
  fi
  fw_abs+=("${FIRMWARE_ROOT}/${rel}")
done

if (( ${#fw_abs[@]} > 0 )); then
  printf 'FILES=(%s)\n' "${fw_abs[*]}" >"$TX/mkinit-dropin"
  install -m 0644 -- "$TX/mkinit-dropin" "$MKINIT_DROPIN"
else
  rm -f -- "$MKINIT_DROPIN"
fi

expected_cmdline="$(omarchy-boot-sync cmdline)" || die "Could not read expected kernel command line"
expected_mappings="$(printf '%s\n' "${new_mappings[@]}")"
actual_mappings="$(extract_mappings "$expected_cmdline")"
[[ $actual_mappings == "$expected_mappings" ]] \
  || die "Assembled kernel command line does not match expected EDID mappings"

REBUILT=1
omarchy-boot-rebuild || die "omarchy-boot-rebuild failed"

store_real="$(realpath -e -- "$BOOT_STORE")"
images=0
for link in "$BOOT_STORE/current/"*; do
  [[ -L $link ]] || continue
  name="${link##*/}"
  image_dir="$(realpath -e -- "$link")" || die "Boot image for $name is missing"
  [[ $image_dir == "$store_real/images/"* ]] || die "Boot image $name points outside $BOOT_STORE/images"
  [[ -f "$image_dir/manifest" ]] || die "Boot image $name lacks manifest"
  built_cmdline="$(sed -n 's/^CMDLINE=//p' "$image_dir/manifest" | tail -n 1)"
  [[ $built_cmdline == "$expected_cmdline" ]] || die "Boot image $name manifest CMDLINE mismatch"
  check_image "$image_dir/initramfs.img" "$name"
  images=$((images + 1))
done
(( images > 0 )) || die "omarchy-boot-rebuild produced no boot images"

omarchy-boot-sync verify || die "omarchy-boot-sync verify failed"

for rel in "${FIRMWARE_FILES[@]}"; do
  cmp -s -- "$TX/firmware/$rel" "$FIRMWARE_ROOT/$rel" \
    || die "Installed firmware was modified after rebuild: $rel"
done

if [[ $OPERATION == add ]]; then
  check_mapping "${CONNECTOR}:edid/${EDID_NAME}"
fi

COMMITTED=1
echo "[OK] $images boot image(s) rebuilt and verified."
SH

chmod +x /app/bin/drmcru-boot-apply
