#!/bin/bash
set -eu
cat >/app/layouts.py <<'PY'
"""Keep the user's layout tree separate from transient theme effects."""

import shutil

import desktop


def locations(home, state):
    live = state / "omarchy/workspace-layouts"
    saved = home / ".local/state/omarchy/theme-layout"
    return live, saved


def read(path):
    return path.read_text().strip() if path.is_file() else ""


def theme(home, state, occupied):
    live, saved = locations(home, state)
    own = saved / "own"
    marker = saved / "applied"
    previous = read(marker)
    request = read(saved.parent / "current/theme/unpacked/layout")
    wanted = "dwindle" if request == "tiling" else request
    if previous == wanted:
        return

    # Only a new user default transfers ownership of the entire live tree.
    if not previous or desktop.default(live) != previous:
        live.mkdir(parents=True, exist_ok=True)
        if own.exists():
            shutil.rmtree(own)
        shutil.copytree(live, own)

    if wanted:
        desktop.apply(live, wanted, occupied)
        marker.write_text(wanted + "\n")
        return

    if own.is_dir():
        if live.exists():
            shutil.rmtree(live)
        live.parent.mkdir(parents=True, exist_ok=True)
        own.rename(live)
    shutil.rmtree(saved)


def choose(home, state, workspace, mode):
    live, saved = locations(home, state)
    own = saved / "own"
    selection = None if mode == desktop.default(live) else mode
    desktop.set_slot(live, workspace, selection)
    if own.is_dir():
        desktop.set_slot(own, workspace, selection)
PY
