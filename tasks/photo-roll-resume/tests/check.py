"""Replay one launcher invocation per interpreter. Only files survive a card swap."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

EXTS = (".jpg", ".raf", ".xmp")


def invoke(root, volume, rel, calls, interrupt):
    sys.path.insert(0, "/app")
    from roll import import_shot
    card, library, state = (root / p for p in ("SD card", "Pictures", "state"))
    seen = []
    stopped = False

    def publish(src, dst):
        nonlocal stopped
        assert not stopped
        assert isinstance(src, Path) and isinstance(dst, Path)
        assert (src, dst) == tuple(map(Path, calls[len(seen)])), (src, dst, calls)
        assert not dst.exists()
        seen.append(dst)
        if interrupt == [len(seen), "before"]:
            stopped = True
            raise InterruptedError("before")
        with dst.open("xb") as handle:
            handle.write(src.read_bytes())
        if interrupt == [len(seen), "after"]:
            stopped = True
            raise InterruptedError("after")

    try:
        value = import_shot(card, library, state, volume, rel, publish)
    except InterruptedError:
        assert stopped and interrupt and len(seen) == interrupt[0]
    else:
        assert interrupt is None and value == expected and len(seen) == len(calls)


def snapshot(folder):
    return {str(p.relative_to(folder)): p.read_bytes() if p.is_file() else None
            for p in folder.rglob("*")}


def scenario(root, base, phase, nth, blocked):
    card, lib, state = (root / p for p in ("SD card", "Pictures", "state"))
    for path in (card, lib, state):
        path.mkdir()
    (lib / (base + ".txt")).write_bytes(b"notes")
    for index in range(blocked):
        name = base if index == 0 else f"{base}~{index+1}"
        (lib / (name + ".xmp")).write_bytes(b"x")
    rel = "DCIM/100 Trip/" + base
    full = (b"jpeg", b"raw1", b"x")

    def slot(i):
        return base if i + blocked == 1 else f"{base}~{i+blocked}"

    def run(which, volume="card A", path=rel, data=full, stop=None):
        stem = slot(which)
        for f in card.rglob("*"):
            if f.is_file():
                f.unlink()
        before = snapshot(lib)
        calls = []
        for ext, blob in zip(EXTS, data):
            if blob is None:
                continue
            src = card / (path + ext)
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_bytes(blob)
            os.utime(src, (1700000000, 1700000000))
            if stem + ext in before:
                assert before[stem + ext] == blob
            else:
                calls.append((str(src), str(lib / (stem + ext))))
        unchanged = snapshot(card)
        count = len(calls) if not stop else stop[0] - int(stop[1] == "before")
        for src, dst in calls[:count]:
            before[Path(dst).name] = Path(src).read_bytes()
        spec = json.dumps([volume, path, calls, stop, stem])
        subprocess.run([sys.executable, "-I", "-B", __file__, str(root), spec],
                       check=True, timeout=3)
        assert snapshot(lib) == before, (stem, phase, nth)
        assert snapshot(card) == unchanged

    run(1, stop=[nth, phase])
    run(2, "card B")
    run(1)
    run(1)
    run(3, path="DCIM/101 Trip/" + base)
    run(4, data=(b"jpeg", b"raw2", b"x"))
    run(1)
    (lib / (slot(1) + ".raf")).unlink()
    run(1)
    (lib / (slot(1) + ".jpg")).write_bytes(b"edit")
    run(5, stop=[1, "before"])
    for ext in EXTS:
        (lib / (slot(1) + ext)).unlink()
    run(6, data=(b"jpeg", None, b"x"))
    run(5)
    (lib / (slot(6) + ".raf")).write_bytes(b"surprise")
    run(7, data=(b"jpeg", None, b"x"))
    run(8, data=(b"jpeg", None, None))
    run(2, "card B")


if len(sys.argv) > 1:
    volume, rel, calls, interrupt, expected = json.loads(sys.argv[2])
    invoke(Path(sys.argv[1]), volume, rel, calls, interrupt)
else:
    for phase in ("before", "after"):
        for i, name in enumerate(("DSC0007", "제주.오후 2", "Plum~2"), 1):
            with TemporaryDirectory() as tmp:
                scenario(Path(tmp), name, phase, i, i - 1)
