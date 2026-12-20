#!/bin/bash
set -eu
cat > /app/catalog.py <<'PY'
from fractions import Fraction

from media import dimensions


def images(folder):
    return sorted(p for p in folder.iterdir()
                  if not p.name.startswith('.') and p.is_file()
                  and p.suffix.lower() in {'.png', '.gif'})


def choices(folder):
    return [p.name for p in images(folder) if '@' not in p.name]


def candidates(base):
    original = dimensions(base)
    entries = [(base, original)]
    if original:
        prefix = base.stem + '@'
        for path in images(base.parent):
            if path.stem.startswith(prefix) and path.stem != prefix:
                pair = dimensions(path)
                if pair:
                    entries.append((path, pair))
    return entries


def select(entries, size):
    if len(entries) == 1:
        return entries[0][0]

    def distortion(entry):
        width, height = entry[1]
        a, b = width * size[1], height * size[0]
        return Fraction(max(a, b), min(a, b))

    return min(entries, key=distortion)[0]
PY

cat > /app/wallpaper.py <<'PY'
import re
import tomllib

from catalog import candidates, select
from media import Frame, revision


def settings(base, palette):
    try:
        with (base.parent / 'backgrounds.toml').open('rb') as file:
            doc = tomllib.load(file)
    except (OSError, ValueError):
        doc = {}
    fields = {}
    for key in ('defaults', base.stem):
        table = doc.get(key)
        if isinstance(table, dict):
            fields.update(table)
    fill = fields.get('fill')
    if fill not in ('crop', 'fit', 'center', 'tile'):
        fill = 'crop'
    focal = (0.5, 0.5)
    raw = fields.get('focal')
    if isinstance(raw, str):
        try:
            x, y = map(float, raw.split())
            if 0 <= x <= 1 and 0 <= y <= 1:
                focal = (x, y)
        except ValueError:
            pass

    def valid(color):
        return isinstance(color, str) and re.fullmatch('#[0-9a-fA-F]{6}', color)

    spec = fields.get('fill_color')
    color = spec if valid(spec) else None
    if color is None and isinstance(spec, str):
        color = palette.get(spec)
    if not valid(color):
        color = palette.get('background')
    return fill, focal, color if valid(color) else '#000000'


class Wallpaper:
    def __init__(self, current, sample):
        self.current = current
        self.sample = sample
        self.cache = {}

    def plan(self, outputs, palette):
        base = self.current.resolve()
        options = settings(base, palette)
        entries = candidates(base) if outputs else []
        frames = {}
        cache = {}
        result = {}
        for name, size in outputs.items():
            if size not in frames:
                frame = Frame(select(entries, size), size, *options)
                key = frame, revision(frame.path)
                cache[key] = self.cache[key] if key in self.cache else self.sample(frame)
                frames[size] = frame, cache[key]
            result[name] = frames[size]
        self.cache = cache
        return result
PY
