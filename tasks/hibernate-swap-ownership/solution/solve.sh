#!/bin/bash
set -eu
cat > /app/policy.py <<'PY'
import re


SWAP = re.compile(r"^[ \t]*([^#\s]+)[ \t]+[^#\s]+[ \t]+swap[ \t]+([^#\s]+)", re.MULTILINE)


def _entry(host):
    target = host.target
    if not target or not host.image_present:
        return None
    found = None
    for row in SWAP.finditer(host.fstab):
        if row[1] == target:
            if found is not None:
                return None
            found = row
    return found


def available(host):
    return _entry(host) is not None


def setup(host):
    row = _entry(host)
    if row is None:
        return False
    try:
        for part in ("hook", "bypass"):
            if not host.installed(part):
                host.install(part)
        options = row[2].split(",")
        if "auto" in options or options.count("noauto") != 1:
            keep = [opt for opt in options if opt not in ("auto", "noauto")]
            keep.append("noauto")
            start, end = row.span(2)
            host.write_fstab(row.string[:start] + ",".join(keep) + row.string[end:])
    except OSError:
        return False
    return True
PY
cat > /app/hook.py <<'PY'
import json

from policy import available


MODES = {"hibernate", "hybrid-sleep", "suspend-then-hibernate"}


def prepare(host, mode):
    if mode not in MODES:
        return True
    if not (available(host) and host.installed("hook") and host.installed("bypass")):
        return False
    name = host.target
    if host.activation(name) is None:
        try:
            generation = host.swapon(name)
        except OSError:
            return False
        (host.run / "owner").write_text(json.dumps([name, generation]))
    return True


def finish(host, mode):
    if mode not in MODES:
        return True
    claim = host.run / "owner"
    if not claim.exists():
        return True
    name, generation = json.loads(claim.read_text())
    if host.activation(name) == generation:
        try:
            host.swapoff(name)
        except OSError:
            return False
    claim.unlink()
    return True
PY
