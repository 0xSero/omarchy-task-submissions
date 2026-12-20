from media import dimensions


def images(folder):
    return sorted(p for p in folder.iterdir()
                  if not p.name.startswith('.') and p.is_file()
                  and p.suffix.lower() in {'.png', '.gif'})


def choices(folder):
    return [p.name for p in images(folder)]


def select(base, size):
    return base
