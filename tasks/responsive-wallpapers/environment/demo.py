import struct
from pathlib import Path
from tempfile import TemporaryDirectory

from catalog import choices
from wallpaper import Wallpaper


def gif(path, width, height):
    # A single indexed pixel on a logical canvas of the requested size.
    path.write_bytes(b'GIF89a' + struct.pack('<HH', width, height)
                     + b'\x80\x00\x00\x12\x34\x56\xff\xff\xff'
                     + b',\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;')


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        gif(folder / 'dunes.gif', 16, 9)
        gif(folder / 'dunes@tall.gif', 9, 16)
        current = folder / 'current'
        current.symlink_to('dunes.gif')
        print('picker:', choices(folder))
        scene = Wallpaper(current, lambda frame: frame.path.name)
        print(scene.plan({'laptop': (1920, 1080), 'desk': (1080, 1920)}, {}))
