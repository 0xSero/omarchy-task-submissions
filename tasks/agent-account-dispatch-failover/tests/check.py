"""Black-box scenarios. Each starts with an empty HOME and controlled PATH."""
import fcntl
import json
import os
from pathlib import Path
import signal
import stat
import subprocess as sp
import tempfile
import time
import unittest

DISPATCH = "omarchy-agent-account-dispatch"
STATE = "omarchy-agent-account-state"
THRESHOLD = "omarchy-agent-account-threshold"
PROVIDERS = ("claude", "codex", "grok")
VARIABLES = ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "GROK_HOME")
WRAPPERS = ".local/state/omarchy/agent-accounts/bin"
LOGIN = ".credentials.json"

# This is a separate vendor program, never part of the starter fixtures.
CLI = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
provider = Path(sys.argv[0]).name
var = {"claude":"CLAUDE_CONFIG_DIR","codex":"CODEX_HOME","grok":"GROK_HOME"}[provider]
home = os.getenv(var)
print(json.dumps({
    "provider": provider, "args": sys.argv[1:], "home": home,
    "pin": os.getenv("OMARCHY_AGENT_" + provider.upper() + "_HOME"),
    "path": os.environ["PATH"].split(":"),
    "login": (Path(home) / ".credentials.json").read_text()
             if provider == "claude" and home and (Path(home) / ".credentials.json").is_file() else None,
}), flush=True)
if sys.argv[1:2] == ["child"]:
    os.execvp("codex", ["codex", *sys.argv[2:]])
sys.exit(int(os.getenv("CLI_STATUS", "0")))
'''


def executable(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def token(name):
    return json.dumps({"claudeAiOauth": {"accessToken": f"synthetic-{name}",
                                         "refreshToken": f"private-{name}"}, "version": 3}) + "\n"


def seed_login(directory, name):
    path = directory / LOGIN
    path.touch(mode=0o600)
    path.write_text(token(name))


class Scenario(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="agents ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "current user"
        self.home.mkdir()
        self.bin = self.home / WRAPPERS
        self.real = self.root / "vendor tools"
        self.accounts = self.home / ".local/state/omarchy/agents/accounts"
        self.default = self.home / ".config/omarchy/defaults/agent"
        self.default.parent.mkdir(parents=True)
        self.normal = [str(self.real), "/app/bin", "/usr/local/bin", "/usr/bin", "/bin"]
        self.env = {"HOME": str(self.home), "PATH": ":".join([str(self.bin), *self.normal]),
                    "LANG": "C.UTF-8"}

    def call(self, *args, status=0, **env):
        with sp.Popen(args, env=self.env | env, cwd=self.home, text=True,
                      stdout=sp.PIPE, stderr=sp.PIPE, start_new_session=True) as proc:
            try:
                out, err = proc.communicate(timeout=4)
            except sp.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate()
                self.fail(f"{args} timed out (recursive dispatch?)")
        if status is None:
            self.assertNotEqual(proc.returncode, 0, args)
            self.assertTrue(err.strip(), args)
        else:
            self.assertEqual(proc.returncode, status, (args, out, err))
        return out, err

    def output(self, *args, **env):
        return self.call(*args, **env)[0].strip()

    def registry(self, provider):
        return self.accounts / provider / "registry.json"

    def snapshot(self):
        return {p: p.read_bytes() for p in self.accounts.rglob("registry.json")}

    def read(self, provider):
        return json.loads(self.registry(provider).read_bytes())

    def seed(self, provider, rows=(("main", 12), ("work", 31)), active="work", auto=False):
        path = self.registry(provider)
        path.parent.mkdir(parents=True, exist_ok=True)
        accounts = []
        for name, usage in rows:
            store = self.root / f"{provider} stores" / f"login {name}"
            if name != "gone":
                store.mkdir(parents=True, exist_ok=True)
                if provider == "claude":
                    seed_login(store, name)
            accounts.append(dict(id=name, usage=usage, home=str(store),
                                 enabled=name != "paused", label=f"Team {name}"))
        if provider == "claude":
            live = self.home / ".claude"
            live.mkdir(exist_ok=True)
            seed_login(live, active + "-live")
        data = dict(active=active, accounts=accounts, auto_switch=auto,
                    threshold=80, extension={"keep": True})
        path.write_text(json.dumps(data))
        return {a["id"]: Path(a["home"]) for a in accounts}

    def install(self, *providers):
        for p in providers:
            executable(self.real / p, CLI)
        self.call(DISPATCH)

    def verify_launch(self, event, provider, home):
        self.assertEqual(event["provider"], provider)
        self.assertEqual(event["home"], str(home))
        self.assertEqual(event["pin"], str(home))
        self.assertEqual(event["path"][0], str(self.bin))
        self.assertEqual([x for x in event["path"] if x in self.normal], self.normal)

    def test_reconcile(self):
        self.install("claude")
        self.assertEqual(set(self.bin.iterdir()), {self.bin / "claude"})
        executable(self.real / "codex", CLI)
        marker = executable(self.bin / "notes", "unrelated")
        self.call(DISPATCH, "codex", "notes")
        self.assertTrue(os.access(self.bin / "codex", os.X_OK))
        (self.real / "claude").unlink()
        self.call(DISPATCH, "codex")
        self.assertTrue((self.bin / "claude").exists())
        self.call(DISPATCH)
        self.assertEqual(set(self.bin.iterdir()), {self.bin / "codex", marker})
        self.assertEqual(marker.read_text(), "unrelated")
        self.verify_launch(json.loads(self.output("codex")), "codex", self.home / ".codex")

    def test_atomic_wrapper_refresh(self):
        executable(self.real / "grok", CLI)
        old = executable(self.bin / "grok", "#!/bin/bash\nexit 39\n")
        with old.open() as reader:
            self.call(DISPATCH, "grok")
            self.assertEqual(reader.read(), "#!/bin/bash\nexit 39\n")
        self.verify_launch(json.loads(self.output("grok")), "grok", self.home / ".grok")

    def test_alias_and_foreign_home(self):
        selected = self.seed("codex")["work"]
        self.install("codex")
        link = self.root / "short cut"
        link.symlink_to(self.bin)
        foreign = self.root / "other" / WRAPPERS
        trap = executable(foreign / "codex", "#!/bin/bash\nexit 68\n")
        lookalike = self.root / "omarchy/agent-accounts/bin-tools"
        executable(lookalike / "codex", CLI)
        (self.real / "codex").write_text("#!/bin/bash\nexit 47\n")
        for entry in (str(link), str(foreign), str(foreign) + "/", str(self.bin) + "/."):
            with self.subTest(entry=entry):
                path = ":".join([str(self.bin), entry, str(lookalike), *self.normal])
                self.verify_launch(json.loads(self.output("codex", PATH=path)), "codex", selected)
        (self.real / "codex").unlink()
        self.call(DISPATCH, PATH=":".join([str(link), str(foreign), *self.normal]))
        self.assertFalse((self.bin / "codex").exists())
        self.assertTrue(trap.exists())

    def test_nested_and_overrides(self):
        self.seed("claude")
        codex = self.seed("codex")["work"]
        self.install("claude", "codex")
        before = self.snapshot()
        args = ["a b", "", "*", "--usage", "$(exit 8)"]
        custom = str(self.root / "manual config")
        for env in ({}, {"CLAUDE_CONFIG_DIR": custom}, {"CODEX_HOME": custom},
                    {"CLAUDE_CONFIG_DIR": custom, "CODEX_HOME": custom + " 2"}):
            with self.subTest(env=env):
                output = self.output("claude", "child", *args, CLI_STATUS="23", status=23, **env)
                parent, child = map(json.loads, output.splitlines())
                self.verify_launch(parent, "claude", env.get("CLAUDE_CONFIG_DIR", self.home / ".claude"))
                if "CLAUDE_CONFIG_DIR" not in env:
                    self.assertEqual(parent["login"], token("work-live"))
                self.verify_launch(child, "codex", env.get("CODEX_HOME", codex))
                self.assertEqual(parent["args"], ["child", *args])
                self.assertEqual(child["args"], args)
                self.assertEqual(self.snapshot(), before)

    def test_preference_to_nested_launch(self):
        self.install("claude", "codex")
        self.seed("claude", active="main")
        stores = self.seed("codex", [("main", 22), ("work", 57), ("lab", 60)],
                           active="work", auto=True)
        self.default.write_text("codex\n")
        self.call(THRESHOLD, "60")
        self.call(STATE, "usage", "codex", "work", "60")
        self.assertEqual(self.read("codex")["active"], "main")
        self.assertEqual(self.read("claude")["threshold"], 80)
        # Simulate an editor invoking an absolute wrapper with no wrappers on PATH.
        result = self.output(str(self.bin / "claude"), "child", PATH=":".join(self.normal))
        parent, child = map(json.loads, result.splitlines())
        self.verify_launch(parent, "claude", self.home / ".claude")
        self.verify_launch(child, "codex", stores["main"])

    def test_non_executable_is_not_a_cli(self):
        self.install("grok")
        (self.real / "grok").chmod(0o644)
        self.call(DISPATCH, "grok")
        self.assertFalse((self.bin / "grok").exists())
        (self.real / "grok").unlink()
        (self.real / "grok").mkdir()
        self.call(DISPATCH)
        self.assertFalse((self.bin / "grok").exists())

    def test_stale(self):
        self.install(*PROVIDERS)
        foreign = self.root / "previous" / WRAPPERS
        other = executable(foreign / "grok", "#!/bin/bash\nexit 63\n")
        (self.real / "grok").unlink()
        before = {p: p.read_bytes() for p in self.bin.iterdir() if p.name != "grok"}
        path = f"{self.env['PATH']}:{foreign}"
        self.assertEqual(self.call("grok", PATH=path, status=127), ("", "grok: command not found\n"))
        self.assertEqual(before, {p: p.read_bytes() for p in self.bin.iterdir()})
        self.assertTrue(other.is_file())
        self.verify_launch(json.loads(self.output("codex")), "codex", self.home / ".codex")

    def test_threshold(self):
        for p in PROVIDERS:
            self.seed(p)
        self.default.write_text("grok\n")
        self.assertEqual(self.output(THRESHOLD), "80")
        self.assertEqual(self.output(THRESHOLD, "85"), "85")
        self.assertEqual(self.output(THRESHOLD, "codex", "1"), "1")
        self.assertEqual(self.output(THRESHOLD, "claude", "100"), "100")
        self.assertEqual([self.read(p)["threshold"] for p in PROVIDERS], [100, 1, 85])
        self.assertEqual(self.output(THRESHOLD, "grok"), "85")
        self.default.write_text("opencode\n")
        self.assertEqual(self.output(THRESHOLD, "claude", "8"), "8")

    def test_invalid_thresholds(self):
        self.seed("codex")
        before = self.snapshot()
        for default in ("", "opencode"):
            self.default.write_text(default + "\n")
            for args in ((), ("64",)):
                self.call(THRESHOLD, *args, status=None)
                self.assertEqual(self.snapshot(), before)
        self.default.write_text("codex\n")
        for value in ("0", "101", "-1", "abc", "5.5", "1+2", ""):
            for prefix in ((), ("claude",), ("codex",)):
                with self.subTest(value=value, prefix=prefix):
                    self.call(THRESHOLD, *prefix, value, status=None)
                    self.assertEqual(self.snapshot(), before)
        self.call(THRESHOLD, "local", "72", status=None)
        self.assertEqual(self.snapshot(), before)

    def test_usage_policy(self):
        excluded = [("paused", 1), ("gone", 2), ("next", 3), ("primary", 4),
                    ("add", 5), ("claude", 6), ("codex", 7), ("grok", 8),
                    ("limit", 80), ("full", 95)]
        for auto, alternatives, expected in (
            (False, [("work", 10)], "work"),
            (True, excluded + [("late", 55), ("zeta", 23), ("alpha", 23)], "zeta"),
            (True, excluded, None),
            (True, [], None),
        ):
            with self.subTest(auto=auto, expected=expected, count=len(alternatives)):
                self.seed("codex", [("main", 0), *alternatives], active="main", auto=auto)
                before = self.snapshot()
                self.assertEqual(json.loads(self.output(STATE, "select", "codex")), expected)
                self.assertEqual(self.snapshot(), before)
                data = self.read("codex")
                for level in (79, 80, 99):
                    alert = data["active"] == "main" and level >= 80
                    data["accounts"][0]["usage"] = level
                    if alert and expected and auto:
                        data["active"] = expected
                    result = self.output(STATE, "usage", "codex", "main", str(level))
                    self.assertEqual(json.loads(result), dict(notify=alert, active=data["active"],
                                                              candidate=expected if alert else None))
                    self.assertEqual(self.read("codex"), data)

    def test_unseated_homes(self):
        self.install("grok", "codex")
        for p, var in zip(PROVIDERS[1:], VARIABLES[1:]):
            with self.subTest(provider=p):
                homes = self.seed(p, auto=True)
                for name, directory in homes.items():
                    (directory / "auth.json").write_text(token(name))
                override = str(self.root / "custom home")
                before = self.snapshot()
                self.verify_launch(json.loads(self.output(p, **{var: override})), p, override)
                self.assertEqual(self.snapshot(), before)
                self.verify_launch(json.loads(self.output(p)), p, homes["work"])
                self.call(STATE, "usage", p, "work", "81")
                self.verify_launch(json.loads(self.output(p)), p, homes["main"])
                self.call(STATE, "use", p, "work")
                self.verify_launch(json.loads(self.output(p)), p, homes["work"])
                for name, directory in homes.items():
                    self.assertEqual((directory / "auth.json").read_text(), token(name))

    def test_claude_seating(self):
        homes = self.seed("claude", active="main", auto=True)
        self.install("claude")
        live = self.home / ".claude"
        shared = self.root / "settings.json"
        shared.write_text('{"theme":"dark"}')
        (live / "settings.json").symlink_to(shared)
        (live / "skills").mkdir()
        (live / "skills/custom").write_text("keep")
        (live / "hooks").mkdir()
        (live / "hooks/start").write_text("hook")
        for directory in homes.values():
            (directory / "settings.json").symlink_to(live / "settings.json")
        data = self.read("claude")

        def check(active, credential):
            raw = self.registry("claude").read_text()
            self.assertNotIn("synthetic-", raw)
            self.assertNotIn("private-", raw)
            self.assertEqual(json.loads(raw), data)
            self.assertEqual(data["active"], active)
            self.assertEqual((live / LOGIN).read_text(), token(credential))
            for directory in (live, *homes.values()):
                path = directory / LOGIN
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, path)
            self.assertEqual((live / "settings.json").readlink(), shared)
            self.assertEqual(shared.read_text(), '{"theme":"dark"}')
            self.assertEqual((live / "skills/custom").read_text(), "keep")
            self.assertEqual((live / "hooks/start").read_text(), "hook")
            for directory in homes.values():
                self.assertEqual((directory / "settings.json").readlink(), live / "settings.json")
            event = json.loads(self.output("claude"))
            self.verify_launch(event, "claude", live)
            self.assertEqual(event["login"], token(credential))

        self.call(STATE, "use", "claude", "main")
        check("main", "main-live")
        # Re-selecting main may have synced its parked copy with the live login.
        parked_before = (homes["main"] / LOGIN).read_text()
        with (live / LOGIN).open() as seated, (homes["main"] / LOGIN).open() as parked:
            self.call(STATE, "use", "claude", "work")
            self.assertEqual((homes["main"] / LOGIN).read_text(), token("main-live"))
            self.assertEqual(seated.read(), token("main-live"))
            self.assertEqual(parked.read(), parked_before)
        data["active"] = "work"
        check("work", "work")
        (live / LOGIN).write_text(token("work-refreshed"))
        self.call(STATE, "use", "claude", "main")
        data["active"] = "main"
        check("main", "main-live")
        self.assertEqual((homes["work"] / LOGIN).read_text(), token("work-refreshed"))
        (live / LOGIN).write_text(token("main-refreshed"))
        self.call(STATE, "usage", "claude", "main", "80")
        self.assertEqual((homes["main"] / LOGIN).read_text(), token("main-refreshed"))
        data["active"] = "work"
        data["accounts"][0]["usage"] = 80
        check("work", "work-refreshed")

    def test_claude_alert_and_missing_login(self):
        homes = self.seed("claude", active="main")
        live = self.home / ".claude" / LOGIN
        self.call(STATE, "usage", "claude", "main", "100")
        self.assertEqual(live.read_text(), token("main-live"))
        self.assertEqual(self.read("claude")["active"], "main")
        (homes["work"] / LOGIN).unlink()
        before = self.snapshot()
        self.call(STATE, "use", "claude", "work", status=None)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(live.read_text(), token("main-live"))

    def test_parallel_updates(self):
        # Hold the collector lock across startup. Commit an extra field while
        # holding it to detect workers that read before waiting for the lock.
        rows = [("main", 0)] + [(f"desk-{i}", 0) for i in range(1, 16)]
        self.seed("grok", rows, active="main")
        path = self.registry("grok")
        original = self.read("grok")
        original["extension"]["padding"] = "x" * 65536
        path.write_text(json.dumps(original))
        commands = [[THRESHOLD, "grok", "67"]] + [
            [STATE, "usage", "grok", name, str(4 * i)] for i, (name, _) in enumerate(rows[1:], 1)
        ]
        jobs = []
        try:
            with (path.parent / ".lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                for cmd in commands:
                    jobs.append(sp.Popen(cmd, cwd=self.home, env=self.env, stdout=sp.PIPE,
                                         stderr=sp.PIPE, text=True, start_new_session=True))
                with self.assertRaises(sp.TimeoutExpired, msg="writer ignored collector lock"):
                    jobs[0].wait(timeout=0.5)
                self.assertTrue(all(job.poll() is None for job in jobs))
                self.assertEqual(self.read("grok"), original)
                original["extension"]["generation"] = 9
                tmp = path.with_suffix(".pending")
                tmp.write_text(json.dumps(original))
                tmp.replace(path)
                with path.open() as snapshot:
                    fcntl.flock(lock, fcntl.LOCK_UN)
                    deadline = time.monotonic() + 15
                    while any(job.poll() is None for job in jobs):
                        self.assertLess(time.monotonic(), deadline, "writers deadlocked")
                        self.assertEqual(self.read("grok")["extension"]["generation"], 9)
                        time.sleep(0.001)
                    self.assertEqual(json.load(snapshot), original, "in-place registry update")
            for job in jobs:
                out, err = job.communicate()
                self.assertEqual(job.returncode, 0, (job.args, out, err))
            original["threshold"] = 67
            for i, row in enumerate(original["accounts"]):
                row["usage"] = 4 * i
            actual = self.read("grok")
            self.assertEqual(actual["accounts"], original["accounts"])
            self.assertEqual(actual, original)
        finally:
            for job in jobs:
                if job.poll() is None:
                    os.killpg(job.pid, signal.SIGKILL)
                job.communicate()


if __name__ == "__main__":
    unittest.main(verbosity=2)
