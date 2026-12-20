import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ZERO = [0, 0, 0, 0]
FAR = "4294967313"
SEED = {"1": [0, 2, 3, 4], "9": [6, 0, 7, 2], FAR: [0, 4, 0, 3]}
FRESH = {"1": [10, 0, 8, 4], "9": [0, 0, 6, 1], "33": [2, 4, 255, 1]}


def run(*args, cut=""):
    result = subprocess.run(
        [sys.executable, "/app/lab.py", *map(str, args)], cwd=pool,
        env={**os.environ, "LAB_CUT": cut}, capture_output=True, text=True, timeout=4,
    )
    assert result.returncode == (73 if cut else 0), (args, cut, result.returncode, result.stderr)
    return result.stdout


def edit(image, key, block):
    run("write", key, *block)
    updated = image.copy()
    if any(block):
        updated[key] = block
    else:
        updated.pop(key, None)
    return updated


def files():
    return {p: p.read_bytes() for p in pool.rglob("*") if p.is_file()}


def check(gold, saved, parent="gold", work=None, *, clean=True):
    before = files()
    catalog = json.loads((pool / "catalog.json").read_text())
    assert set(catalog["saved"]) == set(saved), "checkpoint names changed"
    live = set()

    def load(filename):
        path = pool / "objects" / filename
        assert path.is_file(), f"catalog references missing object {filename}"
        live.add(path)
        return json.loads(path.read_text())

    assert load(catalog["gold"]) == gold, "incorrect gold image on disk"
    views = {"gold": gold, **{name: disk for name, (_, disk) in saved.items()}}
    views["work"] = views[parent] if work is None else work
    for name, disk in views.items():
        if name != "gold":
            layer = catalog["work"] if name == "work" else catalog["saved"][name]
            source = parent if name == "work" else saved[name][0]
            assert layer["parent"] == source, (name, "wrong backing layer")
            base = views[source]
            mask = load(layer["file"])
            keys = {k for k in base.keys() | disk.keys() if base.get(k) != disk.get(k)}
            assert mask.keys() == keys, (name, "wrong changed blocks", mask, keys)
            for k, row in mask.items():
                assert len(row) == 4
                for i, byte in enumerate(row):
                    value = disk.get(k, ZERO)[i]
                    inherited = base.get(k, ZERO)[i]
                    assert (byte is None) == (value == inherited), (name, k, i, "inheritance")
                    assert byte is None or byte == value, (name, k, i, "wrong byte")
        assert json.loads(run("show", name)) == disk, (name, "wrong resolved disk")
    if clean:
        assert set((pool / "objects").iterdir()) == live, "unreferenced disk objects"
    assert files() == before, "show modified the pool"
    for key, image in [("seed", SEED), ("new image", FRESH), ("blank", {})]:
        assert (pool / key).read_text() == json.dumps(image), "input image changed"


def branches():
    check(SEED, {})
    run("save", "stock")
    dev = edit(SEED, "1", [0, 8, 0, 4])
    run("save", "dev")
    leaf = edit(dev, "9", ZERO)
    run("save", "leaf")
    run("restore", "stock")
    fork = edit(SEED, FAR, [1, 4, 0, 0])
    run("save", "fork")
    run("reset")
    stash = edit(SEED, "1", [10, 0, 4, 4])
    stash = edit(stash, "9", ZERO)
    stash = edit(stash, "92", [5, 0, 3, 4])
    run("save", "stash")
    saved = {"stock": ("gold", SEED), "dev": ("stock", dev), "leaf": ("dev", leaf),
             "fork": ("stock", fork), "stash": ("gold", stash)}
    run("restore", "leaf")
    work = edit(leaf, "92", [5, 0, 3, 4])
    check(SEED, saved, "leaf", work)
    run("promote")
    check(work, saved)

    run("save", "release")
    saved["release"] = ("gold", work)
    run("restore", "stash")
    edit(stash, "33", [17, 0, 0, 0])
    run("rebuild", "new image")
    check(FRESH, saved)
    for name, (_, disk) in saved.items():
        run("restore", name)
        assert json.loads(run("show", "work")) == disk, (name, "restore")
    run("reset")
    check(FRESH, saved)
    run("rebuild", "blank")
    check({}, saved)
    run("restore", "fork")
    run("promote")
    check(fork, saved)


def interrupted(command, point):
    base = edit(SEED, "1", [10, 2, 0, 4])
    run("save", "base")
    saved = {"base": ("gold", base)}
    work = edit(base, "9", ZERO)
    work = edit(work, "77", [0, 255, 4, 0])
    target = work if command == ("promote",) else FRESH
    run(*command, cut=point)
    if point == "staged":
        check(SEED, saved, "base", work, clean=False)
    else:
        check(target, saved, clean=False)
    run(*command)
    check(target, saved)


cases = [(cmd, point) for cmd in [("promote",), ("rebuild", "new image")]
         for point in ["staged", "published"]]
for case in [(), *cases]:
    with tempfile.TemporaryDirectory(prefix="disk pool ") as directory:
        pool = Path(directory)
        for key, image in [("seed", SEED), ("new image", FRESH), ("blank", {})]:
            (pool / key).write_text(json.dumps(image))
        run("init", "seed")
        if case:
            interrupted(*case)
        else:
            branches()
