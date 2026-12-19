#!/bin/bash
set -eu

# The fix proposed upstream: arm a flag once the system packages are upgraded,
# disarm it once the boot check has run, and let the EXIT trap, which every
# early exit passes through (failed steps and signals alike), say the boot files
# were not verified while it is armed.
python3 -I - /app/bin/omarchy-update <<'PY'
import sys

path = sys.argv[1]
with open(path, encoding="utf-8", newline="") as f:
    text = f.read()

edits = [
    ('\nsudo_keepalive_pid=""\n', '\nsudo_keepalive_pid=""\nboot_check_pending=0\n'),
    (
        '    omarchy-update-stay-awake stop || status=1\n  fi\n  exit "$status"\n',
        '    omarchy-update-stay-awake stop || status=1\n  fi\n'
        '  if (( boot_check_pending )) && [[ -n $(omarchy-lifecycle-dispatch --resolve update-verify 2>/dev/null) ]]; then\n'
        r'    echo -e "\e[31m\n$(omarchy-i18n update.bootUnchecked "omarchy update")\e[0m" >&2' '\n'
        '  fi\n  exit "$status"\n',
    ),
    ('  omarchy-update-system-pkgs\n', '  omarchy-update-system-pkgs\n  boot_check_pending=1\n'),
    ('  omarchy-update-boot || boot_verified=0\n', '  omarchy-update-boot || boot_verified=0\n  boot_check_pending=0\n'),
]
for old, new in edits:
    if text.count(old) != 1:
        sys.exit(f"expected one match for {old!r}")
    text = text.replace(old, new)

with open(path, "w", encoding="utf-8", newline="") as f:
    f.write(text)
PY
