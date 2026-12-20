"""Window hints from a frozen pair of Hyprland-style snapshots."""


def rectangles(monitors, clients):
    active = {m["activeWorkspace"]["id"] for m in monitors if m.get("mirrorOf") in (None, "none")}
    hints = []
    for client in clients:
        if client["workspace"]["id"] not in active or client.get("hidden"):
            continue
        box = (*client["at"], *client["size"])
        if min(box[2:]) > 0 and box not in hints:
            hints.append(box)
    return hints
