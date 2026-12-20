import os
import struct
import sys
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, '/app')
from catalog import choices
from demo import gif
from media import Frame, revision
from wallpaper import Wallpaper


def png(path, w, h):
    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data
                + struct.pack('>I', zlib.crc32(kind + data)))
    header = struct.pack('>IIBBBBB', w, h, 8, 0, 0, 0, 0)
    rows = (b'\x00' + b'\x45' * w) * h
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
                     + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def cases(root):
    folder = root / 'Sea Glass'
    folder.mkdir()
    base = folder / '1.cloud bank.PNG'
    wide = folder / '1.cloud bank@tall.gif'
    tall = folder / '1.cloud bank@wide.png'
    png(base, 16, 9)
    gif(wide, 32, 9)
    png(tall, 9, 16)
    png(folder / '1.cloud bank@.png', 1, 1)
    png(folder / '1.cloud banks@wide.png', 6, 1)
    png(folder / '.hidden.png', 2, 1)
    png(folder / '1.cloud bank@bad.dat', 6, 1)
    gif(folder / 'Other.GIF', 9, 9)
    (folder / '1.cloud bank@zero.gif').write_bytes(b'GIF89a\x01\x00\x00\x00')
    (folder / '1.cloud bank@corrupt.png').write_bytes(b'bad')
    (folder / 'folder.png').mkdir()
    meta = folder / 'backgrounds.toml'
    meta.write_text('''[defaults]
fill = "fit"
focal = "0.2 0.8"
fill_color = "accent"
["1.cloud bank"]
focal = "1 0.25"
["1.cloud bank@wide"]
fill = "tile"
''')
    current = root / 'current'
    current.symlink_to(base.relative_to(root))
    assert choices(folder) == [base.name, 'Other.GIF'], choices(folder)
    calls = []

    def sampler(frame):
        calls.append(frame)
        return len(calls)

    scene = Wallpaper(current, sampler)
    palette = {'accent': '#AbC123', 'background': '#010101'}
    sizes = {'desk': (5120, 1440), 'copy': (5120, 1440), 'side': (900, 1600),
             'panel': (1920, 1080), 'projector': (1280, 720)}
    original = sizes.copy(), palette.copy()
    frames = scene.plan(sizes, palette)
    assert (sizes, palette) == original
    assert set(frames) == set(sizes)
    for name, path in zip(sizes, [wide, wide, tall, base, base]):
        frame, tone = frames[name]
        assert frame == Frame(path, sizes[name], 'fit', (1, 0.25), '#AbC123'), frame
        assert calls[tone - 1] == frame
    assert frames['copy'] == frames['desk'] and len(calls) == 4, calls
    assert scene.plan({'renamed': sizes['desk']}, palette)['renamed'] == frames['desk']
    assert len(calls) == 4, 'renaming a connector resampled a clone'
    one = {'renamed': sizes['desk']}
    def refresh(path, count, fill='fit', focal=(1, 0.25), color='#AbC123'):
        frame, tone = scene.plan(one, palette)['renamed']
        assert frame == Frame(path, one['renamed'], fill, focal, color), frame
        assert tone == count and len(calls) == count, (tone, count, calls)
        assert calls[-1] == frame

    before = revision(wide)
    replacement = root / 'new.gif'
    gif(replacement, 64, 18)
    os.utime(replacement, ns=(before[-1], before[-1]))
    replacement.replace(wide)
    refresh(wide, 5)
    palette['accent'] = '#654321'
    refresh(wide, 6, color='#654321')
    meta.write_text('[defaults]\nfill="tile"\nfill_color="#F1F2F3"\nfocal=".1 .4"\n')
    refresh(wide, 7, 'tile', (0.1, 0.4), '#F1F2F3')
    meta.write_text(meta.read_text() + '# comment only\n')
    refresh(wide, 7, 'tile', (0.1, 0.4), '#F1F2F3')
    meta.write_text('''[defaults]
fill="fit"
focal="1 1"
["1.cloud bank"]
fill=["tile"]
focal="nan 0"
fill_color="absent"
''')
    refresh(wide, 8, 'crop', (0.5, 0.5), '#010101')
    wide.unlink()
    palette['background'] = '#bad'
    meta.write_text('[broken')
    refresh(base, 9, 'crop', (0.5, 0.5), '#000000')
    assert os.readlink(current) == str(base.relative_to(root))
    other = root / 'Other'
    other.mkdir()
    png(other / base.name, 8, 1)
    current.unlink()
    current.symlink_to((other / base.name).relative_to(root))
    refresh(other / base.name, 10, 'crop', (0.5, 0.5), '#000000')
    assert scene.plan({}, palette) == {} and len(calls) == 10


def proportions(root):
    base = root / 'sky.png'
    link = root / 'selected'
    link.symlink_to(base.name)
    a, b = root / 'sky@a.png', root / 'sky@b.gif'
    gif(b, 1, 1)
    png(a, 3, 3)
    png(base, 4, 1)
    scene = Wallpaper(link, lambda frame: frame.path.name)

    def check(size, expected):
        frame, tone = scene.plan({'screen': size}, {})['screen']
        assert frame.path == expected and tone == expected.name, (frame, expected)

    for scale in (1, 7, 1080, 2003):
        check((2 * scale, scale), base)  # exact multiplicative tie, not additive
        check((2 * scale - 1, scale), a)
        check((2 * scale + 1, scale), base)
    base.write_bytes(b'not yet downloaded')
    check((1, 1), base)
    png(base, 1, 1)
    gif(b, 3, 1)
    check((18, 10), b)
    check((10, 18), base)


with TemporaryDirectory() as tmp:
    cases(Path(tmp))
    proportions(Path(tmp))
