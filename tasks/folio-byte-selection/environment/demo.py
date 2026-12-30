"""Run with python /app/demo.py. Only touches a temporary directory."""
import os
from tempfile import TemporaryDirectory

from fileops import object_key, rename, uri
from panel import read_folder, remap


def demo(root: bytes):
    for suffix, contents in [
        (b"\xff", b"photos"),
        (b"\xfe", b"invoices"),
        ("\ufffd".encode(), b"letters"),
    ]:
        path = os.path.join(root, b"Job" + suffix)
        os.mkdir(path)
        with open(os.path.join(path, contents), "wb") as stream:
            stream.write(contents)

    before = read_folder(uri(root))
    print("Three Job rows expected, with different contents")
    for row in before:
        children = read_folder(row["uri"])
        print(row["label"], row["uri"].rsplit("/", 1)[-1], [r["label"] for r in children])

    old = os.path.join(root, b"Job\xff")
    selected = next((r for r in before if r["key"] == object_key(old)), None)
    if not selected:
        print("The photos folder disappeared from the view")
        return
    moved = os.path.join(root, b"Jan\xfe")
    os.rename(old, moved)
    os.mkdir(old)
    after = read_folder(uri(root))
    chosen = remap(before, after, [selected["uri"]])
    print("Selection follows the photos folder", chosen == [uri(moved)])
    print("Stale F2 leaves the replacement alone", rename(selected, "Wrong") is None)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        demo(os.fsencode(tmp))
