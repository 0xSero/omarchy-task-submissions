#!/bin/bash
set -eu
cat > /app/font_stack.py <<'PY'
"""Keep the origin of the first family that survives all the resets."""

import os
import re
from collections import deque
from pathlib import Path

SETTING = re.compile(r'[ \t]*(font-family|config-file)[ \t]*=[ \t]*(.*?)[ \t]*')


def read_stack(config):
    pending = deque([(Path(os.path.abspath(config)), False)])
    files = {}
    names = []
    primary = None
    append_to = pending[0][0]

    while pending:
        path, optional = pending.popleft()
        if path in files:
            continue
        try:
            with path.open(encoding="utf-8", newline="") as stream:
                files[path] = stream.readlines()
        except FileNotFoundError:
            if optional:
                continue
            raise

        for index, line in enumerate(files[path]):
            match = SETTING.fullmatch(line.rstrip("\r\n"))
            if not match:
                continue
            key, raw = match.groups()
            quoted = raw.startswith('"')
            value = raw[1:-1] if quoted else raw
            if key == "config-file":
                can_skip = not quoted and value.startswith("?")
                child = value[1:] if can_skip else value
                # Normalize .. without changing the base of a symlinked profile.
                pending.append((Path(os.path.abspath(path.parent / child)), can_skip))
            elif not value:
                names.clear()
                primary = None
                append_to = path
            else:
                if not names:
                    start, end = match.span(2)
                    primary = path, index, start + int(quoted), end - int(quoted)
                names.append(value)
    return names, files, primary, append_to


def families(config, family=None):
    names, files, primary, append_to = read_stack(config)
    if family is None or (names and names[0] == family):
        return names

    if primary:
        path, index, start, end = primary
        lines = files[path]
        line = lines[index]
        lines[index] = line[:start] + family + line[end:]
    else:
        path = append_to
        lines = files[path]
        eol = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
        if lines and not lines[-1].endswith("\n"):
            lines.append(eol)
        lines.append(f'font-family = "{family}"{eol}')

    path.write_bytes("".join(lines).encode("utf-8"))
    return [family, *names[1:]]
PY
cat > /app/font_switch.py <<'PY'
"""Query the effective stack or update its regular primary font."""

import json
import sys

from font_stack import families


if __name__ == "__main__":
    try:
        print(json.dumps(families(*sys.argv[1:])))
    except OSError as error:
        sys.exit(str(error))
PY
