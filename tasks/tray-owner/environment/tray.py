def replay(events):
    actions = []
    owner = None
    live = {}
    for kind, name, *rest in events:
        if kind == "login":
            if name not in live:
                actions.append(("start", name))
        elif kind == "owner":
            owner = name
        elif kind == "lost":
            owner = None
        elif kind == "live":
            live[name] = rest[0]
            if owner:
                actions.append(("register", name, rest[0], owner))
        elif kind == "exit":
            live.pop(name, None)
    return actions
