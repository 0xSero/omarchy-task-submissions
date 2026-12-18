echo "Move OpenClaw to a self-updating install under ~/.openclaw"
# Broken starter: exits 1 when seed is absent instead of deferring with exit 75.
omarchy-pkg-present openclaw || exit 0
if [[ ! -r /usr/share/openclaw/install-cli.sh || ! -r /usr/share/openclaw/openclaw.tgz ]]; then
  echo "Missing openclaw seed." >&2
  exit 1
fi
omarchy-install-openclaw-cli --now
