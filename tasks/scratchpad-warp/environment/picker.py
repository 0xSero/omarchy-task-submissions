"""The hint under the cursor is also the crop taken by Return."""


def pick(boxes, point):
    px, py = point
    for box in boxes:
        x, y, w, h = box
        if x <= px < x + w and y <= py < y + h:
            return box
    return None


def hop(boxes, point, step):
    order = sorted(boxes, key=lambda b: (b[1], b[0], b[2], b[3]))
    if not order:
        return None
    current = pick(boxes, point)
    if current is None:
        start = -1 if step == 1 else 0
    else:
        start = order.index(current)
    for index in range(1, len(order) + 1):
        box = order[(start + step * index) % len(order)]
        x, y, w, h = box
        for u, v in ((4, 4), (2, 2), (6, 2), (2, 6), (6, 6)):
            candidate = x + w * u // 8, y + h * v // 8
            if pick(boxes, candidate) == box:
                return candidate
    return None
