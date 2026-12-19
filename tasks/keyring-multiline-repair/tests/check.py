"""Separate, offline verifier for omarchy-keyring-repair (PR #16626)."""

import os
import random
import shutil
import stat
import subprocess
from pathlib import Path

REPAIR = "/app/omarchy/bin/omarchy-keyring-repair"
WORK = Path("/logs/verifier/cases")


def unescape_gkeyfile_string(raw: str) -> str:
    """Decode a GLib GKeyFile escaped string back to the original secret."""
    out = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt == "s":
                out.append(" ")
            elif nxt == "n":
                out.append("\n")
            elif nxt == "r":
                out.append("\r")
            elif nxt == "t":
                out.append("\t")
            elif nxt == "\\":
                out.append("\\")
            else:
                raise AssertionError(f"Invalid GKeyFile escape \\{nxt} in {raw!r}")
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def extract_item_secrets(content: str, delim: str = "\n") -> dict[str, str]:
    """Strictly parse a repaired cleartext keyring and decode each item's secret=."""
    lines = content.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    secrets: dict[str, str] = {}
    current_sec = None
    for raw in lines:
        line = raw[:-1] if delim == "\r\n" and raw.endswith("\r") else raw
        if not line.strip() or line.strip().startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current_sec = line[1:-1]
            continue
        assert "=" in line, f"Unrepaired bare continuation line remains: {line!r}"
        k, v = line.split("=", 1)
        if k == "secret" and current_sec and current_sec.isdigit():
            # Leading raw space is illegal in GKeyFile (must be \s)
            assert not v.startswith(" "), f"Unescaped leading space in GKeyFile secret: {v!r}"
            secrets[current_sec] = unescape_gkeyfile_string(v)
    return secrets


def run_repair(kdir: Path) -> subprocess.CompletedProcess:
    env = {
        "HOME": "/home/demo",
        "OMARCHY_KEYRING_DIR": str(kdir),
        "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
    }
    return subprocess.run(
        [REPAIR], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15.0
    )


def make_case_dir(name: str) -> Path:
    d = WORK / name
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    return d


def test_multiline_escaping_and_permissions() -> None:
    d = make_case_dir("multiline-escaping")
    secret = "  leading-two\npath\\to\\file\tval\rinline-cr\nnormal line"
    raw = (
        "[keyring]\n"
        "display-name=Default keyring\n"
        "ctime=1700000000\n"
        "mtime=1700000000\n"
        "lock-on-idle=false\n"
        "lock-after=false\n"
        "lock-timeout=300\n\n"
        "[1]\n"
        "item-type=0\n"
        "display-name=Proton VPN\n"
        f"secret={secret}\n"
        "ctime=1700000001\n"
        "mtime=1700000001\n\n"
        "[1:attribute0]\n"
        "name=service\n"
        "type=string\n"
        "value=proton\n\n"
        "[1:acl0]\n"
        "display-name=protonvpn\n"
        "path=/usr/bin/protonvpn\n"
        "types-allowed=read;write\n"
    )
    kr = d / "Default_keyring.keyring"
    kr.write_bytes(raw.encode("utf-8"))
    os.chmod(kr, 0o644)

    res = run_repair(d)
    assert res.returncode == 0, f"multiline-escaping rc={res.returncode} stderr={res.stderr}"
    repaired = kr.read_text(encoding="utf-8")
    secrets = extract_item_secrets(repaired)
    assert secrets == {"1": secret}, f"secret round-trip mismatch: {secrets!r} != {secret!r}"
    assert "lock-timeout=300" in repaired
    assert "[1:acl0]" in repaired and "types-allowed=read;write" in repaired
    mode = stat.S_IMODE(os.stat(kr).st_mode)
    assert mode == 0o600, f"repaired keyring mode is {oct(mode)}, expected 0o600"

    # Second run must be a no-op without rewriting (same inode)
    ino_before = os.stat(kr).st_ino
    res2 = run_repair(d)
    assert res2.returncode == 0
    assert os.stat(kr).st_ino == ino_before, "second run needlessly rewrote already-clean keyring"
    print("PASS multiline-escaping-and-permissions")


def test_crlf_and_u2028_preservation() -> None:
    d = make_case_dir("crlf-and-u2028")
    secret_u2028 = "partA\u2028partB\nsecond-line"
    raw = (
        "[keyring]\r\n"
        "display-name=Default\r\n"
        "ctime=1\r\n"
        "mtime=1\r\n\r\n"
        "[1]\r\n"
        "item-type=0\r\n"
        "display-name=OAuth\r\n"
        f"secret={secret_u2028.replace(chr(10), chr(13) + chr(10))}\r\n"
        "ctime=2\r\n"
        "mtime=2\r\n"
    )
    kr = d / "crlf.keyring"
    kr.write_bytes(raw.encode("utf-8"))

    res = run_repair(d)
    assert res.returncode == 0, f"crlf rc={res.returncode} stderr={res.stderr}"
    repaired = kr.read_bytes().decode("utf-8")
    assert "\r\n" in repaired and "\u2028" in repaired, "lost CRLF or U+2028"
    # Ensure no stray \r was leaked into the folded secret
    secrets = extract_item_secrets(repaired, delim="\r\n")
    assert secrets == {"1": secret_u2028}, f"CRLF/U+2028 secret mismatch: {secrets!r}"
    print("PASS crlf-and-u2028")


def test_binary_and_clean_untouched() -> None:
    d = make_case_dir("binary-and-clean")
    bin1 = d / "login.keyring"
    bin1_bytes = b"GnomeKeyring\n\r\x00\x00\x01\x02binary-payload\xff\xfe\ncontinuation"
    bin1.write_bytes(bin1_bytes)

    bin2 = d / "gpg.keyring"
    bin2_bytes = b"GNUPG\x00\x01\x02secret\nmore-bytes"
    bin2.write_bytes(bin2_bytes)

    clean = d / "clean.keyring"
    clean_bytes = (
        b"[keyring]\ndisplay-name=Clean\nctime=1\nmtime=1\n\n"
        b"[1]\nitem-type=0\ndisplay-name=Item\nsecret=already\\nfolded\nctime=2\nmtime=2\n"
    )
    clean.write_bytes(clean_bytes)

    other = d / "default"
    other.write_text("Default_keyring\n")

    inodes = {p: os.stat(p).st_ino for p in (bin1, bin2, clean, other)}
    res = run_repair(d)
    assert res.returncode == 0, f"binary-and-clean rc={res.returncode} stderr={res.stderr}"
    assert bin1.read_bytes() == bin1_bytes and os.stat(bin1).st_ino == inodes[bin1]
    assert bin2.read_bytes() == bin2_bytes and os.stat(bin2).st_ino == inodes[bin2]
    assert clean.read_bytes() == clean_bytes and os.stat(clean).st_ino == inodes[clean]
    assert other.read_text() == "Default_keyring\n" and os.stat(other).st_ino == inodes[other]
    print("PASS binary-and-clean-untouched")


def test_fail_closed_on_ambiguous_files() -> None:
    ambiguous_cases = {
        "forged-bracket": (
            "[keyring]\ndisplay-name=D\nctime=1\nmtime=1\n\n"
            "[1]\nitem-type=0\ndisplay-name=T\nsecret=line1\n[injected]\nline2\nctime=2\nmtime=2\n"
        ),
        "duplicate-section": (
            "[keyring]\ndisplay-name=D\nctime=1\nmtime=1\n\n"
            "[1]\nitem-type=0\ndisplay-name=A\nsecret=a\nb\nctime=2\nmtime=2\n\n"
            "[1]\nitem-type=0\ndisplay-name=B\nsecret=x\nctime=3\nmtime=3\n"
        ),
        "out-of-order-subsection": (
            "[keyring]\ndisplay-name=D\nctime=1\nmtime=1\n\n"
            "[1]\nitem-type=0\ndisplay-name=A\nsecret=a\nb\nctime=2\nmtime=2\n\n"
            "[1:attribute2]\nname=k\ntype=string\nvalue=v\n"
        ),
        "wrong-parent-subsection": (
            "[keyring]\ndisplay-name=D\nctime=1\nmtime=1\n\n"
            "[1]\nitem-type=0\ndisplay-name=A\nsecret=a\nb\nctime=2\nmtime=2\n\n"
            "[2:attribute0]\nname=k\ntype=string\nvalue=v\n"
        ),
        "unfenced-trailing-comment": (
            "[keyring]\ndisplay-name=D\nctime=1\nmtime=1\n\n"
            "[1]\nitem-type=0\ndisplay-name=A\nctime=2\nmtime=2\nsecret=line1\nline2\n# could be secret or comment\n"
        ),
        "bare-line-in-attribute": (
            "[keyring]\ndisplay-name=D\nctime=1\nmtime=1\n\n"
            "[1]\nitem-type=0\ndisplay-name=A\nsecret=ok\nctime=2\nmtime=2\n\n"
            "[1:attribute0]\nname=k\ntype=string\nvalue=v1\nstray-continuation\n"
        ),
        "bare-line-in-keyring-header": (
            "[keyring]\ndisplay-name=D\nstray-header-line\nctime=1\nmtime=1\n"
        ),
    }
    for cname, text in ambiguous_cases.items():
        d = make_case_dir(f"ambig-{cname}")
        kr = d / "bad.keyring"
        raw_bytes = text.encode("utf-8")
        kr.write_bytes(raw_bytes)
        ino = os.stat(kr).st_ino

        res = run_repair(d)
        assert res.returncode == 1, f"ambig-{cname}: expected exit 1, got {res.returncode}"
        assert kr.read_bytes() == raw_bytes, f"ambig-{cname}: modified ambiguous file!"
        assert os.stat(kr).st_ino == ino, f"ambig-{cname}: replaced ambiguous file!"
    print(f"PASS fail-closed-ambiguous ({len(ambiguous_cases)} cases)")


def test_mixed_valid_and_ambiguous_directory() -> None:
    d = make_case_dir("mixed-dir")
    good_secret = "-----BEGIN KEY-----\nABC/123+==\n-----END KEY-----"
    good_kr = d / "a-good.keyring"
    good_kr.write_text(
        "[keyring]\ndisplay-name=G\nctime=1\nmtime=1\n\n"
        f"[1]\nitem-type=0\ndisplay-name=Key\nsecret={good_secret}\nctime=2\nmtime=2\n"
    )
    bad_kr = d / "b-bad.keyring"
    bad_raw = (
        "[keyring]\ndisplay-name=B\nctime=1\nmtime=1\n\n"
        "[1]\nitem-type=0\ndisplay-name=Bad\nsecret=x\n[forged]\ny\nctime=2\nmtime=2\n"
    )
    bad_kr.write_text(bad_raw)

    res = run_repair(d)
    assert res.returncode == 1, f"mixed-dir: expected rc=1, got {res.returncode}"
    assert extract_item_secrets(good_kr.read_text()) == {"1": good_secret}, "mixed-dir: did not repair valid keyring"
    assert bad_kr.read_text() == bad_raw, "mixed-dir: altered ambiguous keyring"
    print("PASS mixed-valid-and-ambiguous")


def test_missing_directory_noop() -> None:
    missing = WORK / "does-not-exist"
    if missing.exists():
        shutil.rmtree(missing)
    res = run_repair(missing)
    assert res.returncode == 0
    print("PASS missing-directory")


def test_rl_procedural_keyrings() -> None:
    rng = random.Random(16626)
    fragments = [
        "  indented",
        "back\\slash\\path",
        "tab\tseparated\tval",
        "token=abc123==&scope=read",
        "unicode\u2028sep",
        "-----BEGIN TOKEN-----",
        "-----END TOKEN-----",
        "plain line with spaces",
    ]
    for i in range(10):
        d = make_case_dir(f"rl-keyring-{i}")
        delim = "\r\n" if i % 2 == 1 else "\n"
        chunks = [f"[keyring]{delim}display-name=RL-{i}{delim}ctime=100{delim}mtime=100{delim}lock-timeout=60{delim}{delim}"]
        expected: dict[str, str] = {}
        num_items = rng.randint(1, 3)
        for item_id in range(1, num_items + 1):
            lines_in_secret = [rng.choice(fragments) for _ in range(rng.randint(2, 5))]
            secret_val = "\n".join(lines_in_secret)
            expected[str(item_id)] = secret_val
            raw_secret = delim.join(lines_in_secret)
            chunks.append(
                f"[{item_id}]{delim}"
                f"item-type=0{delim}"
                f"display-name=Secret {item_id}{delim}"
                f"secret={raw_secret}{delim}"
                f"ctime={100 + item_id}{delim}"
                f"mtime={100 + item_id}{delim}{delim}"
                f"[{item_id}:attribute0]{delim}"
                f"name=app{delim}type=string{delim}value=svc{item_id}{delim}{delim}"
            )
        kr = d / f"rl-{i}.keyring"
        kr.write_bytes("".join(chunks).encode("utf-8"))

        res = run_repair(d)
        assert res.returncode == 0, f"rl-keyring-{i}: rc={res.returncode} stderr={res.stderr}"
        repaired = kr.read_bytes().decode("utf-8")
        assert extract_item_secrets(repaired, delim=delim) == expected, f"rl-keyring-{i}: mismatch"
        assert stat.S_IMODE(os.stat(kr).st_mode) == 0o600
    print("PASS rl-procedural-keyrings (10 cases)")


def main() -> None:
    assert Path(REPAIR).is_file(), f"Missing {REPAIR}"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    test_multiline_escaping_and_permissions()
    test_crlf_and_u2028_preservation()
    test_binary_and_clean_untouched()
    test_fail_closed_on_ambiguous_files()
    test_mixed_valid_and_ambiguous_directory()
    test_missing_directory_noop()
    test_rl_procedural_keyrings()
    print("all checks passed")


if __name__ == "__main__":
    main()
