def suspects(radio, status, devices):
    if radio != 'enabled' or any(d.blocked for d in devices.values()):
        return []
    stuck = []
    for row in (status or '').splitlines():
        name, kind, state = row.split(':')
        if kind != 'wifi' or name not in devices:
            continue
        if state == 'unavailable' or (state == 'connected' and not (devices[name].link or '').startswith('Connected ')):
            stuck.append(name)
    return stuck
