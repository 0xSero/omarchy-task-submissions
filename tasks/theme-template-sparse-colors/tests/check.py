"""Separate, offline verifier for omarchy-theme-set-templates (PR #19467)."""

import random
import shutil
import subprocess
from pathlib import Path

SCRIPT = "/app/omarchy/bin/omarchy-theme-set-templates"
WORK = Path("/logs/verifier/cases")


def run_render(name: str, colors_toml: str, templates: dict[str, str]) -> tuple[subprocess.CompletedProcess, Path]:
    cdir = WORK / name
    if cdir.exists():
        shutil.rmtree(cdir)
    home = cdir / "home"
    next_theme = home / ".local/state/omarchy/current/next-theme"
    themed = home / ".config/omarchy/themed"
    next_theme.mkdir(parents=True)
    themed.mkdir(parents=True)
    (next_theme / "colors.toml").write_text(colors_toml)
    for fname, content in templates.items():
        (themed / fname).write_text(content)

    env = {
        "HOME": str(home),
        "XDG_STATE_HOME": str(home / ".local/state"),
        "OMARCHY_PATH": "/app/omarchy",
        "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
    }
    res = subprocess.run(
        [SCRIPT], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15.0
    )
    return res, next_theme


def test_explicit_empty_keys_use_fallbacks() -> None:
    colors = (
        'background = "#111111"\n'
        'foreground = "#eeeeee"\n'
        'accent = ""\n'
        'blue = "#336699"\n'
        'hyprland_active_border = ""\n'
    )
    tpl = (
        "hypr={{ hypr_gradient hyprland_active_border blue }}\n"
        "shell={{ shell_gradient hyprland_active_border blue }}\n"
        "start={{ gradient_start hyprland_active_border blue }}\n"
        "literal={{ gradient_start hyprland_active_border 0xff112233 }}\n"
    )
    res, out_dir = run_render("empty-fallbacks", colors, {"empty.txt.tpl": tpl})
    assert res.returncode == 0, f"empty-fallbacks rc={res.returncode} stderr={res.stderr!r}"
    assert res.stderr.strip() == "", f"unexpected stderr: {res.stderr!r}"
    expected = 'hypr="#336699"\nshell=#336699\nstart=#336699\nliteral=#112233\n'
    actual = (out_dir / "empty.txt").read_text()
    assert actual == expected, f"empty-fallbacks mismatch:\nexpected:\n{expected!r}\nactual:\n{actual!r}"
    print("PASS empty-fallbacks")


def test_sparse_theme_no_accent_and_empty_alias() -> None:
    colors = 'background = "#111111"\nforeground = "#eeeeee"\n'
    tpl = (
        "alias={{ gradient_start missing_border accent }}\n"
        "bg={{ background }}\n"
        "fg={{ foreground }}\n"
    )
    res, out_dir = run_render("sparse-no-accent", colors, {"sparse.txt.tpl": tpl})
    assert res.returncode == 0, f"sparse-no-accent rc={res.returncode} stderr={res.stderr!r}"
    assert res.stderr.strip() == "", f"unexpected stderr (bad array subscript?): {res.stderr!r}"
    expected = "alias=accent\nbg=#111111\nfg=#eeeeee\n"
    actual = (out_dir / "sparse.txt").read_text()
    assert actual == expected, f"sparse-no-accent mismatch: {actual!r} != {expected!r}"
    print("PASS sparse-no-accent")


def test_healthy_full_theme_and_gradients() -> None:
    colors = (
        'background = "#1a1b26"\n'
        'foreground = "#c0caf5"\n'
        'accent = "#7aa2f7"\n'
        'blue = "#7aa2f7"\n'
        'cyan = "#7dcfff"\n'
        'hyprland_active_border = "blue cyan 45deg"\n'
    )
    tpl = (
        "bg={{ background }}\n"
        "bg_strip={{ background_strip }}\n"
        "bg_rgb={{ background_rgb }}\n"
        "mix={{ mix background foreground 50% }}\n"
        "hypr={{ hypr_gradient hyprland_active_border accent }}\n"
        "shell={{ shell_gradient hyprland_active_border accent }}\n"
        "start={{ gradient_start hyprland_active_border accent }}\n"
    )
    res, out_dir = run_render("healthy-full", colors, {"full.txt.tpl": tpl})
    assert res.returncode == 0 and res.stderr.strip() == "", f"healthy-full err: {res.stderr!r}"
    actual = (out_dir / "full.txt").read_text()
    assert "bg=#1a1b26\n" in actual
    assert "bg_strip=1a1b26\n" in actual
    assert "bg_rgb=26,27,38\n" in actual
    assert 'hypr={ colors = { "#7aa2f7", "#7dcfff" }, angle = 45 }\n' in actual, f"unexpected hypr gradient: {actual!r}"
    assert "shell=#7aa2f7 #7dcfff 45deg\n" in actual, f"unexpected shell gradient: {actual!r}"
    assert "start=#7aa2f7\n" in actual
    print("PASS healthy-full")


def test_rl_sparse_variations() -> None:
    rng = random.Random(19467)
    palette = ["#336699", "#aa5522", "#228855", "#9944aa", "#cc7711", "#1177aa"]
    for i in range(10):
        bg = rng.choice(["#101218", "#1a1b26", "#20242c"])
        fg = rng.choice(["#e0e4ec", "#c0caf5", "#f0f0f0"])
        fb_color = rng.choice(palette)
        lit_hex = f"{rng.randrange(0x100000, 0xFFFFFF):06x}"

        lines = [f'background = "{bg}"', f'foreground = "{fg}"', f'blue = "{fb_color}"', 'empty_alias = ""']
        if i % 2 == 0:
            lines.append('accent = ""')
            lines.append('hyprland_active_border = ""')
        else:
            lines.append('custom_border = ""')

        ref_key = "hyprland_active_border" if i % 2 == 0 else "custom_border"
        tpl = (
            f"h={{{{ hypr_gradient {ref_key} blue }}}}\n"
            f"s={{{{ shell_gradient {ref_key} blue }}}}\n"
            f"g={{{{ gradient_start {ref_key} blue }}}}\n"
            f"l={{{{ gradient_start {ref_key} 0xff{lit_hex} }}}}\n"
            f"a={{{{ gradient_start nonexistent_key empty_alias }}}}\n"
        )
        res, out_dir = run_render(f"rl-sparse-{i}", "\n".join(lines) + "\n", {"v.txt.tpl": tpl})
        assert res.returncode == 0, f"rl-sparse-{i} rc={res.returncode} stderr={res.stderr!r}"
        assert res.stderr.strip() == "", f"rl-sparse-{i} stderr={res.stderr!r}"
        expected = (
            f'h="{fb_color}"\n'
            f"s={fb_color}\n"
            f"g={fb_color}\n"
            f"l=#{lit_hex}\n"
            f"a=empty_alias\n"
        )
        actual = (out_dir / "v.txt").read_text()
        assert actual == expected, f"rl-sparse-{i}: got {actual!r}, expected {expected!r}"
    print("PASS rl-sparse-variations (10 cases)")


def main() -> None:
    assert Path(SCRIPT).is_file(), f"Missing {SCRIPT}"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    test_explicit_empty_keys_use_fallbacks()
    test_sparse_theme_no_accent_and_empty_alias()
    test_healthy_full_theme_and_gradients()
    test_rl_sparse_variations()
    print("all checks passed")


if __name__ == "__main__":
    main()
