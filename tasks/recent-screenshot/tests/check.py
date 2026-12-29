"""Drive only the public completion hook. No desktop, network or wall clock."""
import itertools
import random
import string
import sys
import unittest
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr

sys.path.insert(0, "/app")
from capture import finish
from demo import Result

B = "http://www.freedesktop.org/standards/desktop-bookmarks"
M = "http://www.freedesktop.org/standards/shared-mime-info"
BASE = "2024-02-03T04:05:06Z"
MID = "2025-01-31T12:00:00Z"
NOW = "2026-02-10T07:08:09Z"
P = b"/Pictures/R&D + 50%.png"


def key(path, old=False):
    safe = string.ascii_letters + string.digits + "-._~"
    if not old:
        safe += "!$&'()*+,/:=@"
    return "file://" + "".join(chr(x) if chr(x) in safe else f"%{x:02X}" for x in path)


def document(*rows):
    # GLib-style shorthand prefixes are deliberately different from ElementTree's.
    return (f'<xbel xmlns:t="{M}" version="1.0" xmlns:b="{B}">'
            + "\n".join(rows) + "</xbel>").encode()


def entry(href, count, added=BASE, *, editor=False, kind="image/png", last=MID):
    title = '<title>Café &amp; Tea</title><desc>50% &lt; 60%</desc>' if editor else ""
    flags = ("<b:groups><b:group>Print &amp; ink</b:group></b:groups><b:private/>"
             if editor else "")
    apps = ""
    if editor:
        apps += (f'<b:application exec="&apos;edit %f&apos;" modified="{BASE}" '
                 'name="Omasnap Studio" count="9"/>')
    if count:
        apps += (f'<b:application count="{count}" name="Omasnap" modified="{last}" '
                 'exec="&apos;omaview %u&apos;"/>')
    return (f'<bookmark visited="{last}" href={quoteattr(href)} added="{added}" '
            f'modified="{last}">{title}<info><metadata owner="http://freedesktop.org">'
            f'<t:mime-type type="{kind}"/>{flags}<b:applications>{apps}</b:applications>'
            '</metadata></info></bookmark>')


def shape(node):
    # Ignore namespace spelling, indentation, attribute order and application order.
    text = node.text if node.text and node.text.strip() else ""
    fields = dict(node.attrib)
    if node.tag == f"{{{B}}}application" and fields.get("name") == "Omasnap":
        if fields.get("exec") in ("'omaview %u'", '"omaview %u"'):
            fields["exec"] = "omaview %u"
    return (node.tag, sorted(fields.items()), text, sorted(map(shape, node)))


class History:
    def __init__(self, data=None, fail=None):
        self.data, self.fail = data, fail
        self.events = []

    def read(self):
        self.events.append("read")
        if self.fail == "read":
            raise OSError("unavailable")
        return self.data

    def replace(self, data):
        self.events.append("write")
        if self.fail == "write":
            raise OSError("full")
        self.data = data


class Screenshots(unittest.TestCase):
    def save(self, store, path=P, *, copied=False, when=NOW, requested=b"/before.png"):
        result = Result(requested, path, copied, True, when)
        store.events.clear()
        self.assertIs(finish(result, store), result)
        self.assertEqual(store.events, ["read", "write"])
        self.assertIsInstance(store.data, bytes)
        store.data.decode("utf-8")
        root = ET.fromstring(store.data)
        self.assertEqual((root.tag, root.get("version")), ("xbel", "1.0"))
        self.assertTrue(all(item.tag == "bookmark" for item in root))
        return list(root)

    def check_rows(self, rows, expected, *others):
        item, *foreign = list(ET.fromstring(document(expected, *others)))
        target = [row for row in rows if row.get("href") == item.get("href")]
        self.assertEqual(len(target), 1, item.get("href"))
        self.assertEqual(shape(target[0]), shape(item))
        rest = [shape(row) for row in rows if row is not target[0]]
        self.assertEqual(rest, list(map(shape, foreign)))

    def test_save_as_and_copy(self):
        for copied, requested in itertools.product([False, True], [b"/before.png", None]):
            store = History()
            rows = self.save(store, copied=copied, requested=requested)
            self.check_rows(rows, entry("file:///Pictures/R&D%20+%2050%25.png", 1, NOW, last=NOW))

    def test_only_persisted_files_with_history_enabled(self):
        for remember, saved, copied in itertools.product([False, True], repeat=3):
            if saved and remember:
                continue
            store = History(document(entry(key(P), 2)))
            event = Result(P, P if saved else None, copied, remember, NOW)
            self.assertIs(finish(event, store), event)
            self.assertEqual(store.events, [])

    def test_linux_filename_bytes(self):
        parts = [b"x%2Fy", b"two words", b"a+b", "資料".encode(), b"\xff\xfe.bin",
                 b"line\nend", b"'&quote\"", b"%20", bytes(range(1, 256))]
        for part in parts:
            path = b"/home/test/Snaps/" + part + b".png"
            rows = self.save(History(document()), path, requested=path)
            self.check_rows(rows, entry(key(path), 1, NOW, last=NOW))

    def test_existing_editor_bookmark(self):
        for count in (0, 5):
            old = entry(key(P), count, editor=True, kind="image/jpeg")
            rows = self.save(History(document(old)))
            self.check_rows(rows, entry(key(P), count + 1, editor=True, last=NOW))

    def test_legacy_counts_and_editor_in_any_order(self):
        target = entry(key(P), 4, MID, editor=True, kind="image/gif")
        first = entry(key(P, True), 3).replace("omaview %u", "omasnap %u")
        second = entry(key(P, True), 7, MID)
        sibling = entry(key(P + b".bak", True), 15)
        remote = entry("file://studio" + key(P)[7:], 0, editor=True)
        for items in itertools.permutations([target, first, second, sibling]):
            rows = self.save(History(document(remote, *items)))
            self.check_rows(rows, entry(key(P), 15, editor=True, last=NOW), remote, sibling)

    def test_editor_was_first(self):
        # The older date can be on either side of this merge.
        older = entry(key(P), 0, editor=True)
        recent = entry(key(P, True), 2, MID)
        rows = self.save(History(document(older, recent)))
        self.check_rows(rows, entry(key(P), 3, editor=True, last=NOW))

    def test_only_legacy(self):
        for path in (b"/plain.png", b"/abc/%2F.png", b"/images/\xff&\t"):
            old = entry(key(path, True), 4, MID)
            rows = self.save(History(document(old, old)), path, copied=True)
            self.check_rows(rows, entry(key(path), 9, MID, last=NOW))

    def test_identity_across_saves(self):
        paths = [b"/a/part/A B", b"/a/part/A%20B", b"/a/part/A+B", b"/b/part/A B",
                 b"/a/part/a b", b"/a/part/\xfe", b"/a/part/\xff", b"/a/part/a&b",
                 b"/a/part/\xc3\xa9", b"/a/part/e\xcc\x81", b"/a/part/A%2520B"]
        rng = random.Random(157)
        other = entry("https://gallery.test/album?view=A&size=1", 0, editor=True)
        store = History(document(other))
        uses, first, last = {}, {}, {}
        for i, path in enumerate(paths + rng.choices(paths, k=45)):
            now = f"2026-12-19T17:01:{i:02d}Z"
            first.setdefault(path, now)
            last[path] = now
            uses[path] = uses.get(path, 0) + 1
            rows = self.save(store, path, when=now, copied=bool(i % 3))
            expected = [entry(key(p), uses[p], first[p], last=last[p]) for p in uses]
            wanted = ET.fromstring(document(other, *expected))
            self.assertEqual(sorted(map(shape, rows)), sorted(map(shape, wanted)))

    def test_refuse_damaged_or_unrecognized_lists(self):
        for raw in (b"", b" ", b"not XML", b'<xbel version="1.0"><bookmark>',
                    b'<recent version="1.0"/>', b"<xbel/>", b'<xbel version="2.0"/>'):
            store = History(raw)
            result = Result(P, P, False, True, NOW)
            self.assertIs(finish(result, store), result)
            self.assertEqual(store.events, ["read"])
            self.assertEqual(store.data, raw)

    def test_history_io_is_best_effort(self):
        raw = document(entry(key(P), 4))
        for fail, calls in [("read", ["read"]), ("write", ["read", "write"])]:
            store = History(raw, fail)
            result = Result(P, P, True, True, NOW)
            self.assertIs(finish(result, store), result)
            self.assertEqual(store.events, calls)
            self.assertEqual(store.data, raw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
