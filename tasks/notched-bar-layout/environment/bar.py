from cutouts import notch


SECTIONS = ("centerBegin", "center", "centerEnd")


def layout(screen, panels, override, groups, margins, spacing):
    width = int(screen["width"] / screen["scale"])
    left, right = margins
    item_gap, section_gap = spacing
    cutout = notch(screen, panels, override)
    items = {}
    length = 0
    focus = None
    for section in SECTIONS:
        first = True
        for name, size in groups.get(section, []):
            if not size:
                continue
            if length:
                length += section_gap if first else item_gap
            if first:
                start = length
                first = False
            items[name] = length, length + size
            length += size
            if section == "center":
                focus = start + length

    if cutout is not None:
        origin = width - right - length
    else:
        preferred = (width - (focus or length)) // 2
        origin = max(left, min(preferred, width - right - length))
    return {name: (origin + a, origin + b) for name, (a, b) in items.items()}
