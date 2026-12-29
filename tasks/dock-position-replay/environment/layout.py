from positions import positions


def plan(monitors, identities, settings):
    saved = positions(settings)
    moves = []
    for output in monitors:
        if output.get("disabled") or output.get("mirrorOf", "none") != "none":
            continue
        name = output["name"]
        current = output["x"], output["y"]
        target = saved.get(name, current)
        if target != current:
            moves.append((name, *target))
    return moves
