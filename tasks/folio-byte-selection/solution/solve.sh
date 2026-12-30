#!/bin/sh
set -eu
cd "${APP_ROOT:-/app}"
cat > fileops.py <<'PY'
"""Transport between the Files view and the local filesystem."""
import os
from urllib.parse import quote_from_bytes, unquote_to_bytes


def uri(path: bytes) -> str:
    return "file://" + quote_from_bytes(path, safe="/")


def native(url: str) -> bytes:
    return unquote_to_bytes(url.removeprefix("file://"))


def object_key(path: bytes) -> str:
    info = os.stat(path)
    return f"{info.st_dev}:{info.st_ino}"


def rename(row: dict, new_name: str) -> str | None:
    old = native(row["uri"])
    new = os.path.join(os.path.dirname(old), new_name.encode("utf-8"))
    try:
        current = object_key(old)
    except (FileNotFoundError, NotADirectoryError):
        return None
    if current != row["key"] or os.path.lexists(new):
        return None
    os.rename(old, new)
    return uri(new)
PY

cat > panel.py <<'PY'
"""The view model. Rows must survive a JSON round trip."""
import os
from collections import defaultdict

from fileops import native, object_key, uri


def read_folder(url: str) -> list[dict]:
    directory = native(url)

    def label(name):
        return name.decode("utf-8", "replace")

    names = sorted(os.listdir(directory), key=lambda n: (label(n).casefold(), n))
    rows = []
    for name in names:
        path = os.path.join(directory, name)
        rows.append({
            "uri": uri(path),
            "label": label(name),
            "key": object_key(path),
            "folder": os.path.isdir(path),
        })
    return rows


def remap(before: list[dict], after: list[dict], selected: list[str]) -> list[str]:
    def index(rows):
        entries = defaultdict(set)
        for row in rows:
            entries[row["key"]].add(row["uri"])
        return entries

    matches = {}
    current = index(after)
    for key, old in index(before).items():
        new = current[key]
        # An unchanged hard link accounts for its own name even if unselected.
        common = old & new
        for url in common:
            matches[url] = url
        left, right = old - common, new - common
        if len(left) == len(right) == 1:
            matches[left.pop()] = right.pop()
    return [matches[url] for url in dict.fromkeys(selected) if url in matches]
PY
