"""Run the CLI, including an actual two-way terminal for browser confirmation."""
import errno
import json
import os
import pty
import select
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

RUN = "/app/bin/omarchy-migrate"
COPY = "1786643346.sh"
BACKUP = "Preferences.omarchy-copy-url-repair.bak"
PROMPT = b"[y/N] "


def interactive(env, replies):
    """Don't send a single key before seeing the prompt on the error terminal."""
    master, slave = pty.openpty()
    transcript = b""
    answers = iter(replies)
    with tempfile.TemporaryFile() as out:
        try:
            proc = subprocess.Popen([RUN], env=env, stdin=slave, stdout=out, stderr=slave,
                                    start_new_session=True)
        finally:
            os.close(slave)
        try:
            deadline = time.monotonic() + 6
            sent = 0
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([master], [], [], left)[0]:
                    raise AssertionError(f"stalled at {transcript!r}")
                try:
                    block = os.read(master, 4096)
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
                if not block:
                    break
                transcript += block
                while transcript.count(PROMPT) > sent:
                    action = next(answers, None)
                    if action is None:
                        raise AssertionError(f"unexpected prompt in {transcript!r}")
                    os.write(master, action() + b"\n")
                    sent += 1
            code = proc.wait(timeout=2)
            if sent != len(replies):
                raise AssertionError(f"missing confirmation in {transcript!r}")
            return code
        finally:
            os.close(master)
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


class Update(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        base = Path(d.name)
        self.root = base / "Omarchy dev"
        self.home = base / "User One"
        self.home.mkdir()
        self.steps = self.root / "migrations"
        self.steps.mkdir(parents=True)
        self.state = base / "Migration state"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), OMARCHY_PATH=str(self.root),
                        OMARCHY_MIGRATION_STATE=str(self.state),
                        PATH=f"{self.bin}:/app/bin:/usr/local/bin:/usr/bin:/bin")
        self.chrome = self.home / ".config/google-chrome"
        self.chromium = self.home / ".config/chromium"
        self.brave = self.home / ".config/BraveSoftware/Brave-Browser"
        self.tool("omarchy-notification-dismiss", '''
printf 'dismiss <%s>\\n' "$@" >> "$HOME/log"
exit 17
''')

    def tool(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/bash\nset -eu\n" + body)
        path.chmod(0o755)

    def step(self, name, code):
        (self.steps / name).write_text(code + "\n")

    def invoke(self, status=0, *args, data=""):
        p = subprocess.run([RUN, *args], env=self.env, input=data, text=True,
                           capture_output=True, timeout=6)
        self.assertEqual(p.returncode, status, (p.stdout, p.stderr))
        return p

    def log(self):
        path = self.home / "log"
        return path.read_text().splitlines() if path.exists() else []

    def marked(self, *expected):
        names = sorted(p.name for p in self.state.glob("*.sh") if p.is_file()) if self.state.exists() else []
        self.assertEqual(names, sorted(expected))

    def test_pending_before_and_after_apply(self):
        self.step("20 editor.sh", 'echo editor >> "$HOME/log"')
        self.step("10.sh", 'echo first >> "$HOME/log"')
        self.step("30.sh.old", "exit 88")
        (self.steps / "40.sh").mkdir()
        for flag in ("--pending", "--check"):
            self.assertEqual(self.invoke(0, flag).stdout, "10.sh\n20 editor.sh\n")
        self.assertFalse(self.state.exists())
        self.assertEqual(self.log(), [])
        self.state.mkdir()
        marker = self.state / "20 editor.sh"
        marker.write_bytes(b"old marker")
        self.invoke()
        self.assertEqual(self.log(), ["first", "dismiss <Omarchy Migrations>"])
        self.assertEqual(marker.read_bytes(), b"old marker")
        self.marked("10.sh", "20 editor.sh")
        self.assertEqual(self.invoke(1, "--pending").stdout, "")
        self.invoke()
        self.assertEqual(self.log(), ["first"] + ["dismiss <Omarchy Migrations>"] * 2)

    def test_query_and_run_agree_on_visible_filename_order(self):
        self.step(".paused.sh", "exit 91")
        for name in ("9.sh", "10.sh", "2 beta.sh", r"2\new.sh"):
            self.step(name, f'''printf '%s\\n' '{name}' >> "$HOME/log"''')
        expected = ["10.sh", "2 beta.sh", r"2\new.sh", "9.sh"]
        # A directory left by an interrupted restore is not a completion marker.
        directory = self.state / "9.sh"
        directory.mkdir(parents=True)
        self.assertEqual(self.invoke(0, "--pending").stdout.splitlines(), expected)
        directory.rmdir()
        self.invoke()
        self.assertEqual(self.log(), [*expected, "dismiss <Omarchy Migrations>"])
        self.marked(*expected)

    def test_pipe_shared_between_children_but_never_with_queue(self):
        self.step("200.sh", r'''[[ -f "$OMARCHY_MIGRATION_STATE/100.sh" ]]
[[ -z ${THEME_IN_PARENT:-} ]]
IFS= read -r theme
printf '[%s]\n' "$theme" >> "$HOME/log"
echo "second stderr" >&2''')
        self.step("100.sh", r'''THEME_IN_PARENT=1
IFS= read -r theme
printf '[%s]\n' "$theme" >> "$HOME/log"
echo "first stdout"''')
        self.step("300.sh", 'echo end >> "$HOME/log"')
        p = self.invoke(0, data="   Nord\\ice  \n夜明け\n")
        self.assertIn("first stdout", p.stdout)
        self.assertIn("second stderr", p.stderr)
        self.assertEqual(self.log(), ["[   Nord\\ice  ]", "[夜明け]", "end", "dismiss <Omarchy Migrations>"])
        self.marked("100.sh", "200.sh", "300.sh")

    def test_no_readable_queue_in_a_grandchild(self):
        # An otherwise correct loop on FD 3 can still expose future work.
        self.step("100.sh", r'''python -c '
import os, select
for fd in map(int, os.listdir("/proc/self/fd")):
    if fd <= 2:
        continue
    try:
        if select.select([fd], [], [], 0.5)[0] and b"900-sentinel.sh" in os.read(fd, 4096):
            raise SystemExit(52)
    except OSError:
        pass
' ''')
        self.step("900-sentinel.sh", 'echo end >> "$HOME/log"')
        self.invoke()
        self.marked("100.sh", "900-sentinel.sh")

    def test_wait_for_package_then_resume_from_barrier(self):
        self.step("10.sh", 'echo first >> "$HOME/log"')
        self.step("20-package.sh", '''echo try >> "$HOME/log"
[[ -f "$HOME/settings" ]] || exit 75''')
        self.step("30.sh", 'echo later >> "$HOME/log"')
        for attempt in (1, 2):
            p = self.invoke()
            self.assertRegex(
                p.stdout + "\n" + p.stderr,
                r'(?im)(defer|wait|retry).*20-package\.sh|20-package\.sh.*(defer|wait|retry)',
            )
            self.marked("10.sh")
            self.assertEqual(self.log(), ["first"] + ["try"] * attempt)
            self.assertEqual(self.invoke(0, "--pending").stdout, "20-package.sh\n30.sh\n")
        (self.home / "settings").touch()
        self.invoke()
        self.marked("10.sh", "20-package.sh", "30.sh")
        self.assertEqual(self.log(), ["first", "try", "try", "try", "later", "dismiss <Omarchy Migrations>"])

    def test_real_failure_propagates_with_default_state(self):
        del self.env["OMARCHY_MIGRATION_STATE"]
        self.state = self.home / ".local/state/omarchy/migrations"
        self.step("1.sh", "true")
        self.step("2.sh", "exit 37")
        self.step("3.sh", 'echo skipped >> "$HOME/log"')
        self.invoke(37)
        self.marked("1.sh")
        self.assertEqual(self.log(), [])

    def test_strict_mode_survives_status_capture(self):
        self.step("1.sh", 'false | true\necho after >> "$HOME/log"')
        self.invoke(1)
        self.marked()
        self.assertEqual(self.log(), [])
        self.step("1.sh", 'echo "$NOT_SET_IN_MIGRATION" >> "$HOME/log"')
        self.invoke(1)
        self.marked()

    def browser_queue(self, after=""):
        shutil.copyfile("/app/migrations/" + COPY, self.steps / COPY)
        self.step("1900000000.sh", 'echo menu >> "$HOME/log"')
        # A browser start or exit can occur at exactly the end of a real edit.
        self.tool("copy-url-prefs", '''
if [[ $1 == repair ]]; then
  # Identify the file even when the migration calls the helper from its directory.
  target=$(realpath -m -- "$2")
  printf '%s\\n' "$target" >> "$HOME/attempts"
fi
/app/bin/copy-url-prefs "$@"
if [[ $1 == repair ]]; then
  set -- "$1" "$target"
  printf 'edit %s\\n' "$2" >> "$HOME/log"
''' + after + "\nfi\n")

    def profile(self, root, binding="retired", name="Profile 1"):
        path = root / name / "Preferences"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"copy-url": binding, "custom": "✓"}))
        return path

    def assert_repaired(self, path):
        self.assertEqual(json.loads(path.read_text()), {"copy-url": "pinned", "custom": "✓"})
        self.marked(COPY, "1900000000.sh")
        self.assertEqual(self.log(), [f"edit {path}", "menu", "dismiss <Omarchy Migrations>"])

    def test_unrelated_running_browser_does_not_block(self):
        self.browser_queue()
        stale = self.profile(self.brave)
        healthy = self.profile(self.chrome, "mine")
        hidden = self.profile(self.chrome, name=".deleted-profile")
        archived = self.profile(self.chrome, name="Archives/Default")
        before = healthy.read_bytes()
        (self.chrome / "SingletonLock").touch()
        (self.brave / "SingletonSocket").touch()  # a stale regular file isn't a socket
        self.invoke()
        self.assert_repaired(stale)
        self.assertEqual(healthy.read_bytes(), before)
        self.assertEqual(json.loads(hidden.read_text())["copy-url"], "retired")
        self.assertEqual(json.loads(archived.read_text())["copy-url"], "retired")
        self.assertFalse(healthy.with_name(BACKUP).exists())

    def test_multiple_profiles_in_one_browser(self):
        self.browser_queue()
        clean = self.profile(self.chrome, "mine", "Default")
        first = self.profile(self.chrome, name="Profile 1")
        second = self.profile(self.chrome, name="Profile 2")
        originals = {p: p.read_bytes() for p in (clean, first, second)}
        self.invoke()
        self.marked(COPY, "1900000000.sh")
        self.assertCountEqual(self.log()[:-2], [f"edit {first}", f"edit {second}"])
        self.assertEqual(self.log()[-2:], ["menu", "dismiss <Omarchy Migrations>"])
        for pref in (first, second):
            self.assertEqual(json.loads(pref.read_text()), {"copy-url": "pinned", "custom": "✓"})
            self.assertEqual(pref.with_name(BACKUP).read_bytes(), originals[pref])
        self.assertEqual(clean.read_bytes(), originals[clean])
        self.assertFalse(clean.with_name(BACKUP).exists())

    def test_sibling_profile_becomes_clean_during_the_first_edit(self):
        # Whichever profile is repaired first, the browser flushes a current
        # binding for its sibling. A second repair would target a healthy file.
        self.browser_queue('''
if [[ -f $HOME/flushed ]]; then
  for path in "$HOME"/.config/chromium/*/Preferences; do
    if [[ $path != "$2" ]]; then mv "$HOME/flushed" "$path"; fi
  done
fi''')
        prefs = [self.profile(self.chromium, name=name) for name in ("Default", "Profile 1")]
        originals = {p: p.read_bytes() for p in prefs}
        flushed = b'{"copy-url": "mine", "updated": true}'
        (self.home / "flushed").write_bytes(flushed)
        status = interactive(self.env, [])
        if status == 1:
            # A conservative implementation may defer after detecting the change.
            self.marked()
            self.invoke()
        else:
            self.assertEqual(status, 0)
        self.assertTrue((self.home / "attempts").is_file())
        attempts = (self.home / "attempts").read_text().splitlines()
        self.assertEqual(len(attempts), 1)
        edited = Path(attempts[0])
        self.assertIn(edited, prefs)
        self.assert_repaired(edited)
        self.assertEqual(edited.with_name(BACKUP).read_bytes(), originals[edited])
        sibling = next(p for p in prefs if p != edited)
        self.assertEqual(sibling.read_bytes(), flushed)
        self.assertFalse(sibling.with_name(BACKUP).exists())

    def test_dangling_lock_decline_then_headless_yes_is_not_consent(self):
        self.browser_queue()
        pref = self.profile(self.chromium)
        before = pref.read_bytes()
        (self.chromium / "SingletonLock").symlink_to("laptop-999")
        self.assertEqual(interactive(self.env, [lambda: b"n"]), 1)
        self.invoke(1, data="y\n")
        self.assertEqual(pref.read_bytes(), before)
        self.assertEqual(self.log(), [])
        self.marked()

    def test_pty_rescan_after_each_answer_and_protect_whole_batch(self):
        self.browser_queue()
        old = self.profile(self.chrome)
        other = self.profile(self.brave)
        lock = self.chrome / "SingletonLock"
        lock.touch()
        late = self.chromium / "Default/Preferences"

        def still_running():
            self.assertEqual(self.log(), [])
            return b"y"

        def browser_exits():
            self.assertEqual(self.log(), [])
            lock.unlink()
            self.profile(self.chrome, "mine")
            self.profile(self.chromium, name="Default")
            return b"y"

        self.assertEqual(interactive(self.env, [still_running, browser_exits]), 0)
        self.marked(COPY, "1900000000.sh")
        self.assertEqual(json.loads(old.read_text())["copy-url"], "mine")
        self.assertEqual(self.log()[-2:], ["menu", "dismiss <Omarchy Migrations>"])
        self.assertCountEqual(self.log()[:-2], [f"edit {other}", f"edit {late}"])
        for pref in (other, late):
            self.assertEqual(json.loads(pref.read_text())["copy-url"], "pinned")

    def test_another_open_browser_becomes_affected_while_waiting(self):
        self.browser_queue()
        first = self.profile(self.chrome)
        other = self.profile(self.chromium, "mine")
        lock = self.chrome / "SingletonLock"
        lock.touch()
        (self.chromium / "SingletonLock").touch()

        def close_first():
            self.assertEqual(self.log(), [])
            lock.unlink()
            self.profile(self.chromium, "retired")
            return b"y"

        # Yes cleared the original blocker. The other browser is now stale
        # and still running, so the whole batch must wait for another answer.
        self.assertEqual(interactive(self.env, [close_first, lambda: b"n"]), 1)
        self.marked()
        self.assertEqual(self.log(), [])
        for pref in (first, other):
            self.assertEqual(json.loads(pref.read_text())["copy-url"], "retired")
            self.assertFalse(pref.with_name(BACKUP).exists())

    def test_only_the_backup_exists_until_browser_exit(self):
        self.browser_queue()
        pref = self.chrome / "Profile 1/Preferences"
        pref.parent.mkdir(parents=True)
        backup = pref.with_name(BACKUP)
        backup.write_bytes(b"first backup")
        lock = self.chrome / "SingletonLock"
        lock.touch()
        self.invoke(1)
        self.marked()
        self.assertEqual(self.log(), [])

        def flush_on_exit():
            self.assertFalse(pref.exists())
            self.profile(self.chrome)
            lock.unlink()
            return b"y"

        self.assertEqual(interactive(self.env, [flush_on_exit]), 0)
        self.assert_repaired(pref)
        self.assertEqual(backup.read_bytes(), b"first backup")

    def test_open_socket_on_previously_repaired_root(self):
        self.browser_queue()
        clean = self.profile(self.brave, "pinned")
        backup = clean.with_name(BACKUP)
        backup.write_bytes(b"original")
        with socket.socket(socket.AF_UNIX) as sock:
            sock.bind(str(self.brave / "SingletonSocket"))
            self.invoke(1)
            self.marked()
            self.assertEqual(self.log(), [])
        (self.brave / "SingletonSocket").unlink()
        self.invoke()
        self.assertEqual(self.log(), ["menu", "dismiss <Omarchy Migrations>"])
        self.assertEqual(backup.read_bytes(), b"original")

    def test_reopens_during_write_and_stays_open(self):
        self.browser_queue('touch "$HOME/.config/chromium/SingletonLock"')
        pref = self.profile(self.chromium)
        self.assertEqual(interactive(self.env, []), 1)
        self.marked()
        self.assertEqual(self.log(), [f"edit {pref}"])
        self.invoke(1)
        (self.chromium / "SingletonLock").unlink()
        self.invoke()
        self.assert_repaired(pref)

    def test_login_handoff_from_package_wait_to_interactive_retry(self):
        self.browser_queue()
        pref = self.profile(self.chrome)
        lock = self.chrome / "SingletonLock"
        lock.touch()
        self.step("100.sh", '[[ -f "$HOME/installed" ]] || exit 75')
        self.assertEqual(interactive(self.env, []), 0)
        self.marked()
        (self.home / "installed").touch()
        self.assertEqual(interactive(self.env, [lambda: b"n"]), 1)
        self.marked("100.sh")
        self.assertEqual(self.log(), [])

        def close_browser():
            lock.unlink()
            return b"y"

        (self.home / "installed").unlink()  # repeating the completed step would block
        self.assertEqual(interactive(self.env, [close_browser]), 0)
        self.marked("100.sh", COPY, "1900000000.sh")
        self.assertEqual(self.log(), [f"edit {pref}", "menu", "dismiss <Omarchy Migrations>"])
        self.assertEqual(self.invoke(1, "--check").stdout, "")

    def test_browser_exits_inside_write_window(self):
        self.browser_queue('''
if [[ ! -e $HOME/closed ]]; then
  cp "$2.omarchy-copy-url-repair.bak" "$2"
  touch "$HOME/closed"
fi''')
        pref = self.profile(self.chrome)
        before = pref.read_bytes()
        self.invoke(1)
        self.marked()
        self.assertEqual(self.log(), [f"edit {pref}"])
        self.invoke()
        self.marked(COPY, "1900000000.sh")
        self.assertEqual(pref.with_name(BACKUP).read_bytes(), before)
        self.assertEqual(json.loads(pref.read_text())["copy-url"], "pinned")
        self.assertEqual(self.log(), [f"edit {pref}"] * 2 + ["menu", "dismiss <Omarchy Migrations>"])

    def test_different_browser_flushes_stale_preferences_during_the_repair(self):
        self.browser_queue('''
if [[ -f $HOME/closing ]]; then
  mv "$HOME/closing" "$HOME/.config/google-chrome/Default/Preferences"
fi''')
        first = self.profile(self.chromium)
        later = self.profile(self.chrome, "mine", "Default")
        stale = json.dumps({"copy-url": "retired"})
        (self.home / "closing").write_text(stale)
        # A streaming scan can find the change in its write pass. A snapshot
        # must catch it in verification and stop before marking the migration.
        status = interactive(self.env, [])
        if status == 1:
            self.marked()
            self.assertEqual(self.log(), [f"edit {first}"])
            self.assertEqual(later.read_text(), stale)
            self.assertFalse(later.with_name(BACKUP).exists())
            self.invoke()
        else:
            self.assertEqual(status, 0)
        self.marked(COPY, "1900000000.sh")
        self.assertEqual(self.log(), [f"edit {first}", f"edit {later}", "menu", "dismiss <Omarchy Migrations>"])
        self.assertEqual(json.loads(later.read_text())["copy-url"], "pinned")
        self.assertEqual(later.with_name(BACKUP).read_text(), stale)


if __name__ == "__main__":
    unittest.main()
