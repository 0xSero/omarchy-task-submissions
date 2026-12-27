#!/bin/bash
set -eu
cat > /app/bridge.py <<'PY'
"""Keep the XKB cycle, the typing preference and the shortcut group distinct."""

from seat import fields, shortcut_capable


def keys(layouts, variants):
    result = layouts.split(",")
    for i, variant in enumerate(variants.split(",")):
        if variant:
            result[i] += ":" + variant
    return result


def read_selection(seat):
    current = keys(*seat.live())
    config = fields(seat.read())
    target = config.get("XKBDEFAULT")
    if target in current and "XKBLAYOUT" in config:
        stored = keys(config["XKBLAYOUT"], config.get("XKBVARIANT", ""))
        if current == stored:
            return current, current.index(target)
    return current, None


def picker(seat):
    current, first = read_selection(seat)
    return current[first:] + current[:first] if first is not None else current


def indices(seat):
    current = keys(*seat.live())
    return {row["name"]: row["active_layout_index"] for row in seat.devices()
            if row["active_layout_index"] is not None
            and keys(row["layout"], row["variant"]) == current}


def apply(seat, targets):
    for name, old in indices(seat).items():
        if name in targets and old != targets[name]:
            seat.switch(name, targets[name])


def select(seat, index):
    apply(seat, dict.fromkeys(indices(seat), index))


def save(seat, selected):
    start = next((i for i, token in enumerate(selected) if shortcut_capable(token)), None)
    if start is None:
        order = ["us", *selected]
    else:
        order = selected[start:] + selected[:start]
    first = order.index(selected[0])
    names, variants = zip(*[(t.partition(":")[0], t.partition(":")[2]) for t in order])
    text = f"XKBLAYOUT={','.join(names)}\nXKBVARIANT={','.join(variants)}\n"
    if first:
        text += f"XKBDEFAULT={selected[0]}\n"

    old_text, old_group, old_indices = seat.read(), seat.group(), indices(seat)
    try:
        seat.write(text)
        seat.reload()
        if keys(*seat.live()) != order:
            raise RuntimeError("Another configuration took precedence")
        seat.set_group(order[0])
        if seat.group() != order[0]:
            raise RuntimeError("Input group refused the selection")
        select(seat, first)
    except RuntimeError:
        seat.write(old_text)
        seat.reload()
        if seat.group() != old_group:
            seat.set_group(old_group)
        apply(seat, old_indices)
        raise


def on_session(seat, event):
    if event == "login":
        _, index = read_selection(seat)
        if index is not None:
            select(seat, index)
PY
