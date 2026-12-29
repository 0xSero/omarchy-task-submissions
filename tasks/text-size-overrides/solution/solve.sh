#!/bin/bash
set -eu
cat > /app/overrides.py <<'OVERRIDES'
"""Preserve the source text and let TOML decide which matches are settings."""
import re
import tomllib
from pathlib import Path


def _files(home):
    for relative in ("omarchy/shell.toml", "alacritty/alacritty.toml"):
        path = home / ".config" / relative
        if path.exists():
            source = path.read_bytes().decode("utf-8")
            yield path, source, tomllib.loads(source).get("font", {})
        else:
            yield path, None, {}


def current(home: Path):
    (_, _, shell), (_, terminal, font) = _files(home)
    return shell.get("base-size", 12), None if terminal is None else font.get("size", 9)


def _belongs(source, key):
    # The real values are positive. A negative probe in a string, comment or
    # unrelated table cannot change the parsed top-level font setting.
    try:
        return tomllib.loads(source).get("font", {}).get(key) == -1
    except tomllib.TOMLDecodeError:
        return False


def _edit(source, font, key, value):
    if key in font:
        pattern = (rf"(?m)^[ \t]*{key}[ \t]*=[ \t]*(?P<num>\+?\d+(?:\.\d+)?)"
                   r"[ \t]*(?:#[^\r\n]*)?(?:\r?\n|\Z)")
        for match in re.finditer(pattern, source):
            start, end = match.span("num")
            if _belongs(source[:start] + "-1" + source[end:], key):
                if value is None:
                    return source[:match.start()] + source[match.end():]
                return source[:start] + str(value) + source[end:]
        raise ValueError("Cannot locate the numeric setting in [font]")

    if value is None:
        return source
    source = source or ""
    nl = "\r\n" if "\r\n" in source else "\n"
    assignment = f"{key} = {value}{nl}"
    header = r"(?m)^[ \t]*\[[ \t]*font[ \t]*\][ \t]*(?:#[^\r\n]*)?(?:\r?\n|\Z)"
    for match in re.finditer(header, source):
        left, right = source[:match.end()], source[match.end():]
        if not left.endswith("\n"):
            left += nl
        if _belongs(left + f"{key} = -1{nl}" + right, key):
            return left + assignment + right
    if source and not source.endswith("\n"):
        source += nl
    return source + "[font]" + nl + assignment


def apply(home: Path, px, gtk_points, notify):
    if px is not None and (type(px) is not int or not 9 <= px <= 20):
        raise ValueError("expected 9 to 20 px")
    shell, terminal = _files(home)
    points = 9 if px is None else (9 * px + 6) // 12
    writes = []
    for (path, source, font), key, value in (
        (shell, "base-size", px),
        (terminal, "size", points),
    ):
        if source is None and key == "size":
            continue
        edited = _edit(source, font, key, value)
        if edited != source:
            tomllib.loads(edited)
            writes.append((path, edited.encode("utf-8")))

    for path, data in writes:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if px is None:
        notify(None)
    else:
        whole = (gtk_points * px + 6) // 12
        notify(f"{whole / gtk_points:.4f}")
OVERRIDES
