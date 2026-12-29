"""The parts of the viewer and queue outside the two editable modules."""
from dataclasses import dataclass
from pathlib import Path
from struct import pack
from typing import Callable, Protocol
from zlib import compress, crc32

Pixel = tuple[int, int, int, int]
Raster = tuple[tuple[Pixel, ...], ...]


@dataclass(frozen=True)
class Photo:
    """An immutable decoder result. Holding a reference keeps the image alive."""

    source: Path
    encoded: bytes
    format: str  # canonical uppercase decoder name, e.g. JPEG or WEBP
    raster: Raster  # file order, before EXIF, top row first, 8-bit RGBA
    orientation: int  # EXIF 1..8


@dataclass
class View:
    photo: Photo | None
    turns: int = 0  # signed clockwise quarter turns after EXIF


class Station(Protocol):
    spool: Path

    def defer(self, worker: Callable[[], None]) -> None:
        """Run this later. Single-threaded callbacks, no promise of FIFO."""

    def submit(self, path: Path, title: str, done: Callable[[bool], None]) -> None:
        """Consume the file by the time done is called, possibly inline.

        Calls done once or raises OSError without calling it. False means the
        spooler declined the job. Returning normally is not an acknowledgement.
        """

    def notice(self, title: str, success: bool) -> None:
        """Tell the user the final outcome."""


def png(rows: Raster) -> bytes:
    """Encode a raster to PNG. A missing full-size raster cannot be rendered."""
    if not rows or not rows[0]:
        raise ValueError("no full-size pixels")
    w = len(rows[0])
    if any(len(row) != w for row in rows):
        raise ValueError("incomplete image")

    def chunk(kind, data):
        return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))

    scan = b"".join(b"\0" + bytes(v for px in row for v in px) for row in rows)
    header = pack(">2I5B", w, len(rows), 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", compress(scan)) + chunk(b"IEND", b""))
