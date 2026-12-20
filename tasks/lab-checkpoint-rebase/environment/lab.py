import json
import os
import sys
import tempfile
from pathlib import Path


CATALOG = Path("catalog.json")
OBJECTS = Path("objects")
ZERO = [0, 0, 0, 0]


def put(data):
    with tempfile.NamedTemporaryFile(mode="w", dir=OBJECTS, delete=False) as f:
        json.dump(data, f)
    return Path(f.name).name


def get(name):
    return json.loads((OBJECTS / name).read_text())


def empty(parent):
    return {"parent": parent, "file": put({})}


def cut(point):
    if os.environ.get("LAB_CUT") == point:
        os._exit(73)


def publish(pool):
    pending = Path("catalog.next")
    pending.write_text(json.dumps(pool))

    live = {pool["gold"], pool["work"]["file"]}
    live.update(layer["file"] for layer in pool["saved"].values())
    for path in OBJECTS.iterdir():
        if path.name not in live:
            path.unlink()

    cut("staged")
    pending.replace(CATALOG)
    cut("published")


def view(pool, name):
    chain = []
    while name != "gold":
        layer = pool["work"] if name == "work" else pool["saved"][name]
        chain.append(layer["file"])
        name = layer["parent"]

    disk = get(pool["gold"])
    for filename in reversed(chain):
        for key, mask in get(filename).items():
            block = disk.get(key, ZERO).copy()
            for i, byte in enumerate(mask):
                if byte is not None:
                    block[i] = byte
            if any(block):
                disk[key] = block
            else:
                disk.pop(key, None)
    return disk


def write_block(pool, key, block):
    work = pool["work"]
    base = view(pool, work["parent"]).get(key, ZERO)
    changes = get(work["file"])
    if block == base:
        changes.pop(key, None)
    else:
        changes[key] = [None if a == b else a for a, b in zip(block, base)]
    work["file"] = put(changes)


def replace_gold(pool, disk):
    pool["gold"] = put(disk)
    pool["work"] = empty("gold")


def main(cmd, *args):
    if cmd == "init":
        OBJECTS.mkdir()
        pool = {"saved": {}}
        replace_gold(pool, json.loads(Path(args[0]).read_text()))
    else:
        pool = json.loads(CATALOG.read_text())
        if cmd == "show":
            print(json.dumps(view(pool, args[0])))
            return
        elif cmd == "write":
            write_block(pool, args[0], list(map(int, args[1:])))
        elif cmd == "save":
            pool["saved"][args[0]] = pool["work"]
            pool["work"] = empty(args[0])
        elif cmd == "restore":
            pool["work"] = empty(args[0])
        elif cmd == "reset":
            pool["work"] = empty("gold")
        elif cmd == "promote":
            replace_gold(pool, view(pool, "work"))
        elif cmd == "rebuild":
            replace_gold(pool, json.loads(Path(args[0]).read_text()))
        else:
            raise SystemExit("unknown command")
    publish(pool)


if __name__ == "__main__":
    main(*sys.argv[1:])
