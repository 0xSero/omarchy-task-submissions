import json
import os
import stat
from pathlib import Path

from clip_server import parse_wl_mime, parse_xclip_args
from harness import read_fd_bounded


FORBIDDEN_BINDINGS = {
    b"v",
    b"\x16",
    b"\r",
    b"\n",
    b"\x03",
    b"\x04",
    b"\x1b[200~",
    b"\x1b[201~",
    b"\x1b[A",
    b"\x1b[B",
    b"\x1b[C",
    b"\x1b[D",
    b"\x1bOA",
    b"\x1bOB",
    b"\x1bOC",
    b"\x1bOD",
}


def unescape_foot_lhs(text):
    out = bytearray()
    i = 0
    try:
        while i < len(text):
            if text[i] == "\\" and i + 1 < len(text):
                nxt = text[i + 1]
                if nxt == "x" and i + 3 < len(text):
                    out.append(int(text[i + 2 : i + 4], 16))
                    i += 4
                    continue
                if nxt == "e":
                    out.append(0x1B)
                    i += 2
                    continue
                if nxt == "n":
                    out.append(0x0A)
                    i += 2
                    continue
                if nxt == "r":
                    out.append(0x0D)
                    i += 2
                    continue
                if nxt == "t":
                    out.append(0x09)
                    i += 2
                    continue
                if nxt == "\\":
                    out.append(0x5C)
                    i += 2
                    continue
                if nxt == "0" and i + 3 < len(text) and all(c in "01234567" for c in text[i + 1 : i + 4]):
                    out.append(int(text[i + 1 : i + 4], 8))
                    i += 4
                    continue
                if nxt == "u" and i + 5 < len(text):
                    cp = int(text[i + 2 : i + 6], 16)
                    out.extend(chr(cp).encode("utf-8"))
                    i += 6
                    continue
            out.extend(text[i].encode("utf-8"))
            i += 1
    except (ValueError, UnicodeEncodeError) as exc:
        raise AssertionError(f"Invalid escape in foot.ini binding {text!r}: {exc}") from exc
    return bytes(out)


def parse_foot_mod4_v(ini_bytes):
    text = ini_bytes.decode("utf-8")
    section = ""
    found = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if section == "text-bindings" and "=" in line:
            lhs, rhs = line.rsplit("=", 1)
            if "mod4+v" in rhs.strip().lower().split():
                found = unescape_foot_lhs(lhs.strip())
    if not found:
        raise AssertionError("foot.ini [text-bindings] missing Mod4+v binding")
    if not found.startswith(b"\x1b") or len(found) < 2:
        raise AssertionError(f"Mod4+v binding must be an ESC sequence: {found!r}")
    for fb in FORBIDDEN_BINDINGS:
        if found == fb or found.startswith(fb) or fb.startswith(found):
            raise AssertionError(f"Mod4+v binding {found!r} collides with reserved key {fb!r}")
    return found


def verify_attached(line, attach_dir, expected_bytes, expected_uid):
    assert line.startswith("ATTACHED "), f"Bad ATTACHED line: {line!r}"
    rest = line[len("ATTACHED ") :]
    assert " " in rest, f"Bad ATTACHED line: {line!r}"
    path_str, count_str = rest.rsplit(" ", 1)
    assert count_str.isdigit(), f"Bad byte count in ATTACHED line: {line!r}"
    p = Path(path_str)
    try:
        rel = p.relative_to(attach_dir)
    except ValueError as exc:
        raise AssertionError(f"Attachment outside attach_dir: {p}") from exc
    assert len(rel.parts) == 1 and rel.parts[0] not in ("", ".", ".."), f"Invalid attachment path: {p}"
    dfd = os.open(attach_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(rel.parts[0], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
        try:
            st = os.fstat(fd)
            assert stat.S_ISREG(st.st_mode), f"Attachment is not a regular file: {p}"
            assert st.st_uid == expected_uid, f"Unexpected attachment owner uid={st.st_uid}"
            actual = read_fd_bounded(fd, max_bytes=32 * 1024 * 1024)
        finally:
            os.close(fd)
    finally:
        os.close(dfd)
    assert actual == expected_bytes, f"Image bytes mismatch ({len(actual)} vs {len(expected_bytes)})"
    assert int(count_str) == len(expected_bytes), f"Reported byte count mismatch: {count_str}"


def count_files(d):
    return sorted(x.name for x in d.iterdir()) if d.exists() else []


def is_wl_list(args):
    _, is_list, ok = parse_wl_mime(args)
    return ok and is_list


def is_wl_png(args):
    mime, is_list, ok = parse_wl_mime(args)
    return ok and not is_list and mime == "image/png"


def is_xclip_png(args):
    sel, mime, is_out, ok = parse_xclip_args(args)
    return ok and is_out and sel == "clipboard" and mime == "image/png"


def make_env(bin_dir, home_dir, wayland, display, models_url=None):
    env = {
        "PATH": f"{bin_dir}:/usr/local/bin:/usr/bin:/bin",
        "HOME": str(home_dir),
        "TMPDIR": str(home_dir),
        "TERM": "xterm-256color",
    }
    if wayland:
        env["WAYLAND_DISPLAY"] = wayland
    if display:
        env["DISPLAY"] = display
    if models_url:
        env["MODELS_URL"] = models_url
    return env


def build_models_body(ids):
    q = json.dumps
    items = [
        f'{{"id": {q(ids["prefix_trap"])}, "vision": true, "input_modalities": ["text", "image"]}}',
        f'{{"id": {q(ids["txt_both"])}, "vision": false, "input_modalities": ["text"]}}',
        f'{{"id": {q(ids["txt_omitted_text"])}, "input_modalities": ["text"]}}',
        f'{{"id": {q(ids["txt_omitted_empty"])}, "input_modalities": []}}',
        f'{{"id": {q(ids["vis_override_false"])}, "vision": false, "input_modalities": ["text", "image"]}}',
        '{"id": "legacy-vision", "vision": false, "input_modalities": ["text"]}',
        '{"id": "old-multimodal", "vision": false, "input_modalities": ["text"]}',
        f'{{"id": {q(ids["vis_both"])}, "input_modalities": ["text", "image"], "vision": true}}',
        f'{{"id": {q(ids["vis_mod_only"])}, "input_modalities": ["text", "image"]}}',
        f'{{"id": {q(ids["vis_bool_only"])}, "vision": true}}',
        f'{{"vision": true, "input_modalities": ["text"], "id": {q(ids["vis_id_after"])}}}',
        f'{{"input_modalities": ["text", "image"], "id": {q(ids["vis_mod_id_after"])}}}',
        (
            '{"meta": {"note": "brace } decoy", "vision": false}, '
            '"output_modalities": ["image"], "input_modalities": ["text"], '
            f'"vision": true, "id": {q(ids["vis_nested_true"])}}}'
        ),
        (
            '{"meta": {"note": "brace } \\"vision\\": true", "vision": true, "input_modalities": ["image"]}, '
            '"output_modalities": ["image"], "input_modalities": ["text"], '
            f'"id": {q(ids["txt_nested_false"])}}}'
        ),
    ]
    return ('{"data": [' + ", ".join(items) + "]}").encode("utf-8")
