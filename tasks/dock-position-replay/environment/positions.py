def positions(settings):
    saved = {}
    for row in settings.splitlines():
        if not row:
            continue
        mode, pos, scale, transform, key = row.split("\t")
        if pos:
            saved[key] = tuple(map(int, pos.split("x")))
    return saved
