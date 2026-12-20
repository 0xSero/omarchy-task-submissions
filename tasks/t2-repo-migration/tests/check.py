import json
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


# The reload observes the actual files on disk, before success may be published.
RELOAD = """import json
from pathlib import Path

files = {str(p): p.read_bytes().hex() for p in Path('etc').rglob('*')
         if p.is_file() and not p.is_symlink()}
with open('reload.log', 'a') as log:
    print(json.dumps([Path('state/t2').exists(), files]), file=log)
raise SystemExit(int(Path('refuse').exists()))
"""
AUDIO = "apple-t2-audio-config"
FAN = "t2fanrd"
MAIN = "etc/pacman.conf"


def fixture(base, configs, installed):
    root = Path(base) / "upgrade root"
    (root / "state").mkdir(parents=True)
    (root / "installed.json").write_text(json.dumps(installed))
    (root / "reload.py").write_text(RELOAD)
    for index, (name, data) in enumerate(configs.items()):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod((0o640, 0o600, 0o644)[index % 3])
    return root


def snapshot(root):
    files = {}
    for path in root.rglob("*"):
        name = str(path.relative_to(root))
        if path.is_symlink():
            files[name] = ("link", str(path.readlink()))
        elif path.is_file() and name != "reload.log":
            files[name] = (stat.S_IMODE(path.stat().st_mode), path.read_bytes())
    return files


def run(root, success):
    result = subprocess.run([sys.executable, "-I", "/app/migrate.py", str(root)],
                            cwd=root.parent, capture_output=True, timeout=5)
    assert (result.returncode == 0) == success, ("expected success" if success else
                                                "expected rejection", result.stderr)


def check_reload(root, expected):
    log = root / "reload.log"
    assert log.is_file(), "configuration was not reloaded"
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    config = {name: data.hex() for name, (mode, data) in expected.items()
              if name.startswith("etc/") and mode != "link"}
    assert calls == [[False, config]], "reload must see exactly the new files before publication"


def reject(root):
    original = snapshot(root)
    run(root, False)
    assert not (root / "state/t2").exists(), "unsuccessful migration published state"
    assert snapshot(root) == original, "unsuccessful migration changed the tree"


def migrate(root, changes, packages, refuse_first=False):
    before = snapshot(root)
    expected = before.copy()
    for name, data in changes.items():
        expected[name] = (before[name][0], data)
        expected["state/t2/originals/" + name] = before[name]
    if refuse_first:
        (root / "refuse").touch()
        reject(root)
        check_reload(root, expected)
        (root / "refuse").unlink()
        (root / "reload.log").unlink()

    run(root, True)
    check_reload(root, expected)
    plan = root / "state/t2/reinstall.json"
    assert plan.is_file() and not plan.is_symlink(), "missing reinstall plan"
    assert json.loads(plan.read_text()) == packages, "reinstall only exact installed names"
    actual = snapshot(root)
    del actual["state/t2/reinstall.json"]
    different = [p for p in expected.keys() | actual.keys() if expected.get(p) != actual.get(p)]
    assert not different, f"unexpected content, modes, aliases or backups: {different}"


# Nested, aliased and globbed sources. Two distinct targets share a basename.
with TemporaryDirectory() as base:
    head = b"[options]\nColor\n  # Include = /etc/ignored.conf\n"
    tail = (b"[core]\nInclude = /etc/route #1.conf\nInclude=/etc/enabled/*\n"
            b"[arch-mact2-preview]\nServer = /mirror/#keep")
    old = b"  [arch-mact2]  \nServer = /old\nInclude = /etc/retired.conf\n"
    route = b"[routes]\n\tInclude = /etc/catalog/*.conf  \n"
    first = b"[local]\r\n# [arch-mact2]\r\nServer = /local\r\n"
    last = b"  [kept]\r\nSigLevel = Required\r\n"
    other = b"[other]\nServer = /other"
    root = fixture(base, {
        MAIN: head + old + tail,
        "etc/retired.conf": b"[arch-mact2]\nServer = /retired",
        "etc/route #1.conf": b"[arch-mact2]\n# discard\n" + route,
        "etc/catalog/local.conf": first + b"[arch-mact2]\r\n# drop\r\n\r\n" + last + b"[arch-mact2]",
        "etc/archive/local.conf": b"[arch-mact2]\nServer = /archive\n" + other,
        "etc/enabled/.hidden": old,
        "etc/ignored.conf": old,
    }, {"t2bce_audio-alsa-ucm-conf": [AUDIO], FAN: []})
    (root / "etc/enabled/10-main").symlink_to("../catalog/local.conf")
    (root / "etc/enabled/20-other").symlink_to("../archive/local.conf")
    migrate(root, {MAIN: head + tail, "etc/retired.conf": b"", "etc/route #1.conf": route,
                   "etc/catalog/local.conf": first + last, "etc/archive/local.conf": other},
            ["omarchy/t2fanrd"], refuse_first=True)

    # A later refresh must not cause a completed migration to run again.
    (root / MAIN).write_bytes(old)
    (root / "refuse").touch()
    completed = snapshot(root)
    log = (root / "reload.log").read_bytes()
    run(root, True)
    assert snapshot(root) == completed and (root / "reload.log").read_bytes() == log

# Healthy trees still need a plan, including the empty plan for providers only.
for installed, plan in [({FAN: [], AUDIO: []}, ["omarchy/" + AUDIO, "omarchy/" + FAN]),
                        ({"t2fanrd-git": [FAN], "audio-compat": [AUDIO]}, [])]:
    with TemporaryDirectory() as base:
        root = fixture(base, {MAIN: b"[core]\n# [arch-mact2]\nServer = /core\n"}, installed)
        migrate(root, {}, plan)

# The second fragment's Server would silently leak into core.
with TemporaryDirectory() as base:
    root = fixture(base, {
        MAIN: b"[core]\nInclude = /etc/parts/*\n[extra]\nServer = /extra\n",
        "etc/parts/10-repo": b"[arch-mact2]\nServer = /legacy\n",
        "etc/parts/20-mirror": b"Server = /fallback\n",
    }, {AUDIO: []})
    reject(root)
    assert not (root / "reload.log").exists(), "unsafe mirror reassignment reached reload"

# Losing one occurrence of an unrelated section is not safe, even via an alias.
with TemporaryDirectory() as base:
    root = fixture(base, {
        MAIN: b"[core]\nInclude=/etc/common\n[arch-mact2]\nInclude=/etc/alias\n[extra]\n",
        "etc/common": b"[shared]\nServer = /shared\n",
    }, {})
    (root / "etc/alias").symlink_to("common")
    reject(root)
    assert not (root / "reload.log").exists(), "lost duplicate section reached reload"
