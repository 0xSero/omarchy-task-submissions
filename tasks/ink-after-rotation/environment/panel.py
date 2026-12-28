"""Output selection and mapping from sensor to desktop."""
def select(outputs, connector):
    for row in outputs:
        if row["name"] == connector:
            return row
    return next((row for row in outputs if row.get("focused")), None)


def project(output, bounds, x, y):
    left, right, top, bottom = bounds
    width, height = output["width"], output["height"]
    u = max(0, min(1, (x - left) / (right - left)))
    v = max(0, min(1, (y - top) / (bottom - top)))
    return (output["x"] + min(width - 1, int(u * width)),
            output["y"] + min(height - 1, int(v * height)))
