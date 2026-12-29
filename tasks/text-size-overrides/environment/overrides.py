"""File adapters for a headless replay of omarchy display text size."""
import re
from pathlib import Path


def _paths(home: Path):
    return (home / ".config/omarchy/shell.toml",
            home / ".config/alacritty/alacritty.toml")


def _lines(path):
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _font(row):
    return re.match(r"^\s*\[font\](?:\s|$)", row)


def current(home: Path):
    shell, terminal = _paths(home)
    px = 12
    active = False
    for row in _lines(shell):
        if row.lstrip().startswith("["):
            active = _font(row)
        elif active and (m := re.match(r"^\s*base-size\s*=\s*(\d+)", row)):
            px = int(m[1])
    if not terminal.exists():
        return px, None
    for row in _lines(terminal):
        if m := re.match(r"^\s*size\s*=\s*([0-9.]+)", row):
            return px, float(m[1])
    return px, 9


def apply(home: Path, px, gtk_points, notify):
    if px is not None and not 9 <= px <= 20:
        raise ValueError("expected 9 to 20 px")
    shell, terminal = _paths(home)
    rows = _lines(shell)
    header = next((i for i, row in enumerate(rows) if _font(row)), None)
    if header is None and px is not None:
        header = len(rows)
        rows.append("[font]")
    if header is not None:
        rows = rows[:header + 1] + [
            r for r in rows[header + 1:] if not re.match(r"^\s*base-size\s*=", r)
        ]
        if px is not None:
            rows.insert(header + 1, f"base-size = {px}")
        shell.parent.mkdir(parents=True, exist_ok=True)
        shell.write_text("\n".join(rows) + "\n", encoding="utf-8")

    if px is None:
        notify(None)
    else:
        notify(f"{int(gtk_points * px / 12 + 0.5) / gtk_points:.4f}")
    if terminal.exists():
        pt = round((px or 12) * 9 / 12)
        rows = [f"size = {pt}" if re.match(r"^\s*size\s*=", row) else row
                for row in _lines(terminal)]
        terminal.write_text("\n".join(rows) + "\n", encoding="utf-8")
