"""Separate, offline verifier for theme-switch template rollback (PR #21295)."""

import os
import pwd
import shutil
import subprocess
from pathlib import Path

THEME_SET = "/app/omarchy/bin/omarchy-theme-set"
THEME_GLASS = "/app/omarchy/bin/omarchy-theme-set-glass"
OMARCHY_SRC = Path("/app/omarchy")
WORK = Path("/logs/verifier/cases")


def chown_tree(path: Path, uid: int, gid: int) -> None:
    for root, dirs, files in os.walk(path):
        os.chown(root, uid, gid)
        for d in dirs:
            os.lchown(os.path.join(root, d), uid, gid)
        for f in files:
            os.lchown(os.path.join(root, f), uid, gid)


class Case:
    def __init__(self, name: str):
        self.name = name
        self.dir = WORK / name
        if self.dir.exists():
            # Restore permissions before rmtree in case a test chmodded 000
            for root, dirs, files in os.walk(self.dir):
                os.chmod(root, 0o755)
                for f in files:
                    p = os.path.join(root, f)
                    if not os.path.islink(p):
                        os.chmod(p, 0o644)
            shutil.rmtree(self.dir)
        self.home = self.dir / "home"
        self.run_dir = self.dir / "run"
        self.omarchy = self.dir / "omarchy"
        self.state = self.home / ".local/state/omarchy/current"
        self.user_themed = self.home / ".config/omarchy/themed"
        self.snap_cache = self.home / ".cache/omarchy/background-transitions"
        self.log = self.dir / "calls.log"

        self.state.mkdir(parents=True)
        self.user_themed.mkdir(parents=True)
        self.run_dir.mkdir(parents=True)
        shutil.copytree(OMARCHY_SRC / "default", self.omarchy / "default")
        shutil.copytree(OMARCHY_SRC / "themes", self.omarchy / "themes")
        shutil.copytree(self.omarchy / "themes/amber", self.state / "theme")
        (self.state / "theme.name").write_text("amber\n")
        os.symlink(self.state / "theme/backgrounds/1-sky.webp", self.state / "background")
        self.log.write_text("")

    def run(self, cmd: list[str], extra_env: dict | None = None, restore_perms: list[tuple[Path, int]] | None = None) -> subprocess.CompletedProcess:
        demo = pwd.getpwnam("demo")
        chown_tree(self.dir, demo.pw_uid, demo.pw_gid)
        if restore_perms:
            for p, mode in restore_perms:
                os.chmod(p, mode)

        env = {
            "HOME": str(self.home),
            "USER": "demo",
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_STATE_HOME": str(self.home / ".local/state"),
            "XDG_RUNTIME_DIR": str(self.run_dir),
            "OMARCHY_PATH": str(self.omarchy),
            "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/bin:/bin",
            "THEME_TASK_LOG": str(self.log),
            "OMARCHY_THEME_WAIT": "1",
            "LANG": "C.UTF-8",
        }
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            cmd,
            env=env,
            user="demo",
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15.0,
        )

    def calls(self) -> list[str]:
        return [l for l in self.log.read_text().splitlines() if l.strip()]

    def current_theme(self) -> str:
        return (self.state / "theme.name").read_text().strip()


def test_unreadable_user_template_aborts_switch() -> None:
    c = Case("unreadable-user-tpl")
    bad_tpl = c.user_themed / "secret.conf.tpl"
    bad_tpl.write_text("accent={{ accent }}\n")

    res = c.run([THEME_SET, "fjord"], restore_perms=[(bad_tpl, 0o000)])
    try:
        assert res.returncode != 0, f"{c.name}: theme switch succeeded despite unreadable template!"
        assert c.current_theme() == "amber", f"{c.name}: theme.name changed to {c.current_theme()!r}"
        assert "#d79921" in (c.state / "theme/colors.toml").read_text(), f"{c.name}: active colors.toml was replaced!"
        snaps = list(c.snap_cache.glob("*")) if c.snap_cache.exists() else []
        assert snaps == [], f"{c.name}: leaked transition snapshots after abort: {snaps}"
        lines = c.calls()
        assert not any("themeTransition" in l for l in lines), f"{c.name}: started transition after failure: {lines}"
        assert not any(l.startswith("omarchy-restart-terminal") for l in lines), f"{c.name}: ran retints after failure"
        print(f"PASS {c.name}")
    finally:
        os.chmod(bad_tpl, 0o644)


def test_unreadable_template_cancels_prepared_intro_cover() -> None:
    c = Case("unreadable-cancels-intro")
    bad_tpl = c.user_themed / "locked.conf.tpl"
    bad_tpl.write_text("accent={{ accent }}\n")

    res = c.run([THEME_SET, "fjord"], extra_env={"THEME_TASK_INTRO": "1"}, restore_perms=[(bad_tpl, 0o000)])
    try:
        assert res.returncode != 0, f"{c.name}: switch succeeded despite unreadable template!"
        assert c.current_theme() == "amber", f"{c.name}: theme changed to {c.current_theme()!r}"
        lines = c.calls()
        assert any("omarchy-shell shell prepareThemeIntro " in l for l in lines), (
            f"{c.name}: expected prepareThemeIntro in log: {lines}"
        )
        assert any("omarchy-shell shell cancelThemeIntro " in l for l in lines), (
            f"{c.name}: failed switch left intro cover stranded (no cancelThemeIntro): {lines}"
        )
        assert not any("omarchy-shell shell playThemeIntro " in l for l in lines), (
            f"{c.name}: played intro after template failure: {lines}"
        )
        snaps = list(c.snap_cache.glob("*")) if c.snap_cache.exists() else []
        assert snaps == [], f"{c.name}: leaked snapshots on intro abort: {snaps}"
        print(f"PASS {c.name}")
    finally:
        os.chmod(bad_tpl, 0o644)


def test_dangling_user_symlink_ignored_falls_back_to_builtin() -> None:
    c = Case("dangling-user-symlink")
    os.symlink("/nonexistent/stale-user.tpl", c.user_themed / "sample.conf.tpl")

    res = c.run([THEME_SET, "fjord"])
    assert res.returncode == 0, f"{c.name}: dangling user symlink blocked switch: rc={res.returncode} stderr={res.stderr}"
    assert c.current_theme() == "fjord", f"{c.name}: did not switch to fjord"
    rendered = (c.state / "theme/sample.conf").read_text()
    assert "accent=#88c0d0\n" in rendered and "background=#2e3440\n" in rendered, (
        f"{c.name}: did not fall back to built-in sample.conf.tpl: {rendered!r}"
    )
    print(f"PASS {c.name}")


def test_dangling_builtin_template_aborts_switch() -> None:
    c = Case("dangling-builtin-tpl")
    os.symlink("/nonexistent/broken-builtin.tpl", c.omarchy / "default/themed/broken.conf.tpl")

    res = c.run([THEME_SET, "fjord"])
    assert res.returncode != 0, f"{c.name}: missing built-in template did not abort switch!"
    assert c.current_theme() == "amber", f"{c.name}: active theme changed despite missing built-in template"
    print(f"PASS {c.name}")


def test_glass_readonly_live_vs_staged() -> None:
    c = Case("glass-readonly")
    toggle_dir = c.home / ".local/state/omarchy/toggles/hypr"
    toggle_dir.mkdir(parents=True)
    (toggle_dir / "window-glassy.lua").write_text("-- glassy on\n")

    # 1. Live update (0 args) on read-only ~/.config/gtk-4.0/gtk.css must fail and preserve content
    gtk_dir = c.home / ".config/gtk-4.0"
    gtk_dir.mkdir(parents=True)
    gtk_css = gtk_dir / "gtk.css"
    gtk_css.write_text("/* user custom css */\n")
    res_live = c.run([THEME_GLASS], restore_perms=[(gtk_css, 0o444)])
    try:
        assert res_live.returncode != 0, f"{c.name}: live glass succeeded on read-only gtk.css!"
        assert gtk_css.read_text() == "/* user custom css */\n", f"{c.name}: modified read-only gtk.css!"
    finally:
        os.chmod(gtk_css, 0o644)

    # 2. Staged update (with explicit dir arg) atomically replaces a read-only staged ghostty.conf
    staged = c.dir / "staged-theme"
    staged.mkdir()
    ghostty = staged / "ghostty.conf"
    ghostty.write_text("background = #2e3440\n")
    res_staged = c.run([THEME_GLASS, str(staged)], restore_perms=[(ghostty, 0o444)])
    try:
        assert res_staged.returncode == 0, f"{c.name}: staged glass failed on 0444 file: {res_staged.stderr}"
        content = ghostty.read_text()
        assert "omarchy-glass begin" in content and "gtk-custom-css" in content, (
            f"{c.name}: staged glass did not add block: {content!r}"
        )
    finally:
        os.chmod(ghostty, 0o644)
    print(f"PASS {c.name}")


def test_healthy_switch_succeeds() -> None:
    c = Case("healthy-switch")
    res = c.run([THEME_SET, "fjord"])
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert c.current_theme() == "fjord"
    assert "accent=#88c0d0\n" in (c.state / "theme/sample.conf").read_text()
    assert any("omarchy-shell background themeTransition " in l for l in c.calls())
    print(f"PASS {c.name}")


def main() -> None:
    for p in (THEME_SET, THEME_GLASS, "/app/omarchy/bin/omarchy-theme-set-templates"):
        assert Path(p).is_file(), f"Missing {p}"
    if WORK.exists():
        for root, dirs, files in os.walk(WORK):
            os.chmod(root, 0o755)
            for f in files:
                p = os.path.join(root, f)
                if not os.path.islink(p):
                    os.chmod(p, 0o644)
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    test_unreadable_user_template_aborts_switch()
    test_unreadable_template_cancels_prepared_intro_cover()
    test_dangling_user_symlink_ignored_falls_back_to_builtin()
    test_dangling_builtin_template_aborts_switch()
    test_glass_readonly_live_vs_staged()
    test_healthy_switch_succeeds()
    print("all checks passed")


if __name__ == "__main__":
    main()
