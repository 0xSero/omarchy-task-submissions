import json
import sys
from pathlib import Path


def collect(lines):
    entries = {}
    body = []
    for line in lines:
        if line.startswith('BEGIN '):
            _, origin, directory = line.rstrip().split(' ', 2)
            body = []
        elif line.strip() == 'END':
            try:
                item = json.loads(''.join(body))
                entries[item['id']] = dict(name=item['name'], origin=origin, directory=directory)
            except (ValueError, KeyError):
                continue
        else:
            body.append(line)
    return entries


if __name__ == '__main__':
    cache = Path(sys.argv[1])
    entries = collect(sys.stdin)
    cache.write_text(json.dumps({'serial': int(sys.argv[2]), 'plugins': entries}))
