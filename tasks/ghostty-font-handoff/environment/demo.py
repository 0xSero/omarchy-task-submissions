"""Two fresh dotfile layouts, independent of the user's home directory."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def show(label, files):
    print(label)
    with TemporaryDirectory() as tmp:
        for name, text in files.items():
            path = Path(tmp) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        picker = Path(__file__).with_name("font_switch.py")
        cmd = [sys.executable, str(picker), str(Path(tmp) / "config"), "Iosevka"]
        print("Picker reports:", subprocess.check_output(cmd, text=True).strip())
        print('Expected:       ["Iosevka", "Noto Sans CJK JP"]')
        for name in files:
            print(f"--- {name} after switching")
            print((Path(tmp) / name).read_text(encoding="utf-8"))


show("Travel laptop", {
    "config": 'font-family = "Default"\nconfig-file = profiles/travel\n',
    "profiles/travel": 'font-family =\nfont-family = Mono\nfont-family = Noto Sans CJK JP\n',
})
show("Workstation", {
    "config": 'font-family = "Mono"\nfont-family = "Noto Sans CJK JP"\n',
})
