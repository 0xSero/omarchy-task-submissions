from pathlib import Path
from tempfile import TemporaryDirectory
from assets import inspect_background
from intro import IntroCoordinator

with TemporaryDirectory() as td:
    root = Path(td)
    (root/"A/backgrounds/intros").mkdir(parents=True)
    (root/"B/backgrounds/intros").mkdir(parents=True)
    for theme in ("A", "B"):
        (root/theme/"backgrounds/1-horizon.webp").write_bytes(theme.encode())
        (root/theme/"backgrounds/intros/1-horizon.mp4").write_bytes(b"clip")
    (root/"current").mkdir()
    theme_link = root/"current/theme"
    bg_link = root/"current/background"
    theme_link.symlink_to(root/"A", target_is_directory=True)
    bg_link.symlink_to("theme/backgrounds/1-horizon.webp")
    c = IntroCoordinator()
    a = inspect_background(bg_link)
    first = c.switch(a)
    theme_link.unlink(); theme_link.symlink_to(root/"B", target_is_directory=True)
    b = inspect_background(bg_link)
    c.switch(b)
    c.finish(first)
    print("\n".join(c.events))

