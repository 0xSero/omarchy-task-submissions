import subprocess
import sys

from store import Store, manifest


def replay(store):
    live = store.inspect()
    for name in sorted(store.plan['volumes']):
        if name not in live['volumes']:
            return False
        subprocess.run(['bash', '/app/copy.sh', store.source(name), store.work / name], check=True)
        store.install(name)
    store.seal(store.plan)
    store.clean()
    return True


if __name__ == '__main__':
    try:
        ok = replay(Store(sys.argv[1]))
    except (OSError, subprocess.CalledProcessError):
        ok = False
    sys.exit(0 if ok else 3)
