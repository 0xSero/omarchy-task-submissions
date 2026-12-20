from pathlib import Path
import os
import subprocess
import tempfile
import tomllib

CONFIG = Path(".config/mise")
PINS = CONFIG / "conf.d/retained.toml"
RECEIPT = Path(".local/state/omarchy/mise.toml")
DB = Path(".local/state/packages")
ROOT = Path(".local/share/mise/installs")
BIN = Path(".local/bin")


def put(path, data=b""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def install(home, name, version, command):
    tree = home / ROOT / name / version
    put(tree / "bin" / command, b"installed tool")
    put(tree / "share/data", b"payload")
    return tree


def stock(command):
    return f'#!/bin/bash\n# Omarchy CLI\nexec omarchy-mise-run {command} "$@"\n'.encode()


def files(home):
    return {p.relative_to(home): p.readlink() if p.is_symlink() else p.read_bytes()
            for p in home.rglob("*") if not p.is_relative_to(home / DB)
            and (p.is_symlink() or p.is_file())}


def requests(home):
    log = home / DB / "requests"
    return sorted(log.read_text().splitlines()) if log.exists() else []


def pins(home):
    path = home / PINS
    assert path.is_file(), "retained tools were not pinned"
    try:
        return tomllib.loads(path.read_text())["tools"]
    except (tomllib.TOMLDecodeError, KeyError) as exc:
        raise AssertionError("invalid retained tools file") from exc


def run(home, status=0):
    result = subprocess.run(["bash", "/app/migrate.sh"], cwd=home, capture_output=True,
                            env={"HOME": str(home), "PATH": os.environ["PATH"]}, timeout=8)
    ok = result.returncode != 0 if status is None else result.returncode == status
    assert ok, f"unexpected exit {result.returncode}: {result.stderr!r}"


def mixed_ownership(home):
    put(home / CONFIG / "config.toml", b'''
[tools]
"npm:@cloudflare/cli" = { version = "next" }
gh_extra = "2.8"
[env]
gh = "2.8" # github:cli/cli
''')
    put(home / CONFIG / "conf.d/dev.toml", b'[tools.ghui]\nversion = "9"\n')
    install(home, "ghui", "1", "ghui")
    install(home, "cloudflare", "7", "cf")
    install(home, "gh", "2.80", "gh")
    install(home, "node", "21", "node")
    install(home, "node", "24", "node")
    install(home, "kiro", "2", "kiro-cli")
    keep = files(home)
    prefix = b'[tools]\nkiro = "nightly" # hand pinned'
    put(home / PINS, prefix)
    put(home / RECEIPT, b'''[managed]
"github:cli/cli" = ["2.8", "2.9"]
"github:tools/ghui" = ["1"]
"npm:@cloudflare/cli" = ["7"]
"core:node" = ["25", "21", "24"]
"binary:kiro/cli" = ["2"]
''')
    old = [install(home, "gh", v, "gh") for v in ("2.8", "2.9")]
    launcher = put(home / BIN / "ghui", stock("ghui"))
    run(home)
    assert requests(home) == ["github-cli"], "package selection ignored user ownership"
    assert (home / DB / "installed/github-cli").exists()
    assert all(not tree.exists() for tree in old), "not all managed gh versions retired"
    assert keep.items() <= files(home).items(), "changed protected files"
    assert (home / PINS).read_bytes().startswith(prefix)
    assert pins(home) == {"kiro": "nightly", "node": "21"}, "wrong carry-over versions"
    assert not launcher.exists() and not (home / RECEIPT).exists()

    install(home, "gh", "2.8", "gh")  # A later personal reinstall is not part of this upgrade.
    before = files(home)
    run(home)
    assert files(home) == before and requests(home) == ["github-cli"], "repeat run changed the home"


def interrupted_home(home):
    put(home / DB / "installed/ghui")
    gh = install(home, "gh", "1.20", "gh")
    base = gh.parent
    put(base / "3/bin/other", b"incomplete")
    (base / "4").symlink_to(gh)
    (base / "5").mkdir()
    (base / "5/bin").symlink_to(gh / "bin")
    (base / "6/bin").mkdir(parents=True)
    (base / "6/bin/gh").symlink_to(gh / "bin/gh")
    runtime = install(home, "personal", "9", "node")
    (home / ROOT / "node").symlink_to(runtime.parent)
    install(home, "cloudflare", "1", "cf")
    install(home, "kiro", "5", "kiro-cli")
    keep = files(home)
    old = install(home, "ghui", "8", "ghui")
    put(home / RECEIPT, b'''[managed]
"github:cli/cli" = ["1.2", "3", "4", "5", "6"]
"github:tools/ghui" = ["8"]
"npm:@cloudflare/cli-next" = ["1"]
cloudflare = ["1"]
"core:node" = ["9"]
"binary:kiro/cli" = ["5"]
''')
    run(home)
    assert not requests(home), "requested an installed or unowned package"
    assert not old.exists(), "already installed package still shadowed by managed tree"
    assert keep.items() <= files(home).items(), "removed incomplete or unrelated material"
    assert pins(home) == {"kiro": "5"}, "pinned an alias or lost a dropped CLI"


def launchers(home):
    local = home / BIN
    put(local / "ghui", stock("gh"))
    put(local / "cf", stock("cf").rstrip(b"\n"))
    put(local / "kiro-cli", stock("kiro-cli") + b"# local change\n")
    put(local / "other", stock("other"))
    (local / "node").symlink_to(put(home / "personal", stock("node")))
    keep = files(home)
    put(local / "gh", stock("gh"))
    run(home)
    assert files(home) == keep, "only the exact, regular gh launcher was stock"
    assert not requests(home), "launchers alone are not installs"


def blocked_batch(home):
    gh = install(home, "gh", "3", "gh")
    ui = install(home, "ghui", "1", "ghui")
    cf = install(home, "cloudflare", "6", "cf")
    install(home, "node", "20", "node")
    put(home / RECEIPT, b'''[managed]
"github:cli/cli" = ["3"]
"github:tools/ghui" = ["1"]
"npm:@cloudflare/cli" = ["6"]
"core:node" = ["20"]
''')
    launcher = put(home / BIN / "cf", stock("cf"))
    put(home / DB / "installed/github-cli")
    block = put(home / DB / "blocked/cloudflare-cli")
    before = files(home)
    run(home, 75)
    assert files(home) == before, "retired tools before the package batch succeeded"
    assert requests(home) in (["cloudflare-cli"], ["cloudflare-cli", "ghui"])
    block.unlink()
    put(home / CONFIG / "config.toml", b'tools.gh = ["latest", "4"]\n')
    run(home)
    assert requests(home) == ["cloudflare-cli", "cloudflare-cli", "ghui"], "repeated completed requests"
    assert all((home / DB / "installed" / pkg).exists() for pkg in ("github-cli", "ghui", "cloudflare-cli"))
    assert (gh / "bin/gh").is_file(), "retry ignored a new declaration"
    assert not any(p.exists() for p in (ui, cf, launcher, home / RECEIPT)), "retry left cleanup unfinished"
    assert pins(home) == {"node": "20"}


def malformed(home):
    put(home / RECEIPT, b'[managed]\n"github:cli/cli" = ["1"]')
    install(home, "gh", "1", "gh")
    put(home / CONFIG / "conf.d/extra.toml", b'[tools]\ngh = ["3"')
    put(home / BIN / "gh", stock("gh"))
    before = files(home)
    run(home, None)
    assert files(home) == before and not requests(home), "invalid config was unsafe"


for scenario in (mixed_ownership, interrupted_home, launchers, blocked_batch, malformed):
    with tempfile.TemporaryDirectory(prefix="upgrade home ") as directory:
        scenario(Path(directory))
