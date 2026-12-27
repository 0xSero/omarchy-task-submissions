"""The three callbacks used by the keyboard picker and session hooks."""

from seat import shortcut_capable


def picker(seat):
    names, variants = seat.live()
    slots = variants.split(",")
    return [name + (":" + slots[i] if i < len(slots) and slots[i] else "")
            for i, name in enumerate(names.split(","))]


def save(seat, selected):
    order = list(selected)
    if not shortcut_capable(order[0]):
        order.insert(0, "us")
    names = ",".join(item.partition(":")[0] for item in order)
    variants = ",".join(item.partition(":")[2] for item in order)
    before, group = seat.read(), seat.group()
    seat.write(f"XKBLAYOUT={names}\nXKBVARIANT={variants}\n")
    seat.reload()
    seat.set_group(order[0])
    if seat.group() != order[0]:
        seat.write(before)
        seat.reload()
        seat.set_group(group)
        raise RuntimeError("Keyboard update refused")


def on_session(seat, event):
    # Group zero used to double as the typing preference.
    if event == "login":
        for row in seat.devices():
            if row["active_layout_index"]:
                seat.switch(row["name"], 0)
