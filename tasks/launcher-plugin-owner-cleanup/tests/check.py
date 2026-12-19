"""Black-box checks with real directories, injected callbacks and no desktop session."""
import asyncio
from copy import deepcopy
import json
import os
from pathlib import Path
import random
import secrets
import shlex
import signal
import sys
from tempfile import TemporaryDirectory

PROBE = Path(__file__).resolve().with_name("probe.py")
BUILTIN = Path("/usr/share/omarchy/shell/plugins/omarchy.clock/bin/open")
SLOTS = ("left", "centerBegin", "center", "centerEnd", "right")
quote = shlex.quote


def snapshot(root):
    """Include links themselves, empty directories, modes and untouched file contents."""
    state = {}
    for path in root.rglob("*"):
        info = path.lstat()
        if path.is_symlink():
            value = os.readlink(path)
        elif path.is_dir():
            value = None
        else:
            value = path.read_bytes()
        state[path] = (info.st_mode, value, info.st_mtime_ns if value is not None else None)
    return state


def compare(actual, expected):
    missing = expected.keys() - actual.keys()
    extra = actual.keys() - expected.keys()
    changed = [p for p in actual.keys() & expected.keys() if actual[p] != expected[p]]
    assert not (missing or extra or changed), (f"missing {missing}", f"extra {extra}",
                                              f"changed {changed}")


async def probe(world, operation, *args, prompt=None, accept=False, events=()):
    """Verify every callback and require a final result even on a clean exit."""
    nonce = secrets.token_hex(16)
    before = snapshot(world.root)
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-B", str(PROBE), cwd=world.root,
        env={**world.env, "PATH": os.defpath}, start_new_session=True,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )

    async def receive(kind):
        line = await proc.stdout.readline()
        if not line:
            raise AssertionError(f"{operation}: child exited without {kind}")
        try:
            message = json.loads(line)
        except ValueError as error:
            raise AssertionError(f"{operation}: invalid child output {line!r}") from error
        assert isinstance(message, list) and message[:2] == [nonce, kind], (operation, message)
        return message[2:]

    try:
        async with asyncio.timeout(5):
            proc.stdin.write((json.dumps([nonce, operation, args]) + "\n").encode())
            if prompt is not None:
                confirmation = await receive("confirm")
                assert confirmation == list(prompt), (confirmation, prompt)
                compare(snapshot(world.root), before)
                proc.stdin.write(b"y\n" if accept else b"n\n")
            proc.stdin.close()
            for event in events:
                call = await receive("handler")
                assert call == list(event), (call, event)
            result, = await receive("result")
            extra = await proc.stdout.readline()
            assert not extra, (operation, extra)
            assert await proc.wait() == 0, (operation, proc.returncode)
    finally:
        if proc.returncode is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
    if operation != "remove":
        compare(snapshot(world.root), before)
    return result


class World:
    def __init__(self, root, custom=True, home_name="home"):
        self.root = Path(root)
        self.home = self.root / home_name
        self.plugins = self.home / ".config/omarchy/plugins"
        self.config = self.plugins.parent / "shell.json"
        data = self.root / "data home" if custom else self.home / ".local/share"
        self.apps = data / "applications"
        self.system = [self.root / name / "applications" for name in ("local", "system")]
        self.env = {"HOME": str(self.home),
                    "XDG_DATA_DIRS": ":".join(str(d.parent) for d in self.system)}
        if custom:
            self.env["XDG_DATA_HOME"] = str(data)
        for folder in (self.plugins, self.apps, *self.system):
            folder.mkdir(parents=True)
        self.refresh = ("update-desktop-database", str(self.apps))

    def install(self, ident, dev=False, executable="open"):
        plugin = self.plugins / ident
        if dev:
            checkout = self.root / "dev checkouts" / ident
            checkout.mkdir(parents=True)
            plugin.symlink_to(checkout)
        program = plugin / "bin" / executable
        program.parent.mkdir(parents=True)
        program.write_text(f"#!/bin/bash\ntouch '{self.root}/executed'\n")
        program.chmod(0o755)
        (plugin / "manifest.json").write_text(json.dumps({"id": ident}))
        return program

    def desktop(self, name, command, fallback=None, folder=None, action=None):
        path = (folder or self.apps) / (name + ".desktop")
        lines = ["[Desktop Entry]", "Type=Application", "Name=" + name]
        if command is not None:
            lines.append("Exec=" + command)
        if fallback:
            lines.append("TryExec=" + fallback)
        if action:
            lines.extend(["[Desktop Action Settings]", "Exec=" + action])
        path.write_text("\n".join(lines) + "\n")
        return path

    def owner(self, path, expected):
        results = asyncio.run(probe(self, "owner", str(path), str(self.home), str(self.plugins)))
        assert results == [expected, expected], (path, results, expected)

    def check(self, key, *, success=True, events=(), delete=(), config=None,
              prompt=None, accept=True, claims=(), name="Weather & time"):
        before = snapshot(self.root)
        expected = before.copy()
        for path in delete:
            assert path in expected, path
            for item in list(expected):
                if item == path or path in item.parents:
                    del expected[item]

        confirmation = (prompt, name or key.removesuffix(".desktop")) if prompt else None
        status = asyncio.run(probe(self, "remove", key, name, self.env, claims,
                                   prompt=confirmation, accept=accept, events=events))
        assert type(status) is int and (status == 0) == success, (key, status, success)
        actual = snapshot(self.root)
        if config is not None:
            content = json.loads(self.config.read_text())
            assert content == config, (key, content, config)
            del expected[self.config], actual[self.config]
        compare(actual, expected)


def lifecycle(w):
    ident = "weather.Pro_2-x"
    tool = w.install(ident, executable="show now")
    twin = w.install(ident + "-extra")
    keep = {
        "enabledPlugins": [ident + "-extra", "omarchy.clock"],
        "plugins": [{"id": "other", "label": ident}, ident + "-extra"],
        "bar": {"layout": {slot: [{"id": "omarchy.clock", "format": ident}]
                           for slot in SLOTS}, "background": "none"},
        "dock": {"pinned": [ident]}, "version": 1,
    }
    start = deepcopy(keep)
    start["enabledPlugins"] += [ident, ident]
    start["plugins"].insert(1, {"id": ident, "enabled": True})
    for widgets in start["bar"]["layout"].values():
        widgets.extend([ident, {"id": ident, "color": "blue"}])
    w.config.write_text(json.dumps(start))
    target = w.desktop("Forecast", f'/usr/bin/env CITY="New York" "{tool}" %U')
    second = w.desktop("Radar", "sh -c " + quote(f'exec "{tool}" --radar'))
    third = w.desktop("Notes", "/usr/bin/env MODE=x wrapper", quote(str(tool)))
    w.desktop("Other", str(twin), quote(str(tool)))
    w.desktop("System", quote(str(tool)), folder=w.system[0])
    w.desktop("Web", "omarchy-webapp-handler chat", quote(str(tool)))
    w.desktop("Top", f'$TERMINAL -e "{tool}"', quote(str(tool)))
    w.desktop("Editor", f'editor "{tool}"', action=quote(str(tool)))
    default = w.home / ".local/share/applications"
    default.mkdir(parents=True)
    w.desktop("Radar", quote(str(tool)), folder=default)
    (tool.parent / "other-plugin").symlink_to(twin.parent)
    (w.apps / "Forecast.desktop.bak").write_bytes(target.read_bytes())
    (w.apps / "Link.desktop").symlink_to(second)
    (w.apps / "sub").mkdir()
    w.desktop("Nested", quote(str(tool)), folder=w.apps / "sub")
    w.check("Forecast", prompt=ident, success=False, accept=False)
    w.check("Radar.desktop", prompt=ident, name="", config=keep,
            events=[("shell-plugin-remove", ident), w.refresh],
            delete=[target, second, third, w.plugins / ident])
    w.check("Forecast", success=False)


def parsing(w):
    tool = w.install("desk.clock", executable="open clock")
    twin = w.install("desk.clock2")
    path = w.apps / "Control.desktop"
    line = f'env TEST="x=y" "{tool}" --open %f'
    path.write_text(f"""[Desktop Action Before]
Exec=omarchy-launch-webapp
[Desktop Entry]
# Exec={twin}
  # TryExec=ignore
  Name = A=B\x20\x20
Exec = {line}
Exec={twin}
TryExec={twin}

[Desktop Action Later]
Exec=xdg-terminal-exec -e top
TryExec=ignore
Icon=ignore
""")
    fields = asyncio.run(probe(w, "parse", str(path)))
    assert fields == {"Exec": line, "TryExec": str(twin), "Name": "A=B"}
    w.owner(path, "desk.clock")
    for command in [
        str(tool).replace(" ", "\\ "), quote(str(tool)),
        f'"$HOME/{tool.relative_to(w.home)}" %U',
        f'env A=B C="d e" "~/{tool.relative_to(w.home)}"',
        "/bin/sh -c " + quote(f'env KEY=val "{tool}"'),
        "env A=1 sh -c " + quote(f'exec "{tool}" --flag a=b') + " ignored",
    ]:
        w.owner(w.desktop("Quoted", command), "desk.clock")
    w.owner(w.desktop("Only", None, quote(str(tool))), "desk.clock")
    w.owner(w.desktop("Escaped", "env A=B proxy", str(tool).replace(" ", "\\ ")), "desk.clock")
    w.owner(w.desktop("Proxy", "sh -c 'exec proxy'", str(twin)), "desk.clock2")
    w.owner(w.desktop("Other", "env PROG=" + str(twin) + " viewer", action=str(twin)), None)
    w.owner(w.desktop("NoMain", None, action=str(twin)), None)
    comments = w.desktop("Comments", None)
    comments.write_text(f"[Desktop Entry]\n# Exec={twin}\n[Desktop Action Run]\nTryExec={twin}\n")
    w.owner(comments, None)
    w.owner(w.desktop("Invalid", f'"{tool}'), None)
    w.owner(w.desktop("Alias", "viewer"), None)
    (w.apps / "Linked.desktop").symlink_to(path)
    w.owner(w.apps / "Linked.desktop", None)
    w.check("Control", prompt="desk.clock", accept=False, success=False)


def boundaries(w):
    tool = w.install("clock")
    other = w.install("clock2")
    dev = w.install("dev-clock", dev=True)
    escape = tool.parent / "outside"
    escape.symlink_to(other)
    loop = tool.parent / "loop"
    loop.symlink_to("loop")
    inside = tool.parent / "alias"
    inside.symlink_to(tool)
    w.owner(w.desktop("Inside", str(inside)), "clock")
    (w.plugins / "builtin").symlink_to(BUILTIN.parents[1])
    assert BUILTIN.is_file()
    decoys = [
        BUILTIN, w.plugins / "builtin/bin/open", escape, loop, dev.resolve(),
        w.plugins / "clock/../clock2/bin/open", tool.parent / "../bin/open",
        tool.parent, tool.parent / "missing", w.plugins / "clock", "bin/open",
    ]
    for bad in (".hidden", "-leading", "a..b", "bad@id", "_private", "élan"):
        decoys.append(w.install(bad))
    fake = w.root / "elsewhere" / str(tool).lstrip("/")
    fake.parent.mkdir(parents=True)
    fake.write_bytes(tool.read_bytes())
    decoys.append(fake)
    for decoy in decoys:
        item = w.desktop("Decoy", quote(str(decoy)), action=str(tool))
        w.owner(item, None)
        w.check("Decoy", delete=[item], events=[w.refresh])

    for command in [f'viewer "{tool}"', f'env DATA={tool} /bin/true',
                    f"sh -c 'echo {tool}'", f"echo $(touch {w.root}/executed)"]:
        item = w.desktop("Argument", command)
        w.owner(item, None)
        w.check("Argument", delete=[item], events=[w.refresh])

    item = w.desktop("Development", str(dev))
    w.owner(item, "dev-clock")
    w.check("Development", prompt="dev-clock", accept=False, success=False)
    w.check("Development", prompt="dev-clock",
            events=[("shell-plugin-remove", "dev-clock"), w.refresh],
            delete=[item, w.plugins / "dev-clock"])


def routes(w):
    tool = w.install("mine")
    for command, route in [
        ("omarchy-launch-webapp https://example.test", "webapp"),
        ("env FOO=bar /usr/bin/omarchy-webapp-handler %u", "webapp"),
        (f'$TERMINAL --class top -e {tool}', "tui"),
        (f'xdg-terminal-exec -e {tool}', "tui"),
    ]:
        path = w.desktop("Special", command, str(tool))
        w.owner(path, None)
        w.check("Special.desktop", events=[(route, "Special")])
    for command in ("echo omarchy-launch-webapp", "xdg-terminal-exec --title=-e"):
        path = w.desktop("Ordinary", command, action="omarchy-webapp-handler")
        w.check("Ordinary", delete=[path], events=[w.refresh])
    for name in (".", "..", "", "-flag", "a\nb", "bad", "sub/file"):
        (w.apps / (name + ".desktop")).parent.mkdir(exist_ok=True)
        w.desktop(name, "viewer")
    for bad in (".", "..", "", ".desktop", "-flag", "a\nb", "sub/file", "missing"):
        w.check(bad, success=False)
    first, last = w.system
    w.desktop("Chat", "omarchy-webapp-handler", folder=last)
    w.check("Chat", events=[("webapp", "Chat")])
    system = w.desktop("Mixed", str(tool), folder=first)
    w.desktop("Mixed", "viewer", folder=last)
    local = w.desktop("Mixed", "viewer")
    w.check("Mixed.desktop", delete=[local], events=[w.refresh])
    w.check("Mixed", claims=["pacman", "flatpak"], events=[("pacman", str(system))])
    app = w.desktop("org.demo.App", "viewer", folder=last)
    events = [("pacman", str(app)), ("flatpak", "org.demo.App")]
    w.check("org.demo.App.desktop", claims=["flatpak"], events=events)
    w.check("org.demo.App", success=False, events=events)

    w.env["XDG_DATA_HOME"] = ""
    w.env.pop("XDG_DATA_DIRS")
    default = w.home / ".local/share/applications"
    default.mkdir(parents=True)
    item = w.desktop("omarchy-demo", "viewer", folder=default)
    w.check("omarchy-demo", delete=[item], events=[("update-desktop-database", str(default))])
    w.check("omarchy-demo", claims=["pacman"],
            events=[("pacman", "/usr/local/share/applications/omarchy-demo.desktop")])
    w.env["XDG_DATA_DIRS"] = ""
    w.check("omarchy-viewer", claims=["pacman"],
            events=[("pacman", "/usr/share/applications/omarchy-viewer.desktop")])


def random_command(rng, program, home):
    path = rng.choice([str(program), "~/" + str(program.relative_to(home)),
                       "$HOME/" + str(program.relative_to(home))])
    token = rng.choice([quote(path), f'"{path}"', path.replace(" ", "\\ ")])
    inner = quote(f'exec {token} --view "New York"')
    return rng.choice([
        (token + " %f", None), (f"env FOO=1 {token}", None),
        (f'/usr/bin/env LANG=C NAME="foo bar" {token} --open %U', None),
        ("sh -c " + inner, None), ("env WAYLAND=1 /bin/sh -c " + inner, None),
        ("env THEME=light proxy", token), (None, token),
    ])


def random_config(rng, ids, target):
    # Build the survivors first. Inject the removable entries into a deep copy
    # so the oracle doesn't need to parse or filter the resulting document.
    peers = [key for key in ids if key != target] + ["omarchy.clock", target + ".alt"]
    rng.shuffle(peers)
    settings = [{"id": key, "options": {"id": target, "size": rng.randrange(100)}}
                for key in peers]
    mapping = rng.choice([True, False])
    saved = {
        "plugins": {s["id"]: s["options"] for s in settings} if mapping else settings,
        "enabledPlugins": peers[:rng.randint(1, len(peers))],
        "bar": {"position": rng.choice(["left", "top", "bottom"]),
                "layout": {slot: rng.sample(settings, rng.randint(0, len(settings)))
                           for slot in SLOTS}},
        "custom": {"id": target, "enabledPlugins": [target], "title": "café"},
    }
    start = deepcopy(saved)

    def insert(array, value):
        array.insert(rng.randrange(len(array) + 1), value)

    insert(start["enabledPlugins"], target)
    if mapping:
        start["plugins"][target] = {"opacity": rng.random()}
    else:
        insert(start["plugins"], rng.choice([target, {"id": target, "enabled": False}]))
    for slot in rng.sample(SLOTS, rng.randint(1, len(SLOTS))):
        insert(start["bar"]["layout"][slot], rng.choice([target, {"id": target}]))
    for optional in ("enabledPlugins", "plugins", "bar"):
        if rng.randrange(6) == 0:
            del saved[optional], start[optional]
    return start, saved


def generated(w, rng):
    ids = [f"p{index}.{rng.getrandbits(24):06x}_ui" for index in range(rng.randint(1, 8))]
    target = rng.choice(ids)
    start, saved = random_config(rng, ids, target)
    w.config.write_text(json.dumps(start, indent=1))
    owned = []
    for ident in ids:
        tool = w.install(ident, dev=rng.choice([True, False]),
                         executable=rng.choice(["launch", "show panel", "new tab"]))
        for _ in range(rng.randint(1, 5)):
            name = f"Menu {rng.getrandbits(64):016x}"
            command, fallback = random_command(rng, tool, w.home)
            path = w.desktop(name, command, fallback, action="omarchy-launch-webapp")
            if ident == target:
                owned.append(path)
                chosen_tool = tool

    selection = rng.choice(owned)
    w.desktop("Decoy", "viewer " + quote(str(chosen_tool)), action=quote(str(chosen_tool)))
    w.desktop(selection.stem, quote(str(chosen_tool)), folder=w.system[0])
    w.desktop("Terminal", "xdg-terminal-exec -e top", quote(str(chosen_tool)))
    accept = rng.choice([True, False])
    key = rng.choice([selection.stem, selection.name])
    w.check(key, accept=accept, success=accept, prompt=target,
            name=rng.choice(["", "My app", "Fenêtre — 2"]),
            events=[("shell-plugin-remove", target), w.refresh] if accept else [],
            delete=[w.plugins / target, *owned] if accept else [],
            config=saved if accept else None)


if __name__ == "__main__":
    for case in (lifecycle, parsing, boundaries, routes):
        with TemporaryDirectory() as root:
            case(World(root))
    rng = random.Random(20261219)
    for index in range(80):
        with TemporaryDirectory() as root:
            try:
                home = "demo user" if index % 3 == 0 else "demo"
                generated(World(root, custom=rng.choice([True, False]), home_name=home), rng)
            except Exception as error:
                error.add_note(f"Generated world {index} (seed 20261219)")
                raise
    print("Passed launcher regressions and 80 generated worlds")
