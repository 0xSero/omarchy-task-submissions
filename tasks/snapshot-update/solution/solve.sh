#!/bin/sh
set -eu
cat > /app/prepare-update <<'PY'
#!/usr/bin/env python3
import re
import sys
from pathlib import Path


def setting(text, name):
    pattern = rf'''(?m)^[ \t]*{name}[ \t]*=[ \t]*(["']?)(?P<number>\d+)\1[ \t]*(?:\#[^\n]*)?$'''
    match = re.search(pattern, text)
    if not match:
        raise ValueError(f"missing integer setting {name}")
    return match


def prepare(root):
    records = root / "boot-images"
    retired = set((records / "retired").read_text().splitlines())
    registry = records / "registered"
    entries = registry.read_text().splitlines(keepends=True)
    keep = []
    for entry in entries:
        target = entry.rstrip("\n")
        if target not in retired or (root / target.lstrip("/")).exists():
            keep.append(entry)
    if keep != entries:
        registry.write_text("".join(keep))

    profile = (root / "etc/snapper/configs/root").read_text()
    peak = int(setting(profile, "NUMBER_LIMIT")["number"]) + 1
    config = root / "etc/default/limine"
    text = config.read_text()
    budget = setting(text, "MAX_SNAPSHOT_ENTRIES")
    if int(budget["number"]) < peak:
        start, end = budget.span("number")
        config.write_text(text[:start] + str(peak) + text[end:])


prepare(Path(sys.argv[1]))
PY
chmod +x /app/prepare-update
