"""Black-box checks on POSIX directory entries and detached UI snapshots."""
import json
import os
import string
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

app = Path(os.environ.get("APP_ROOT", "/app"))
sys.path.insert(0, str(app))
from fileops import native, rename, uri
from panel import read_folder, remap

join = os.path.join
plain = set((string.ascii_letters + string.digits + "-._~/").encode())
replacement = "\ufffd".encode()


def url(raw):
    return "file://" + "".join(chr(b) if b in plain else f"%{b:02X}" for b in raw)


def wire(value):
    # A surrogate escaped into a Python string is not a displayable UI label.
    return json.loads(json.dumps(value, ensure_ascii=False).encode("utf-8"))


def write(path, payload):
    with open(path, "xb") as f:
        f.write(payload)


def row(path):
    stat = os.stat(path)
    return {
        "label": os.path.basename(path).decode("utf-8", "replace"),
        "key": f"{stat.st_dev}:{stat.st_ino}",
        "folder": os.path.isdir(path),
        "uri": url(path),
    }


def check_transport():
    for byte in range(1, 256):
        if byte == 47:
            continue
        raw = b"/disk +/%2F/" + bytes([byte]) + b"_%AB#?.png"
        assert uri(raw) == url(raw), ("encode", byte)
        assert native(url(raw)) == raw, ("decode", byte)
    for name in ["café", "cafe\u0301", "\ufffd", "報告", "📁"]:
        raw = b"/mnt/" + name.encode()
        assert uri(raw) == url(raw) and native(url(raw)) == raw


def check_listing(root):
    nested = {}
    for number, suffix in enumerate([b"\xff", replacement, b"\xfe"]):
        directory = join(root, b"Job" + suffix)
        os.mkdir(directory)
        child = join(directory, b"\x80 %2B+#" + str(number).encode())
        write(child, suffix)
        nested[url(directory)] = row(child)
    for name in [b".hidden", b"z\nx", b"Strasse", "Straße".encode(), b"strassz",
                 b"JOB\xfd", b"e\xcc\x81", b"\xc3\xa9", b"Report\x81\xac"]:
        write(join(root, name), name)

    names = os.listdir(root)
    names.sort(key=lambda n: (n.decode("utf-8", "replace").casefold(), n))
    expected = [row(join(root, n)) for n in names]
    actual = wire(read_folder(url(root)))
    assert actual == expected, "Entries, wire fields or deterministic order changed"
    assert sum(entry["label"] == "Job\ufffd" for entry in actual) == 3

    # A second process gets only the serialized URLs, no in-memory path cache.
    request = [entry["uri"] for entry in actual if entry["folder"]]
    code = """import json, sys
sys.path.insert(0, sys.argv[1])
from panel import read_folder
print(json.dumps([read_folder(u) for u in json.load(sys.stdin)]))
"""
    result = subprocess.check_output(
        [sys.executable, "-IB", "-c", code, str(app)], input=json.dumps(request).encode()
    )
    assert json.loads(result) == [[nested[u]] for u in request], "Wrong folder opened"


def check_remap(before, after, selected, expected):
    original = wire([before, after, selected])
    result = remap(before, after, selected)
    assert result == expected, (selected, result, expected)
    assert [before, after, selected] == original, "Modified a UI snapshot"


def check_swaps():
    def entry(i, key):
        return {"label": "a\ufffd", "key": key, "folder": False,
                "uri": url(b"/old/a" + bytes([i]))}

    a, b, c = [entry(240 + i, k) for i, k in enumerate(["2:33", "3:33", "2:98"])]
    old = [a, b, c]
    # Every path still exists, but the objects have rotated. Two have equal
    # inode numbers on different devices. Later filesystem state is irrelevant.
    new = [entry(242, "3:33"), entry(240, "2:98"), entry(241, "2:33")]
    x, y, z = [r["uri"] for r in old]
    check_remap(old, new, [z, x, x, "file:///unknown", y], [x, y, z])
    check_remap(old, new, [], [])
    check_remap([], new, [x], [])
    check_remap(old, [], [x], [])


def check_links(root):
    # Vary how many names stay put, vanish or appear for one inode.
    anchor = join(root, b"anchor")
    write(anchor, b"unchanged")
    for kept in range(3):
        for gone in range(1, 4):
            for added in range(4):
                name = f"{kept}-{gone}-{added}".encode()
                directory = join(root, name)
                os.mkdir(directory)
                stable = [join(directory, b"k" + bytes([253 + i])) for i in range(kept)]
                lost = [join(directory, b"l" + bytes([253 + i])) for i in range(gone)]
                fresh = [join(directory, b"n" + bytes([253 + i])) for i in range(added)]
                for path in stable + lost:
                    os.link(anchor, path)
                before = [row(p) for p in stable + lost]
                for path in lost:
                    os.unlink(path)
                for path in fresh:
                    os.link(anchor, path)
                # Reusing a pathname for new data must not inherit the selection.
                write(lost[0], b"replacement")
                after = [row(p) for p in [lost[0]] + fresh + stable]
                moved = [url(fresh[0])] if gone == added == 1 else []
                check_remap(before, after, [url(lost[0])], moved)
                selection = [url(p) for p in reversed(lost + stable)]
                result = [url(p) for p in reversed(stable)] + moved
                check_remap(before[::-1], after[::-1], selection, result)


def tree(root):
    contents = {}
    for parent, folders, files in os.walk(root):
        for name in folders + files:
            path = join(parent, name)
            key = row(path)["key"]
            payload = None
            if name in files:
                with open(path, "rb") as f:
                    payload = f.read()
            contents[path] = (key, payload)
    return contents


def check_f2(root):
    parent = join(root, b"Dir\xff+%2F")
    os.mkdir(parent)
    target = join(parent, b"r\xfe")
    other = join(parent, b"r\xff")
    literal = join(parent, b"r" + replacement)
    write(target, b"keep me")
    os.link(target, join(parent, b"alias"))
    write(other, b"keep neighbor")
    write(literal, b"real replacement glyph")

    entry = wire(row(target))
    old = tree(root)
    assert rename(entry, "alias") is None and tree(root) == old
    assert rename(entry, "r\ufffd") is None and tree(root) == old
    assert rename(row(literal), "r\ufffd") is None and tree(root) == old
    new_name = "進捗 100%2F + #1.txt"
    dest = join(parent, new_name.encode())
    assert rename(entry, new_name) == url(dest)
    old[dest] = old.pop(target)
    assert tree(root) == old, "Renamed a lookalike or changed a hard link"
    assert rename(entry, "gone") is None and tree(root) == old
    write(target, b"new occupant")
    replaced = tree(root)
    assert rename(entry, "stale") is None and tree(root) == replaced

    # A real directory rename moves its tree without rewriting the children.
    new_parent = join(root, "領収書 +".encode())
    assert rename(row(parent), "領収書 +") == url(new_parent)
    expected = {new_parent + k[len(parent):]: v for k, v in replaced.items()}
    assert tree(root) == expected
    # The old parent has itself been replaced by a regular file.
    write(parent, b"occupied")
    after = tree(root)
    assert rename(entry, "orphan") is None and tree(root) == after


def check_refresh_then_f2(root):
    old = join(root, b"photo\xff")
    moved = join(root, b"photo\xfe")
    alias = join(root, b"photo" + replacement)
    write(old, b"original")
    os.link(old, alias)
    before = wire(read_folder(url(root)))
    os.rename(old, moved)
    write(old, b"later")
    after = wire(read_folder(url(root)))
    chosen = remap(before, after, [url(old)])
    assert chosen == [url(moved)]
    selected = next(r for r in after if r["uri"] == chosen[0])
    expected = tree(root)
    final = join(root, b"winter")
    assert rename(selected, "winter") == url(final)
    expected[final] = expected.pop(moved)
    assert tree(root) == expected, "F2 changed the wrong entry after refresh"


check_transport()
check_swaps()
for case in (check_listing, check_links, check_f2, check_refresh_then_f2):
    with TemporaryDirectory() as tmp:
        root = join(os.fsencode(tmp), b"Disk + 50%2F#\xfd")
        os.mkdir(root)
        case(root)
print("File URI, folder, 36 hard-link combinations, selection and F2 checks passed")
