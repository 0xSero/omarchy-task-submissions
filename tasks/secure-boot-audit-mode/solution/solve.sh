#!/bin/bash
set -euo pipefail

python3 - <<'PY'
from pathlib import Path

path = Path("/app/omarchy/bin/omarchy-security-secure-boot")
text = path.read_text()

replacements = [
    (
        '''ca_enrolled() {
  local out
  out=$(sudo omarchy-boot-secure status 2>/dev/null || true)
  [[ $out == *"PASS  omarchy CA in db"* ]]
}''',
        '''ca_enrolled() {
  local out
  out=$(sudo omarchy-boot-secure status 2>/dev/null || true)
  [[ $out == *"PASS  omarchy CA in db"* ]]
}

has_pk() {
  [[ -e $EFIVARS_DIR/PK-$EFI_GLOBAL_GUID ]]
}

# Some Audit Mode firmware omits SetupMode or exposes AuditMode=1 with SetupMode=0.
firmware_writable() {
  { [[ ! -e $EFIVARS_DIR/SetupMode-$EFI_GLOBAL_GUID ]] ||
    [[ $(efivar_bool SetupMode) == "0" && $(efivar_bool AuditMode) == "1" ]]; } &&
    [[ $(efivar_bool SecureBoot) == "0" ]] &&
    ! has_pk
}''',
    ),
    (
        '''  elif [[ $sb == "0" ]] && boot_chain_ready "$status_out" && is_pending_reboot &&''',
        '''  elif [[ $sb == "0" ]] && has_pk && boot_chain_ready "$status_out" && is_pending_reboot &&''',
    ),
    (
        '''  elif [[ $sb == "0" ]] && boot_chain_ready "$status_out"; then''',
        '''  elif [[ $sb == "0" ]] && has_pk && boot_chain_ready "$status_out"; then''',
    ),
    (
        '''    choice=$(choose --header "" "Re-enroll Secure Boot keys" "Turn off Secure Boot" "Done")
  else''',
        '''    choice=$(choose --header "" "Re-enroll Secure Boot keys" "Turn off Secure Boot" "Done")
  elif ! has_pk && { [[ $(efivar_bool SetupMode) == "1" ]] || firmware_writable; }; then
    printf '\\033[1;33mSecure Boot keys are missing\\033[0m\\nOmarchy is still configured to use Secure Boot.\\n\\n'
    print_status "$status_out"
    echo ""
    choice=$(choose --header "" "Re-enroll Secure Boot keys" "Turn off Secure Boot" "Done")
  else''',
    ),
    (
        '''  local win=0 setup_mode ready_reason=""
  if has_windows; then
    win=1
  fi
  setup_mode=$(efivar_bool SetupMode)

  if [[ $setup_mode == "1" ]]; then
    ready_reason="UEFI Setup Mode is active."
  elif ca_enrolled; then
    ready_reason="Omarchy's Root CA is already enrolled in firmware."
  elif has_sbctl_keys; then
    ready_reason="Existing sbctl keys found — Omarchy appends its Root CA without replacing your keys."
  fi''',
        '''  local win=0 setup_mode ready_reason="" enrolled_new_pk=0
  if has_windows; then
    win=1
  fi
  setup_mode=$(efivar_bool SetupMode)

  if [[ $setup_mode == "1" ]]; then
    ready_reason="UEFI Setup Mode is active."
    enrolled_new_pk=1
  elif firmware_writable; then
    ready_reason="Omarchy can enroll its keys in Audit Mode."
    enrolled_new_pk=1
  elif { [[ $setup_mode == "0" ]] || has_pk; } && ca_enrolled; then
    ready_reason="Omarchy's Root CA is already enrolled in firmware."
  elif [[ $setup_mode == "0" ]] && has_sbctl_keys; then
    ready_reason="Existing sbctl keys found — Omarchy appends its Root CA without replacing your keys."
  fi''',
    ),
    (
        '''  elif [[ $setup_mode != "1" && $(efivar_bool SecureBoot) == "0" ]]; then''',
        '''  elif (( ! enrolled_new_pk )) && [[ $(efivar_bool SecureBoot) == "0" ]]; then''',
    ),
]

for old, new in replacements:
    assert old in text, f"Missing expected block:\n{old}"
    text = text.replace(old, new, 1)

path.write_text(text)
PY

chmod 0755 /app/omarchy/bin/omarchy-security-secure-boot
bash -n /app/omarchy/bin/omarchy-security-secure-boot
