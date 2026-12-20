#!/bin/bash
set -eu
cat > /app/replay.py <<'TASK_FILE'
import subprocess
import sys

from store import Store, manifest


def exclusive(plan, live):
    if live['started']:
        return False
    batch = plan['batch']
    for name, identity in plan['volumes'].items():
        volume = live['volumes'].get(name)
        if not volume or volume['id'] != identity or volume['owner'] != batch:
            return False
        if volume['holders'] != [batch]:
            return False

    cursor = plan['cursor']
    for seq, name, action, holder in live['events']:
        if seq <= plan['cursor']:
            continue
        if seq != cursor + 1:
            return False
        if name in plan['volumes'] and action == 'attach' and holder != batch:
            return False
        cursor = seq
    return cursor == live['tail']


def replay(store):
    plan = store.plan
    if store.receipt is not None:
        if store.receipt != plan:
            return False
        store.clean()
        return True
    if not exclusive(plan, store.inspect()):
        return False
    store.clean()
    store.work.mkdir()
    names = sorted(plan['volumes'])
    for name in names:
        source, staged = store.source(name), store.work / name
        subprocess.run(['bash', '/app/copy.sh', source, staged], check=True)
        if manifest(source) != manifest(staged) or not exclusive(plan, store.inspect()):
            return False
        store.install(name)
        if manifest(source) != manifest(store.destination(name)):
            return False
    if not exclusive(plan, store.inspect()):
        return False
    store.seal(plan)
    store.clean()
    return True


if __name__ == '__main__':
    try:
        ok = replay(Store(sys.argv[1]))
    except (OSError, subprocess.CalledProcessError):
        ok = False
    sys.exit(0 if ok else 3)
TASK_FILE

cat > /app/copy.sh <<'TASK_FILE'
#!/bin/bash
set -eu
cp -a -- "$1" "$2"
TASK_FILE
