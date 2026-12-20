from pathlib import Path

root = Path("/app/demo")
files = {
    "boot-images/registered": "/boot/linux.efi\n/boot/recovery.efi\n/boot/legacy.efi\n",
    "boot-images/retired": "/boot/legacy.efi\n",
    "boot/linux.efi": "current kernel fixture\n",
    "boot/recovery.efi": "recovery kernel fixture\n",
    "etc/snapper/configs/root": 'NUMBER_LIMIT="5"\n',
    "etc/default/limine": "MAX_SNAPSHOT_ENTRIES=5\nENABLE_NOTIFICATION=yes\n",
    "update.log": (
        "sbctl: failed signing /boot/legacy.efi: file does not exist\n"
        "snapper: created snapshot 106\n"
        "limine: 6 snapshots exceed MAX_SNAPSHOT_ENTRIES=5\n"
        "snapper: pruning 101; retained 102..106\n"
    ),
}
for number in range(102, 107):
    files[f"boot/snapshots/{number}.efi"] = f"snapshot {number}\n"
for name, text in files.items():
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
