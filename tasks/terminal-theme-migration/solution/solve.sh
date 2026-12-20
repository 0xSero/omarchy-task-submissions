#!/bin/bash
set -eu
cat > /app/themes.py <<'PY'
import json
import sys
from pathlib import Path

import settings

HOME = Path.home()
STATE = HOME / '.local/state/omarchy'
CODEX = HOME / '.codex/config.toml'
PI = HOME / '.pi/agent/settings.json'
PALETTE = STATE / 'current/theme/pi.json'
GENERATED = PI.parent / 'themes/omarchy-system.json'
OBSOLETE = PI.parent / 'extensions/omarchy-system-theme.ts'


def update_pi():
    palette = PALETTE.read_bytes()
    if not isinstance(json.loads(palette), dict):
        raise ValueError('invalid palette')
    settings.publish(GENERATED, palette)


def run(action):
    for tool, path, select in [('codex', CODEX, settings.codex), ('pi', PI, settings.pi)]:
        if not path.parent.is_dir():
            continue
        marker = STATE / 'activated' / tool
        try:
            if tool == 'pi':
                update_pi()
            if action == 'activate' and not marker.exists():
                select(path)
                if tool == 'pi':
                    OBSOLETE.unlink(missing_ok=True)
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.touch()
        except (OSError, ValueError) as error:
            print(f'{tool}: {error}', file=sys.stderr)


if __name__ == '__main__':
    run(sys.argv[1])
PY

cat > /app/settings.py <<'PY'
import json
import os
import re
import stat
import tempfile
import tomllib
from pathlib import Path


def read(path):
    if path.is_symlink():
        return path.resolve(strict=True).read_bytes()
    return path.read_bytes() if path.exists() else b''


def publish(path, data):
    target = path.resolve(strict=path.is_symlink())
    if target.exists() and target.read_bytes() == data:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=target.parent)
    pending = Path(name)
    try:
        with os.fdopen(fd, 'wb') as tmp:
            tmp.write(data)
            if target.exists():
                os.fchmod(fd, stat.S_IMODE(target.stat().st_mode))
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)


def float_token(text):
    # Compare even NaNs by their original spelling.
    return ('float', text)


def codex(path):
    source = read(path).decode()
    expected = tomllib.loads(source, parse_float=float_token)
    tui = expected.setdefault('tui', {})
    if not isinstance(tui, dict) or not isinstance(tui.get('theme', ''), str):
        raise ValueError('invalid tui or theme')
    if tui.get('theme') == 'ansi':
        return

    # A matching line may belong to another table or even to a multiline string.
    # Accept only a single edit that produces precisely the intended document.
    had_theme = 'theme' in tui
    tui['theme'] = 'ansi'
    if had_theme:
        pattern = r'''(?m)^[ \t]*(?:tui[ \t]*\.[ \t]*)?theme[ \t]*=[ \t]*(?P<value>"(?:[^"\\\n]|\\.)*"|'[^'\n]*')'''
        edits = ((m.start('value'), m.end('value'), '"ansi"') for m in re.finditer(pattern, source))
    else:
        edits = [(0, 0, 'tui.theme = "ansi"\n')]
        for m in re.finditer(r'(?m)^[ \t]*\[[ \t]*tui[ \t]*\][^\n]*$', source):
            edits.append((m.end(), m.end(), '\ntheme = "ansi"'))
    for start, end, value in edits:
        candidate = source[:start] + value + source[end:]
        try:
            if tomllib.loads(candidate, parse_float=float_token) == expected:
                publish(path, candidate.encode())
                return
        except tomllib.TOMLDecodeError:
            continue
    raise ValueError('cannot safely select tui.theme')


def pi(path):
    raw = read(path)
    doc = json.loads(raw) if raw.strip() else {}
    if not isinstance(doc, dict):
        raise ValueError('invalid settings')
    if doc.get('theme') != 'omarchy-system':
        doc['theme'] = 'omarchy-system'
        publish(path, (json.dumps(doc, indent=2) + '\n').encode())
PY
