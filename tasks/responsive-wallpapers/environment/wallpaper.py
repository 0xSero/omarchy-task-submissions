import tomllib

from catalog import select
from media import Frame


class Wallpaper:
    def __init__(self, current, sample):
        self.current = current
        self.sample = sample
        self.cache = {}

    def plan(self, outputs, palette):
        base = self.current.resolve()
        file = base.parent / 'backgrounds.toml'
        doc = tomllib.loads(file.read_text()) if file.exists() else {}
        result = {}
        for name, size in outputs.items():
            image = select(base, size)
            options = doc.get(image.stem, doc.get('defaults', {}))
            frame = Frame(image, size, options.get('fill', 'crop'),
                          (0.5, 0.5), palette.get('background', '#000000'))
            if name not in self.cache:
                self.cache[name] = self.sample(frame)
            result[name] = frame, self.cache[name]
        return result
