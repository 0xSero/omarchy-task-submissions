"""Offline boundary: image geometry, file revisions and the renderer's input."""
import struct
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Frame:
    path: Path
    size: tuple[int, int]
    fill: str
    focal: tuple[float, float]
    color: str


def dimensions(path):
    with path.open('rb') as stream:
        header = stream.read(24)
    if header.startswith(b'\x89PNG\r\n\x1a\n') and len(header) == 24 and header[12:16] == b'IHDR':
        size = struct.unpack('>II', header[16:24])
    elif header.startswith((b'GIF87a', b'GIF89a')) and len(header) >= 10:
        size = struct.unpack('<HH', header[6:10])
    else:
        return None
    return size if min(size) > 0 else None


def revision(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
