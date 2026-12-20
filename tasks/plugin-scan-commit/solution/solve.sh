#!/bin/bash
set -eu
cat > /app/scan.sh <<'TASK_FILE'
#!/bin/bash
set -eu
export LC_ALL=C
for origin in bundled local; do
  for dir in "$1/$origin"/*; do
    file="$dir/manifest.json"
    [[ -d $dir && -f $file ]] || continue
    name=${dir##*/}
    printf 'ITEM %s %s %s\n' "$origin" "${#name}" "$(stat -c %s -- "$file")"
    printf '%s' "$name"
    cat -- "$file"
  done
done
printf 'DONE\n'
TASK_FILE

cat > /app/publish.py <<'TASK_FILE'
import fcntl
import json
import os
import re
import sys
import tempfile
from pathlib import Path


HEADER = re.compile(rb'ITEM (bundled|local) ([0-9]+) ([0-9]+)\n')
ID = re.compile(r'[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)+')


def take(stream, size):
    data = stream.read(int(size))
    if len(data) != int(size):
        raise ValueError('short field')
    return data


def collect(stream):
    entries = {}
    while True:
        line = stream.readline()
        if line == b'DONE\n' and not stream.read(1):
            return entries
        header = HEADER.fullmatch(line)
        if not header:
            raise ValueError('incomplete or trailing data')
        origin = header[1].decode()
        directory = take(stream, header[2]).decode()
        payload = take(stream, header[3])
        try:
            item = json.loads(payload.decode())
        except ValueError:
            continue
        if not isinstance(item, dict) or type(item.get('schemaVersion')) is not int or item['schemaVersion'] != 1:
            continue
        key, name = item.get('id'), item.get('name')
        if not isinstance(key, str) or not ID.fullmatch(key):
            continue
        if origin == 'local' and key.startswith('omarchy.'):
            continue
        if isinstance(name, str) and name.strip():
            entries.setdefault(key, dict(name=name, origin=origin, directory=directory))


def publish(cache, serial, entries):
    # The cache inode itself is replaced. Serialize on the stable directory.
    fd = os.open(cache.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if cache.exists() and json.loads(cache.read_bytes())['serial'] >= serial:
            return
        with tempfile.NamedTemporaryFile(dir=cache.parent, delete=False) as out:
            out.write(json.dumps(dict(serial=serial, plugins=entries)).encode())
        os.replace(out.name, cache)
    finally:
        os.close(fd)


if __name__ == '__main__':
    try:
        entries = collect(sys.stdin.buffer)
        publish(Path(sys.argv[1]), int(sys.argv[2]), entries)
    except ValueError as error:
        sys.exit(str(error))
TASK_FILE
