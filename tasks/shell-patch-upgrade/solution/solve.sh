#!/bin/bash
set -eu
cat > /app/bin/omarchy-touch-tweaks <<'E'
#!/bin/sh
# Patches and tweaks share files, so one command rebuilds them all.
exec "$(dirname "$0")/omarchy-touch-patches"
E
cat > /app/bin/omarchy-touch-patches <<'E'
#!/usr/local/bin/python3
"""Rebuild every managed file from the package's version, the patches and the tweaks.

STATE/written.json maps each written file to the digests it may have: the last result,
plus the pending one while a run is in progress. STATE/originals keeps the package's
files under their digest, so a copy can't be mistaken for another version's."""
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ.get("TOUCH_ROOT") or "/")
CONFIG = ROOT / "etc/omarchy-touch"
STATE = ROOT / "var/lib/omarchy-touch"
ORIGINALS = STATE / "originals"


def say(message):
    print(f"omarchy-touch: {message}", file=sys.stderr)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def system_path(rel):
    """The root-relative file behind a path in Omarchy's tree."""
    path = f"usr/share/omarchy/{rel}"
    while (ROOT / path).is_symlink():
        link = os.readlink(ROOT / path)
        path = os.path.normpath(os.path.join("/", os.path.dirname(path), link)).lstrip("/")
    return path


def replace(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".omarchy-touch.")
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
        os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def save_written(written):
    replace(STATE / "written.json", json.dumps(written, indent=1).encode())


def package_digests():
    digests = {}
    for mtree in (ROOT / "var/lib/pacman/local").glob("omarchy-[0-9]*/mtree"):
        for line in gzip.decompress(mtree.read_bytes()).decode().splitlines():
            digest = re.search(r" sha256digest=([0-9a-f]+)", line)
            if digest:
                # mtree escapes spaces and other special characters as octal.
                path = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), line.split()[0])
                digests[path.encode("latin-1").decode().removeprefix("./")] = digest[1]
    return digests


def apply_patch(patch, targets, files):
    """The files with the whole patch applied, or None."""
    with tempfile.TemporaryDirectory() as work:
        for rel in targets:
            if rel in files:
                path = Path(work, rel)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(files[rel])
        result = subprocess.run(
            ["patch", "-d", work, "-p1", "-N", "-s", "--fuzz=0", "--no-backup-if-mismatch", "-r", "-"],
            input=patch, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode == 1:
            return None
        if result.returncode:
            raise OSError(f"patch failed with status {result.returncode}")
        return files | {rel: Path(work, rel).read_bytes() for rel in targets}


def apply_tweak(tweak, files):
    if tweak["file"] not in files:
        return None
    text = files[tweak["file"]].decode()
    for edit in tweak["edits"]:
        if text.count(edit["find"]) != edit["count"]:
            return None
        text = text.replace(edit["find"], edit["replace"])
    return files | {tweak["file"]: text.encode()}


def main():
    patches = []
    for path in sorted((CONFIG / "patches").glob("*.patch")):
        patch = path.read_bytes()
        targets = re.findall(r"^\+\+\+ [^/\n]*/([^\t\n]*)", patch.decode(), re.M)
        patches.append((path.name, patch, targets))
    tweaks = [(p.name, json.loads(p.read_text())) for p in sorted((CONFIG / "tweaks").glob("*.json"))]

    digests = package_digests()
    record = STATE / "written.json"
    written = json.loads(record.read_text()) if record.exists() else {}
    rels = {rel for _, _, targets in patches for rel in targets} | {t["file"] for _, t in tweaks}
    paths = {rel: system_path(rel) for rel in rels}

    # Every managed file is the package's, ours or absent. Find the package's version of each.
    current, package, foreign = {}, {}, []
    for path in sorted({*paths.values(), *written}):
        want = digests.get(path)
        if (ROOT / path).exists():
            current[path] = (ROOT / path).read_bytes()
            if sha(current[path]) not in {want, *written.get(path, [])}:
                foreign.append(path)
                continue
        if want is None:
            continue
        original = ORIGINALS / want
        if path in current and sha(current[path]) == want:
            package[path] = current[path]
        elif original.exists() and sha(original.read_bytes()) == want:
            package[path] = original.read_bytes()
        else:
            foreign.append(path)
    if foreign:
        for path in foreign:
            say(f"/{path} is neither the package's nor ours; nothing changed")
        return 1

    files = {rel: package[path] for rel, path in paths.items() if path in package}
    left_out = []
    for name, patch, targets in patches:
        result = apply_patch(patch, targets, files)
        if result is None:
            left_out.append(name)
        else:
            files = result
    for name, tweak in tweaks:
        result = apply_tweak(tweak, files)
        if result is None:
            left_out.append(name)
        else:
            files = result

    wanted = package | {paths[rel]: data for rel, data in files.items()}
    ours = {path: data for path, data in wanted.items() if data != package.get(path)}
    changed = {path: data for path, data in wanted.items() if data != current.get(path)}
    removed = [path for path in current if path not in wanted]

    # Record what is about to be written first: after an interruption, the old and the new
    # content of each file are both known to be ours.
    if changed or removed:
        for path in ours.keys() & package.keys():
            original = ORIGINALS / sha(package[path])
            if not original.exists():
                replace(original, package[path])
        save_written({path: sorted({*written.get(path, []), *([sha(ours[path])] if path in ours else [])})
                      for path in {*written, *ours}})
        for path, data in changed.items():
            mode = (ROOT / path).stat().st_mode & 0o7777 if path in current else 0o644
            replace(ROOT / path, data, mode)
        for path in removed:
            (ROOT / path).unlink()
    final = {path: [sha(data)] for path, data in sorted(ours.items())}
    if final != written or changed:
        save_written(final)
    if ORIGINALS.is_dir():
        for original in ORIGINALS.iterdir():
            if original.name not in {sha(package[p]) for p in ours if p in package}:
                original.unlink()

    for name in left_out:
        say(f"{name} doesn't fit this Omarchy; left out")
    return 1 if left_out else 0


try:
    sys.exit(main())
except OSError as error:
    say(error)
    sys.exit(1)
E
chmod 755 /app/bin/omarchy-touch-patches /app/bin/omarchy-touch-tweaks
