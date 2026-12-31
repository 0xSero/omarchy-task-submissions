"""The shell's file inventory and on-disk TSV contract, shared with the preloader."""
import hashlib
import json
import os
from pathlib import Path
import tempfile


def key(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


class Catalog:
    def __init__(self, directory):
        cache = os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")
        self.cache = Path(cache) / "omarchy" / "image-selector"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.entries = []
        for path in sorted(Path(directory).absolute().glob("*.png")):
            stat = path.stat()
            self.entries.append((str(path), stat.st_size, stat.st_mtime_ns))
        self.path = self.cache / (key(self.entries) + ".rows")

    def read(self):
        try:
            return [tuple(line.split("\t")) for line in self.path.read_text().splitlines()]
        except FileNotFoundError:
            return None

    def build(self):
        return [(e[0], str(self.cache / (key(e) + ".jpg"))) for e in self.entries]

    def publish(self, rows):
        with tempfile.NamedTemporaryFile("w", dir=self.cache, delete=False) as f:
            for image, thumb in rows:
                print(image, thumb, sep="\t", file=f)
        os.replace(f.name, self.path)
