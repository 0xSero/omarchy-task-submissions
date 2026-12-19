"""Subprocess file-tree and omarchy-hook execution checks."""
import json
import os
from pathlib import Path
import random
import stat
import subprocess
import tempfile

UPGRADE = "/app/bin/omarchy-hook-upgrade"
RUNNER = "/app/bin/omarchy-hook"


def put(path, data, mode):
    path.write_bytes(data)
    path.chmod(mode)


def snapshot(root, strict=False):
    out = {}
    for path in [root, *root.rglob("*")]:
        st = path.lstat()
        body = None
        if stat.S_ISLNK(st.st_mode):
            body = os.readlink(path)
        if stat.S_ISREG(st.st_mode):
            body = path.read_bytes()
        out[str(path.relative_to(root))] = (
            st.st_mode, body, (st.st_ino, st.st_ctime_ns) if strict else None
        )
    return out


def attempt(root, old, new, expected=None):
    hooks = root / "post-update.d"
    receipt = root / "manifest"
    incoming = root / "incoming.json"
    receipt.write_text(json.dumps(old, indent=2), encoding="utf-8")
    incoming_bytes = json.dumps(new, indent=2).encode("utf-8")
    incoming.write_bytes(incoming_bytes)
    keep = hooks / "91 local.sample"
    put(keep, b"personal\x00", 0o640)
    (hooks / "92-user").symlink_to(keep.name)
    legacy = root / "post-update"
    put(legacy, b"legacy", 0o700)
    before = snapshot(root, strict=True)
    for _ in range(2):
        proc = subprocess.run([UPGRADE, str(hooks), str(receipt), str(incoming)],
                              capture_output=True, text=True, timeout=10)
        assert incoming.read_bytes() == incoming_bytes, "modified incoming manifest"
        if expected is None:
            assert proc.returncode != 0, (old, new, "missed conflict")
            assert snapshot(root, strict=True) == before, "write during conflict"
            continue
        assert proc.returncode == 0, (old, new, "unexpected conflict", proc.stderr)
        assert receipt.is_file() and not receipt.is_symlink()
        assert json.loads(receipt.read_bytes()) == new
        assert set(root.iterdir()) == {hooks, receipt, incoming, legacy}
        assert {p.name for p in hooks.iterdir()} == set(expected) | {keep.name, "92-user"}
        after = snapshot(root, strict=True)
        for key in ["post-update", "post-update.d/91 local.sample", "post-update.d/92-user"]:
            assert before[key] == after[key], key
        for name, (data, mode) in expected.items():
            path = hooks / name
            assert stat.S_ISREG(path.lstat().st_mode), name
            assert path.read_bytes() == data, (name, data)
            assert stat.S_IMODE(path.stat().st_mode) == mode, name


for count in range(2, 10):
    for shift in range(1, count):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            hooks = root / "post-update.d"
            hooks.mkdir()
            old, new, expected = {}, {}, {}
            names = [f"{n:02} run Ω" for n in range(count)]
            random.Random(count * 100 + shift).shuffle(names)
            for i, name in enumerate(names):
                k = f"pkg-{i}"
                dest = names[(i + shift) % count]
                base = f"old-{i}\n"
                text = base if i % 4 == 0 else f"next-{i}\n"
                old[k], new[k] = [name, base], [dest, text]
                if i % 4 == 1:
                    continue  # opted out
                mode = 0o600 + i
                live = [b"\xffedit\r\n", None, base.encode(), text.encode()][i % 4]
                put(hooks / name, live, mode)
                expected[dest] = (text.encode() if i % 4 == 2 else live, mode)
            old["gone"] = ["50 removed", "old"]
            put(hooks / "50 removed", b"old", 0o700)
            old["retired"] = ["51 reuse", "same"]
            put(hooks / "51 reuse", b"same", 0o600)
            new["fresh"] = ["51 reuse", "same"]
            expected["51 reuse"] = (b"same", 0o755)
            attempt(root, old, dict(reversed(list(new.items()))), expected)

for case in ("edit", "retire", "dangling", "outside", "directory", "fifo",
             "identical", "reserved", "destination-link"):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        hooks = root / "post-update.d"
        hooks.mkdir()
        put(hooks / "10", b"a", 0o755)
        old = {"first": ["10", "a"], "last": ["20", "b"]}
        new = {"first": ["11", "a2"], "last": ["30", "b2"]}
        p = hooks / "20"
        if case in ("edit", "retire"):
            put(p, b"local", 0o755)
            if case == "retire":
                del new["last"]
        elif case == "directory":
            p.mkdir()
        elif case == "fifo":
            os.mkfifo(p)
        elif case in ("outside", "dangling"):
            p.symlink_to(root / ("post-update" if case == "outside" else "missing"))
        elif case == "destination-link":
            (hooks / "30").symlink_to("missing")
        else:
            if case == "identical":
                put(p, b"b", 0o755)
            put(hooks / "30", b"b2", 0o700)
        attempt(root, old, new)

# Upgrade into unused names, including a previously removed opt-out.
with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    hooks = root / "post-update.d"
    hooks.mkdir()
    put(hooks / "10", b"user copy", 0o701)
    attempt(root, {"a": ["10", "a"], "b": ["20", "b"], "c": ["30", "c"]},
            {"a": ["41", "a"], "b": ["42", "new"], "d": ["43", "fresh"]},
            {"41": (b"user copy", 0o701), "43": (b"fresh", 0o755)})

with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    hooks = root / "post-update.d"
    hooks.mkdir()
    put(hooks / "10", b"locally edited", 0o755)
    attempt(root, {"a": ["10", "old"]}, {"a": ["10", "new"]})

# Remove the last pack without disturbing the user's other hooks.
with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    hooks = root / "post-update.d"
    hooks.mkdir()
    put(hooks / "01", b"stock", 0o701)
    attempt(root, {"a": ["01", "stock"], "b": ["02", "disabled"]}, {}, {})

# A fresh installation and a later rename must preserve shipped bytes.
with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    hooks = root / "post-update.d"
    hooks.mkdir()
    text = "echo café\r\n"
    pack = {"sync": ["11 café", text]}
    attempt(root, {}, pack, {"11 café": (text.encode(), 0o755)})
    (hooks / "92-user").unlink()
    attempt(root, pack, {"sync": ["12 café", text + "exit 0\n"]},
            {"12 café": ((text + "exit 0\n").encode(), 0o755)})

# End-to-end check with the real Omarchy hook runner after a priority swap.
with tempfile.TemporaryDirectory() as d:
    home = Path(d)
    hooks = home / ".config" / "omarchy" / "hooks" / "post-update.d"
    hooks.mkdir(parents=True)
    put(hooks / "10-notify", b"#!/bin/bash\necho notify:local:$1\n", 0o750)
    put(hooks / "20-cache", b"#!/bin/bash\necho cache:v1:$1\n", 0o755)
    put(hooks / "40-old", b"#!/bin/bash\necho old:v1:$1\n", 0o755)
    put(hooks / "50-user.sample", b"#!/bin/bash\necho sample:$1\n", 0o755)
    put(hooks / "90-user", b"#!/bin/bash\necho user:$1\n", 0o755)
    receipt = home / "receipt.json"
    incoming = home / "incoming.json"
    receipt.write_text(json.dumps({
        "notify": ["10-notify", "#!/bin/bash\necho notify:v1:$1\n"],
        "cache": ["20-cache", "#!/bin/bash\necho cache:v1:$1\n"],
        "telemetry": ["30-telemetry", "#!/bin/bash\necho telemetry:v1:$1\n"],
        "old": ["40-old", "#!/bin/bash\necho old:v1:$1\n"],
    }), encoding="utf-8")
    incoming.write_text(json.dumps({
        "notify": ["20-cache", "#!/bin/bash\necho notify:v1:$1\n"],
        "cache": ["10-notify", "#!/bin/bash\necho cache:v2:$1\n"],
        "telemetry": ["30-telemetry", "#!/bin/bash\necho telemetry:v2:$1\n"],
        "fresh": ["60-fresh", "#!/bin/bash\necho fresh:v1:$1\n"],
    }), encoding="utf-8")
    up = subprocess.run([UPGRADE, str(hooks), str(receipt), str(incoming)],
                        capture_output=True, text=True, timeout=10)
    assert up.returncode == 0, up.stderr
    env = dict(os.environ, HOME=str(home), LC_ALL="C")
    run = subprocess.run([RUNNER, "post-update", "ok"], env=env,
                         capture_output=True, text=True, timeout=10)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "cache:v2:ok",
        "notify:local:ok",
        "fresh:v1:ok",
        "user:ok",
    ], run.stdout
