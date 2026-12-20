"""Exercise real Bash lookup and real Linux-PAM session environment expansion."""
import ctypes as C
import os
from pathlib import Path
import pwd
import stat
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, main

BOOT = "/app/default/bash/env-bootstrap"
INSTALL = "/app/install/config/ssh-command-path.sh"
UPGRADE = "/app/migrations/1797182527.sh"
LOGIN = pwd.getpwnam("desktop")
DISPATCH = ".local/state/omarchy/agent-accounts/bin"
SHIMS = ".local/share/mise/shims"
LOCAL = ".local/bin"
SYSTEM = ["/usr/local/sbin", "/usr/local/bin", "/usr/bin"]
LEGACY = "PATH DEFAULT=" + ":".join(
    [f"@{{HOME}}/{DISPATCH}", f"@{{HOME}}/{SHIMS}", *SYSTEM, f"@{{HOME}}/{LOCAL}"]
)
UNCHANGED = "# custom comment\nLANG DEFAULT=en_US.UTF-8\nEDITOR DEFAULT=vi\n"
CONV = C.CFUNCTYPE(C.c_int, C.c_int, C.c_void_p, C.c_void_p, C.c_void_p)


@CONV
def decline_conversation(*_):
    return 19


class Conversation(C.Structure):
    _fields_ = [("conv", CONV), ("data", C.c_void_p)]


def pam_path(config_dir, account):
    lib = C.CDLL("libpam.so.0")
    lib.pam_start_confdir.argtypes = [C.c_char_p, C.c_char_p, C.POINTER(Conversation),
                                     C.c_char_p, C.POINTER(C.c_void_p)]
    lib.pam_open_session.argtypes = [C.c_void_p, C.c_int]
    lib.pam_close_session.argtypes = [C.c_void_p, C.c_int]
    lib.pam_getenv.argtypes = [C.c_void_p, C.c_char_p]
    lib.pam_getenv.restype = C.c_char_p
    lib.pam_end.argtypes = [C.c_void_p, C.c_int]
    handle = C.c_void_p()
    conv = Conversation(decline_conversation, None)
    code = lib.pam_start_confdir(b"omarchy-test", account.encode(), C.byref(conv),
                                 os.fsencode(config_dir), C.byref(handle))
    if code:
        raise RuntimeError(f"pam_start_confdir returned {code}")
    try:
        code = lib.pam_open_session(handle, 0)
        if code:
            raise RuntimeError(f"pam_open_session returned {code}")
        value = lib.pam_getenv(handle, b"PATH")
        lib.pam_close_session(handle, 0)
        return value.decode()
    finally:
        lib.pam_end(handle, code)


class CommandOrder(TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.root.chmod(0o755)
        self.home = self.folder("home with spaces")
        self.etc = self.folder("system conf")
        self.security = self.folder("system conf/security")
        self.pam = self.security / "pam_env.conf"
        self.write(self.pam, UNCHANGED)
        self.session = self.root / "pam-config"
        self.session.mkdir()
        # pam_env treats a space as an option separator, even inside some option
        # values. This short path resolves to the same installer output.
        path = self.root / "actual-pam.conf"
        path.symlink_to(self.pam)
        (self.session / "omarchy-test").write_text(
            f"session required pam_env.so conffile={path} readenv=0 user_readenv=0\n"
        )
        self.env = {
            "HOME": str(self.home), "PATH": "/usr/bin", "LC_ALL": "C",
            "OMARCHY_ETC_DIR": str(self.etc), "OMARCHY_PATH": "/old/stale",
            "SSH_AUTH_SOCK": "/already-forwarded.sock",
        }

    def folder(self, name):
        path = self.root / name
        path.mkdir(parents=True, exist_ok=True)
        path.chmod(0o755)
        os.chown(path, LOGIN.pw_uid, LOGIN.pw_gid)
        return path

    def write(self, path, text):
        path.write_text(text)
        path.chmod(0o644)
        os.chown(path, LOGIN.pw_uid, LOGIN.pw_gid)

    def shell(self, command, **overrides):
        return run(
            ["/bin/bash", "--noprofile", "--norc", "-ec", command],
            env=self.env | overrides, check=True, capture_output=True, text=True,
            user=LOGIN.pw_uid, group=LOGIN.pw_gid, extra_groups=[], timeout=3,
        ).stdout

    def test_shell_repairs_stale_parent_order(self):
        inherited = self.folder("inherited tool/bin")
        active = self.folder("checkout/bin")
        tail = self.folder("tail")
        old = self.folder("mise data/command-wrappers/bin")
        self.write(self.etc / "omarchy.conf", f'export OMARCHY_PATH="{active.parent}"\n')
        current = ":".join(map(str, [
            self.home / LOCAL, inherited, self.home / DISPATCH, old,
            "/usr/local/bin", self.home / SHIMS, "/usr/bin", self.home / LOCAL, tail,
        ]))
        expected = ":".join(map(str, [
            self.home / DISPATCH, active, inherited, self.home / SHIMS,
            self.home / LOCAL, "/usr/local/bin", "/usr/bin", tail,
        ]))
        result = self.shell(
            f'. {BOOT}; printf "%s\n" "$PATH" "$SSH_AUTH_SOCK"; . {BOOT}; printf "%s\n" "$PATH"',
            PATH=current, MISE_DATA_DIR=str(old.parents[1]),
        ).splitlines()
        self.assertEqual(result, [expected, "/already-forwarded.sock", expected])

    def test_bash_resolves_actual_commands_by_scope(self):
        # env makes Python's random seed irrelevant to command lookup. Names are
        # different for each fixture, and the system command is a real file.
        tool = "omarchy-fixture-" + self.root.name.replace("-", "")
        system = Path("/usr/local/bin") / tool
        system.write_text("#!/bin/sh\nprintf '%s\\n' system\n")
        system.chmod(0o755)
        self.addCleanup(system.unlink)
        for label, scope in [("local", LOCAL), ("mise", SHIMS), ("dispatch", DISPATCH)]:
            path = self.home / scope / tool
            path.parent.mkdir(parents=True, exist_ok=True)
            for parent in path.parents:
                if parent == self.home:
                    break
                parent.chmod(0o755)
            path.write_text(f"#!/bin/sh\nprintf '%s\\n' {label}\n")
            path.chmod(0o755)
            self.assertEqual(self.shell(f'. {BOOT}; {tool}', PATH="/usr/local/bin:/usr/bin").strip(), label)

    def test_empty_and_non_system_paths(self):
        for inherited in ("", str(self.root / "parent-bin")):
            with self.subTest(path=inherited):
                expected = [str(self.home / DISPATCH)]
                if inherited:
                    expected.append(inherited)
                expected += [str(self.home / SHIMS), str(self.home / LOCAL)]
                result = self.shell(f'. {BOOT}; printf "%s\n" "$PATH" "$OMARCHY_PATH"', PATH=inherited).splitlines()
                self.assertEqual(result, [":".join(expected), "/usr/share/omarchy"])

    def assert_pam_precedence(self):
        for account in ("desktop", "second"):
            home = pwd.getpwnam(account).pw_dir
            expected = [f"{home}/{directory}" for directory in [DISPATCH, SHIMS, LOCAL]] + SYSTEM
            self.assertEqual(pam_path(self.session, account).split(":"), expected)

    def test_fresh_and_migrated_pam_use_per_user_home(self):
        self.shell(f'/bin/bash {INSTALL}')
        self.assert_pam_precedence()
        fresh = self.pam.read_text()
        self.assertTrue(fresh.startswith(UNCHANGED))
        self.shell(f'/bin/bash {INSTALL}; /bin/bash {UPGRADE}')
        self.assertEqual(self.pam.read_text(), fresh)

        before = UNCHANGED + LEGACY + "\n# keep this footer\n"
        self.write(self.pam, before)
        self.shell(f'/bin/bash {UPGRADE}')
        self.assert_pam_precedence()
        after = self.pam.read_text()
        self.assertTrue(after.startswith(UNCHANGED))
        self.assertTrue(after.endswith("# keep this footer\n"))
        self.assertNotIn(LEGACY + "\n", after)
        self.shell(f'/bin/bash {UPGRADE}; /bin/bash {INSTALL}')
        self.assertEqual(self.pam.read_text(), after)

    def test_existing_admin_path_is_untouched(self):
        for prior in (
            "PATH DEFAULT=/opt/admin/bin:/usr/bin",
            LEGACY + ":/site/extra/bin",
            LEGACY.replace("PATH DEFAULT", "PATH\tDEFAULT"),
        ):
            with self.subTest(path=prior):
                exact = UNCHANGED + prior + "\n"
                self.write(self.pam, exact)
                self.shell(f'/bin/bash {INSTALL}; /bin/bash {UPGRADE}')
                self.assertEqual(self.pam.read_text(), exact)


if __name__ == "__main__":
    for artifact in (BOOT, INSTALL, UPGRADE):
        mode = Path(artifact).lstat().st_mode
        if not stat.S_ISREG(mode) or mode & (stat.S_ISUID | stat.S_ISGID):
            raise SystemExit(f"{artifact} must be a regular file")
    main(verbosity=2)
