#!/bin/bash
set -euo pipefail

# 1. Fix /app/omarchy/default/systemd/system-sleep/fprintd-resume
cat <<'EOF' >/app/omarchy/default/systemd/system-sleep/fprintd-resume
#!/bin/bash

# Suspend can wedge fprintd's claim; restart it after resume to clear it.
# Upstream: https://gitlab.freedesktop.org/libfprint/fprintd/-/issues/173

if [[ $1 == "post" ]]; then
  # user.slice stays frozen until this hook returns; enqueue rather than wait.
  systemctl --no-block try-restart fprintd.service 2>/dev/null || true
fi
EOF
chmod 0755 /app/omarchy/default/systemd/system-sleep/fprintd-resume

python3 - <<'PY'
from pathlib import Path

# 2. Fix /app/omarchy/bin/omarchy-apply-lock
p_apply = Path("/app/omarchy/bin/omarchy-apply-lock")
text = p_apply.read_text()
old_apply = """if [[ -x /usr/bin/fprintd-list ]] &&
  /usr/bin/fprintd-list "$target_user" 2>/dev/null | grep -qi finger; then
  echo "Configuring lock screen fingerprint authentication..."
  as_root tee /etc/pam.d/omarchy-lock-fingerprint >/dev/null <<'EOF'
#%PAM-1.0
auth       required                    pam_fprintd.so
account    include                     system-local-login
EOF
else
  as_root rm -f /etc/pam.d/omarchy-lock-fingerprint
fi"""

new_apply = """# Install resume recovery alongside fingerprint PAM, so setup and upgrades
# cannot leave one configured without the other.
resume_hook_src="$OMARCHY_PATH/default/systemd/system-sleep/fprintd-resume"
resume_hook_dst=/usr/lib/systemd/system-sleep/fprintd-resume
stop_timeout_src="$OMARCHY_PATH/default/systemd/system/fprintd.service.d/10-stop-timeout.conf"
stop_timeout_dst=/etc/systemd/system/fprintd.service.d/10-stop-timeout.conf

# Keep the privileged probe pinned to /usr/bin; failure is not empty enrollment.
if [[ -x /usr/bin/fprintd-list ]]; then
  fingerprint_status=$(/usr/bin/fprintd-list "$target_user" 2>&1 || true)
else
  fingerprint_status="no"
fi

if grep -qE '^[[:space:]]*-[[:space:]]*#[0-9]+:' <<< "$fingerprint_status"; then
  echo "Configuring lock screen fingerprint authentication..."
  as_root install -Dm755 -o root -g root "$resume_hook_src" "$resume_hook_dst"
  as_root install -Dm644 -o root -g root "$stop_timeout_src" "$stop_timeout_dst"
  as_root systemctl daemon-reload
  as_root tee /etc/pam.d/omarchy-lock-fingerprint >/dev/null <<'EOF'
#%PAM-1.0
auth       required                    pam_fprintd.so
account    include                     system-local-login
EOF
elif [[ $fingerprint_status == "no" ]] || grep -qi 'has no fingers enrolled' <<< "$fingerprint_status"; then
  as_root rm -f /etc/pam.d/omarchy-lock-fingerprint "$resume_hook_dst"
  # Only reload when something was there: this branch also runs in the
  # install chroot, where there is no systemd to reload.
  if [[ -e $stop_timeout_dst ]]; then
    as_root rm -f "$stop_timeout_dst"
    as_root rmdir --ignore-fail-on-non-empty "$(dirname "$stop_timeout_dst")"
    as_root systemctl daemon-reload
  fi
else
  echo "Could not check fingerprint enrollment; keeping the existing configuration." >&2
fi"""
assert old_apply in text, "old_apply not found"
p_apply.write_text(text.replace(old_apply, new_apply, 1))

# 3. Fix /app/omarchy/bin/omarchy-setup-security-fingerprint
p_setup = Path("/app/omarchy/bin/omarchy-setup-security-fingerprint")
text = p_setup.read_text()
old_setup_fn = """setup_lock_fingerprint_pam() {
  echo "Configuring lock screen for fingerprint authentication..."
  sudo tee /etc/pam.d/omarchy-lock-fingerprint >/dev/null <<'EOF'
#%PAM-1.0
auth       required                    pam_fprintd.so
account    include                     system-local-login
EOF
}

"""
assert old_setup_fn in text, "old_setup_fn not found"
text = text.replace(old_setup_fn, "", 1)

old_setup_call = """    setup_pam_config
    setup_lock_fingerprint_pam"""
new_setup_call = """    setup_pam_config
    "$OMARCHY_PATH/bin/omarchy-apply-lock"
    if [[ ! -f /etc/pam.d/omarchy-lock-fingerprint ]]; then
      echo "Fingerprint enrollment succeeded, but lock-screen configuration could not be confirmed. Run omarchy-apply-lock and try again." >&2
      exit 1
    fi"""
assert old_setup_call in text, "old_setup_call not found"
p_setup.write_text(text.replace(old_setup_call, new_setup_call, 1))

# 4. Fix /app/omarchy/bin/omarchy-remove-security-fingerprint
p_remove = Path("/app/omarchy/bin/omarchy-remove-security-fingerprint")
text = p_remove.read_text()
old_remove = """remove_lock_fingerprint_pam() {
  if [[ -f /etc/pam.d/omarchy-lock-fingerprint ]]; then
    echo "Removing lock screen fingerprint authentication..."
    sudo rm -f /etc/pam.d/omarchy-lock-fingerprint
  fi
}


echo -e "\\e[32mRemoving fingerprint scanner from authentication.\\n\\e[0m"

remove_pam_config
remove_lock_fingerprint_pam"""

new_remove = """remove_lock_fingerprint_pam() {
  if [[ -f /etc/pam.d/omarchy-lock-fingerprint ]]; then
    echo "Removing lock screen fingerprint authentication..."
    sudo rm -f /etc/pam.d/omarchy-lock-fingerprint
  fi
}

remove_resume_hook() {
  if [[ -f /usr/lib/systemd/system-sleep/fprintd-resume ]]; then
    echo "Removing fingerprint resume hook..."
    sudo rm -f /usr/lib/systemd/system-sleep/fprintd-resume
  fi
  if [[ -f /etc/systemd/system/fprintd.service.d/10-stop-timeout.conf ]]; then
    echo "Removing fprintd stop timeout bound..."
    sudo rm -f /etc/systemd/system/fprintd.service.d/10-stop-timeout.conf
    sudo rmdir --ignore-fail-on-non-empty /etc/systemd/system/fprintd.service.d
    sudo systemctl daemon-reload
  fi
}


echo -e "\\e[32mRemoving fingerprint scanner from authentication.\\n\\e[0m"

remove_pam_config
remove_lock_fingerprint_pam
remove_resume_hook"""
assert old_remove in text, "old_remove not found"
p_remove.write_text(text.replace(old_remove, new_remove, 1))
PY

chmod 0755 /app/omarchy/bin/omarchy-apply-lock \
  /app/omarchy/bin/omarchy-setup-security-fingerprint \
  /app/omarchy/bin/omarchy-remove-security-fingerprint \
  /app/omarchy/default/systemd/system-sleep/fprintd-resume
bash -n /app/omarchy/bin/omarchy-apply-lock
bash -n /app/omarchy/bin/omarchy-setup-security-fingerprint
bash -n /app/omarchy/bin/omarchy-remove-security-fingerprint
bash -n /app/omarchy/default/systemd/system-sleep/fprintd-resume
