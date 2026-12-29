"""Reproduce the mismatch without writing to a real desktop."""
from pathlib import Path
from tempfile import TemporaryDirectory
from overrides import apply, current

with TemporaryDirectory() as tmp:
    home = Path(tmp)
    shell = home / ".config/omarchy/shell.toml"
    terminal = home / ".config/alacritty/alacritty.toml"
    for path in (shell, terminal):
        path.parent.mkdir(parents=True)
    shell.write_text("[font]# large\nbase-size = 14 # desk\n", encoding="utf-8")
    terminal.write_text("[font]\nsize = 11\n", encoding="utf-8")

    print("Initial (shell px, terminal pt)", current(home))
    for op in (16, None):
        print("Setting", op if op else "reset")
        apply(home, op, 11, lambda scale: print("GTK", scale or "reset"))
        print(shell.read_text(encoding="utf-8"), end="")
        print("Reported", current(home))
