"""Small synthetic Omarchy tree; no VM or personal files are needed."""
from pathlib import Path
import sys

FILES = {
    "etc/mkinitcpio.conf.d/omarchy_hooks.conf":
        "HOOKS=(base udev keyboard autodetect block encrypt filesystems fsck btrfs-overlayfs)\n",
    "etc/mkinitcpio.conf.d/thunderbolt_module.conf": "MODULES+=(thunderbolt)\n",
    "etc/fastfetch/config.jsonc": '{"logo":"omarchy"}\n',
    "etc/limine-entry-tool.d/omarchy-defaults.conf": 'KERNEL_CMDLINE="quiet"\n',
    "etc/systemd/logind.conf.d/10-ignore-power-button.conf": "[Login]\nHandlePowerKey=ignore\n",
    "etc/sddm.conf.d/10-theme.conf": "[Theme]\nCurrent=omarchy\n",
    "config/hypr/hyprland.lua": "-- synthetic user default\n",
    "default/snapper/root": 'SUBVOLUME="/"\n',
    "bin/omarchy-shell": "#!/bin/bash\nexit 0\n",
    "migrations/1781286586.sh": "#!/bin/bash\nexit 0\n",
}

root = Path(sys.argv[1])
for name, contents in FILES.items():
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents)
