"""Persist the theme picker and workspace picker across desktop commands."""

import shutil

import desktop


def theme(home, state, occupied):
    live = state / "omarchy/workspace-layouts"
    base = home / ".local/state/omarchy"
    request = base / "current/theme/unpacked/layout"
    saved = base / "theme-layout"
    own = saved / "own"
    if request.exists():
        mode = request.read_text().strip()
        live.mkdir(parents=True, exist_ok=True)
        shutil.copytree(live, own, dirs_exist_ok=True)
        desktop.apply(live, mode, occupied)
        (saved / "applied").write_text(mode + "\n")
    elif saved.exists():
        shutil.rmtree(live)
        own.rename(live)
        shutil.rmtree(saved)


def choose(home, state, workspace, mode):
    live = state / "omarchy/workspace-layouts"
    desktop.set_slot(live, workspace, mode)
