"""Choose a print input and render any user turn."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from viewer import Photo, png


@contextmanager
def prepared(photo: Photo, turns: int, spool: Path):
    if not turns:
        yield photo.source
        return

    rows = photo.raster
    for _ in range(turns % 4):
        rows = tuple(zip(*rows[::-1]))
    with NamedTemporaryFile(dir=spool, suffix=".png") as f:
        f.write(png(rows))
        f.flush()
        yield Path(f.name)
