"""Replay a channel change without touching the user's desktop."""

import shutil
import tempfile
from pathlib import Path

from desktop import Desktop

with tempfile.TemporaryDirectory() as root:
    path = Path(root) / "default" / "omarchy" / "shortcuts"
    path.parent.mkdir(parents=True)
    initial = "menu root\naudio raise\n"
    path.write_text(initial)
    with Desktop(path) as shell:
        def show(label, elapsed=0):
            shell.advance(elapsed)
            print(f"{shell.now:4d} ms  {label:22s}  {', '.join(sorted(shell.active)) or '(none)'}")

        show("logged in")
        shutil.rmtree(path.parent)
        show("old package removed")
        path.parent.mkdir()
        path.write_text(initial + "ipc media.next\n")
        show("new package installed", shell.fast_ms)
        path.write_text("")
        show("editor truncates")
        path.write_text(initial + "brightness lower\n")
        show("editor finishes", shell.settle_ms)
        path.write_text("")
        show("intentional clear", shell.settle_ms)
