"""Small file-backed stand-in for the default layout command."""

from pathlib import Path
import tempfile


def default(folder):
    path = folder / "default.lua"
    if not path.exists():
        return "dwindle"
    return path.read_text().split('"')[1]


def set_slot(folder, number, mode):
    path = folder / f"{number}.lua"
    if mode is None:
        path.unlink(missing_ok=True)
    else:
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(f'o.workspace_mode({{ workspace = "{number}", mode = "{mode}" }})\n')


def apply(folder, mode, occupied):
    """Keep busy desktops in their previous layout. Empty ones start fresh."""
    folder.mkdir(parents=True, exist_ok=True)
    old = default(folder)
    for path in folder.glob("*.lua"):
        if path.stem.isdecimal() and int(path.stem) not in occupied:
            path.unlink()
    for number in occupied:
        if not (folder / f"{number}.lua").exists():
            set_slot(folder, number, old)
    (folder / "default.lua").write_text(f'o.workspace_mode({{ default = "{mode}" }})\n')


def reproduce(home):
    import layouts
    state = home / "custom state"
    live = state / "omarchy/workspace-layouts"
    request = home / ".local/state/omarchy/current/theme/unpacked/layout"
    request.parent.mkdir(parents=True)
    request.write_text("floating\n")
    set_slot(live, 3, "scrolling")
    layouts.theme(home, state, {1})
    layouts.choose(home, state, 5, "scrolling")
    request.unlink()
    layouts.theme(home, state, {1, 3})
    print("Expected just 3.lua and 5.lua. Found", sorted(p.name for p in live.iterdir()))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        reproduce(Path(tmp))
