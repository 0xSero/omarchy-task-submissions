"""Exercise the public handler. Only a simulated queue ever opens a job."""
from base64 import b64decode
from dataclasses import replace
from pathlib import Path
from random import Random
from struct import pack, unpack
import sys
from tempfile import TemporaryDirectory
import unittest
from zlib import crc32, decompress

sys.path.insert(0, "/app")
from panel import print_current
from viewer import Photo, View, png

# Synthetic 3x2 colour chart, encoded as four real files. The second value
# is each file's decoded RGBA, including JPEG's lossy colour changes.
CHART = {
    "AVIF": (
        (
            b"AAAAIGZ0eXBhdmlmAAAAAGF2aWZtaWYxbWlhZk1BMUIAAADrbWV0YQAAAAAAAAAhaGRscgAAAAAA"
            b"AAAAcGljdAAAAAAAAAAAAAAAAAAAAAAOcGl0bQAAAAAAAQAAAB5pbG9jAAAAAEQAAAEAAQAAAAEA"
            b"AAETAAAAPQAAAChpaW5mAAAAAAABAAAAGmluZmUCAAAAAAEAAGF2MDFDb2xvcgAAAABqaXBycAAA"
            b"AEtpcGNvAAAAFGlzcGUAAAAAAAAAAwAAAAIAAAAQcGl4aQAAAAADCAgIAAAADGF2MUOBAAwAAAAA"
            b"E2NvbHJuY2x4AAEADQAGgAAAABdpcG1hAAAAAAAAAAEAAQQBAoMEAAAARW1kYXQSAAoIGAQrRAQ0"
            b"GhAyLxPHh4ZlAYYYfhUVAAD2by2aW/iQL5oGgAWBpk8snJACpGsegf9xlLtzbFlk18z0"
        ),
        "445b0dff777043ff7e214eff0f2600ffbfb88bfff194c1ff",
    ),
    "WEBP": (
        (
            b"UklGRk4AAABXRUJQVlA4TEIAAAAvAkAAAC+gqG0bqGTLsoiObb9hUcg2ApSjOL9TP41PQds2TAF8"
            b"vkM7JPMfOArwGZKsdz5QyDYCnNo9AOd2Ef2P9QY="
        ),
        "ff0000ff00bc00ff7501ffff13171dff58f07bfffcb211ff",
    ),
    "JPEG": (
        (
            b"/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAQDAwQDAwQEAwQFBAQFBgoHBgYGBg0JCggKDw0QEA8N"
            b"Dw4RExgUERIXEg4PFRwVFxkZGxsbEBQdHx0aHxgaGxr/2wBDAQQFBQYFBgwHBwwaEQ8RGhoaGhoa"
            b"GhoaGhoaGhoaGhoaGhoaGhoaGhoaGhoaGhoaGhoaGhoaGhoaGhoaGhoaGhr/wAARCAACAAMDASIA"
            b"AhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAb/xAAcEAABBQEBAQAAAAAAAAAAAAACAAEDBAUG"
            b"EWH/xAAVAQEBAAAAAAAAAAAAAAAAAAADB//EABsRAAAHAQAAAAAAAAAAAAAAAAABAwQ0crEC/9oA"
            b"DAMBAAIRAxEAPwCt4HlcLR4Plrehi5tu1Pj0zlmmpxmZk8IeuRO3rv8AXRESNIydSwUtlFSrzhD/"
            b"2Q=="
        ),
        "3d580bff6e893cff7c1445ff102b00ffa7c275fffe96c7ff",
    ),
    "TIFF": (
        (
            b"SUkqAAgAAAAKAAABBAABAAAAAwAAAAEBBAABAAAAAgAAAAIBAwADAAAAhgAAAAMBAwABAAAAAQAA"
            b"AAYBAwABAAAAAgAAABEBBAABAAAAjAAAABUBAwABAAAAAwAAABYBBAABAAAAAgAAABcBBAABAAAA"
            b"EgAAABwBAwABAAAAAQAAAAAAAAAIAAgACAD/AAAAvAB1Af8TFx1Y8Hv8shE="
        ),
        "ff0000ff00bc00ff7501ffff13171dff58f07bfffcb211ff",
    ),
}


def chart(path, fmt):
    encoded, rgba = CHART[fmt]
    raw = bytes.fromhex(rgba)
    pixels = tuple(tuple(raw[i:i+4]) for i in range(0, len(raw), 4))
    return Photo(path, b64decode(encoded), fmt, (pixels[:3], pixels[3:]), 1)


def gradient(path, width, height, seed, orientation=1):
    rnd = Random(seed)
    rows = tuple(tuple(tuple(rnd.randbytes(4)) for _ in range(width))
                 for _ in range(height))
    # The comment in this upright original must survive byte-for-byte.
    raw = png(rows)
    block = b"tEXtComment\0camera proof " + str(seed).encode()
    meta = pack(">I", len(block) - 4) + block + pack(">I", crc32(block))
    if orientation != 1:
        # Real PNG eXIf chunk with one orientation entry in the TIFF IFD.
        tag = b"eXIfII" + pack("<HIHHHIH2xI", 42, 8, 1, 0x112, 3, 1, orientation, 0)
        meta += pack(">I", len(tag) - 4) + tag + pack(">I", crc32(tag))
    return Photo(path, raw[:33] + meta + raw[33:], "PNG", rows, orientation)


def expected(photo, turns):
    """Assign each original point its final position, without transposing rows."""
    w, h = len(photo.raster[0]), len(photo.raster)
    points = {}
    for y, row in enumerate(photo.raster):
        for x, colour in enumerate(row):
            u, v = (
                (x, y), (w-1-x, y), (w-1-x, h-1-y), (x, h-1-y),
                (y, x), (h-1-y, x), (h-1-y, w-1-x), (y, w-1-x),
            )[photo.orientation-1]
            a, b = (w, h) if photo.orientation <= 4 else (h, w)
            for _ in range(turns % 4):
                u, v, a, b = b-1-v, u, b, a
            points[u, v] = colour
    return tuple(tuple(points[x, y] for x in range(a)) for y in range(b))


def decode(data):
    """Read a noninterlaced RGBA8 PNG independently of compression and filters."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "raw or unrecognized print stream"
    cursor, payload = 8, bytearray()
    while True:
        length, kind = unpack(">I4s", data[cursor:cursor+8])
        cursor += 8
        part = data[cursor:cursor+length]
        cursor += length
        assert data[cursor:cursor+4] == pack(">I", crc32(kind + part))
        cursor += 4
        if kind == b"IHDR":
            w, h = unpack(">II", part[:8])
            assert part[8:] == bytes([8, 6, 0, 0, 0])
        elif kind == b"IDAT":
            payload.extend(part)
        elif kind == b"IEND":
            assert not length and cursor == len(data)
            break
    raw = decompress(payload)
    stride = 1 + 4*w
    assert len(raw) == stride*h
    rows = []
    prior = bytes(stride-1)
    for start in range(0, len(raw), stride):
        method = raw[start]
        row = bytearray(raw[start+1:start+stride])
        for i, residual in enumerate(row):
            a = row[i-4] if i >= 4 else 0
            b = prior[i]
            c = prior[i-4] if i >= 4 else 0
            paeth = min((a, b, c), key=lambda z: abs(a + b - c - z))
            row[i] = (residual + (0, a, b, (a+b)//2, paeth)[method]) % 256
        rows.append(tuple(tuple(row[i:i+4]) for i in range(0, len(row), 4)))
        prior = row
    return tuple(rows)


class Station:
    """Each event is explicit. The queue opens paths at completion, never earlier."""
    def __init__(self, spool):
        self.spool = spool
        self.work = []
        self.live = []
        self.notices = []
        self.prints = []
        self.calls = 0
        self.mode = "later"

    def defer(self, worker):
        self.work.append(worker)

    def submit(self, path, title, done):
        self.calls += 1
        if self.mode == "offline":
            raise OSError("queue closed")
        self.live.append((Path(path), title, done))
        if self.mode in ("inline", "decline"):
            self.finish(-1, self.mode == "inline")

    def notice(self, title, success):
        self.notices.append((title, success))

    def finish(self, index, accepted):
        path, title, done = self.live.pop(index)
        assert path.parent == self.spool and path.is_file() and not path.is_symlink(), (
            "queue needs its own readable copy", path.name
        )
        self.prints.append((title, path.read_bytes()))
        done(accepted)
        assert not path.exists(), "temporary file left after acknowledgement"


class PrintTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.spool = self.root / "queue & hold"
        self.spool.mkdir()
        self.other = self.spool / "omaview-print-other.png"
        self.other.write_bytes(b"unrelated")
        self.q = Station(self.spool)

    def settled(self):
        self.assertEqual(self.q.work, [])
        self.assertEqual(self.q.live, [])
        self.assertEqual(list(self.spool.iterdir()), [self.other])
        self.assertEqual(self.other.read_bytes(), b"unrelated")

    def send(self, photo, turns=0):
        photo.source.write_bytes(photo.encoded)
        n = self.q.calls
        print_current(View(photo, turns), self.q)
        self.assertEqual(self.q.calls, n, "submitted in the key handler")
        self.assertEqual(list(self.spool.iterdir()), [self.other])
        self.assertEqual(len(self.q.work), 1)
        self.q.work.pop()()
        self.assertEqual(self.q.calls, n+1)
        self.assertEqual(self.q.notices, [])
        self.q.finish(0, True)
        self.assertEqual(self.q.notices.pop(), (photo.source.name, True))
        self.assertFalse(self.q.notices)
        self.assertEqual(photo.source.read_bytes(), photo.encoded)
        self.settled()
        title, content = self.q.prints.pop()
        self.assertEqual(title, photo.source.name)
        return content

    def test_webp_in_png_clothing(self):
        p = chart(self.root / "way to Åre.png", "WEBP")
        self.assertEqual(decode(self.send(p)), p.raster)

    def test_other_formats_use_pixels_and_ignore_suffix(self):
        p = chart(self.root / "family.JPEG", "AVIF")
        self.assertEqual(decode(self.send(p)), p.raster)
        self.assertEqual(decode(self.send(p, -1)), expected(p, -1))

    def test_profiles_and_originals(self):
        for p in (chart(self.root / "-scan.webp", "JPEG"),
                  chart(self.root / "no suffix", "TIFF"),
                  gradient(self.root / "print.me", 4, 2, 17)):
            for turn in (0, -4, 8):
                self.assertEqual(self.send(p, turn), p.encoded)
            self.assertEqual(decode(self.send(p, 1)), expected(p, 1))

    def test_mirrors_then_manual_turns(self):
        for seed, w, h in ((11, 2, 5), (32, 1, 4), (73, 6, 3), (99, 3, 3)):
            for exif in range(1, 9):
                photo = gradient(self.root / "edited.jpg", w, h, seed + exif, exif)
                for turns in (-1, 0, 1, 6):
                    self.assertEqual(decode(self.send(photo, turns)), expected(photo, turns),
                                     (w, h, exif, turns))

    def test_navigate_overwrite_close_and_finish_out_of_order(self):
        # Two directories, one basename. Rewind to the first photo but turn
        # it differently. All views and source paths are stale at dispatch.
        name = "Map (final).png"
        a = self.root / name
        (self.root / "archive").mkdir()
        b = self.root / "archive" / name
        first = chart(a, "WEBP")
        second = gradient(b, 4, 3, 77)
        for seed in (28, 42, 79, 133):
            rnd = Random(seed)
            q = self.q = Station(self.spool)
            a.write_bytes(first.encoded)
            b.write_bytes(second.encoded)
            view = View(first)
            events = [(first, 0), (second, 0), (first, 3), (second, 1)]
            for view.photo, view.turns in events:
                print_current(view, q)
            self.assertEqual((len(q.work), q.calls, q.notices), (4, 0, []))
            view.photo = None if seed % 2 else chart(self.root / 'later.avif', 'AVIF')
            a.unlink()
            b.write_bytes(b"new file, same pathname")
            workers, q.work = q.work, []
            order = rnd.sample(range(4), 4)
            for i in order:
                workers[i]()
            paths = [entry[0] for entry in q.live]
            self.assertEqual((q.calls, len(set(paths))), (4, 4))
            self.assertEqual(q.notices, [])
            while order:
                index = rnd.randrange(len(order))
                i = order.pop(index)
                photo, turns = events[i]
                accepted = i != 2
                q.finish(index, accepted)
                title, data = q.prints.pop()
                self.assertEqual(title, name)
                self.assertEqual(q.notices, [(name, accepted)])
                q.notices.clear()
                if i == 1:
                    self.assertEqual(data, second.encoded)
                else:
                    self.assertEqual(decode(data), expected(photo, turns))
                self.assertEqual(set(self.spool.iterdir()), {self.other, *(p for p, _, _ in q.live)})
            self.assertFalse(a.exists())
            self.assertEqual(b.read_bytes(), b"new file, same pathname")
            self.settled()

    def test_two_live_titles_and_a_failed_dispatch(self):
        # A title taken from the current view instead of from the press is
        # undetectable when names are identical, so use distinct names here.
        x = chart(self.root / "-look here.webp", "WEBP")
        y = chart(self.root / "封面.tif", "TIFF")
        x.source.write_bytes(x.encoded)
        y.source.write_bytes(y.encoded)
        view = View(x, 1)
        print_current(view, self.q)
        view.photo, view.turns = y, 0
        print_current(view, self.q)
        self.q.work.pop(1)()
        self.q.mode = "offline"
        self.q.work.pop(0)()
        self.assertEqual(self.q.notices, [(x.source.name, False)])
        self.q.finish(0, True)
        self.assertEqual(self.q.notices, [(x.source.name, False), (y.source.name, True)])
        self.assertEqual(self.q.prints, [(y.source.name, y.encoded)])
        self.assertEqual(x.source.read_bytes(), x.encoded)
        self.assertEqual(y.source.read_bytes(), y.encoded)
        self.settled()

    def test_rejected_inline(self):
        photo = gradient(self.root / "framed.png", 2, 3, 48)
        photo.source.write_bytes(photo.encoded)
        self.q.mode = "decline"
        print_current(View(photo, -1), self.q)
        self.q.work.pop()()
        self.assertEqual(self.q.calls, 1)
        self.assertEqual(self.q.notices, [("framed.png", False)])
        self.assertEqual(decode(self.q.prints[0][1]), expected(photo, -1))
        self.settled()

    def test_inline_response_and_failures(self):
        q = self.q
        print_current(View(None), q)
        self.settled()
        self.assertEqual((q.calls, q.notices), (0, []))
        p = chart(self.root / "Lake.webp", "WEBP")
        p.source.write_bytes(p.encoded)
        for mode, photo in [("offline", p), ("inline", p), ("missing", replace(p, raster=()))]:
            q.mode = mode
            n = q.calls
            print_current(View(photo), q)
            self.assertEqual(q.notices, [])
            q.work.pop()()
            self.assertEqual(q.calls - n, int(mode != "missing"))
            self.assertEqual(q.notices, [("Lake.webp", mode == "inline")])
            q.notices.clear()
            self.settled()
        self.assertEqual(len(q.prints), 1)
        self.assertEqual(decode(q.prints[0][1]), p.raster)
        self.assertEqual(p.source.read_bytes(), p.encoded)

    def test_spool_unusable(self):
        photo = gradient(self.root / "Cover.png", 2, 2, 99)
        photo.source.write_bytes(photo.encoded)
        q = Station(self.other)  # a regular file, not a directory
        print_current(View(photo, 1), q)
        q.work.pop()()
        self.assertEqual(q.notices, [("Cover.png", False)])
        self.assertEqual(q.calls, 0)
        self.settled()


if __name__ == "__main__":
    unittest.main(verbosity=2)
