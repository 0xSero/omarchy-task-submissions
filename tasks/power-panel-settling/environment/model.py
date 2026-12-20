def threshold(device, fresh):
    if device['state'] == 'pending':
        return True
    if device['state'] == 'full':
        return device['percent'] < 99
    return (device['state'] == 'charging' and device['percent'] < 99
            and device['limit'] == 'on' and fresh
            and (device['watts'] <= 0.2 or device['to_full'] >= 28800))


def view(device, draining, fresh):
    if not device:
        return ('none', '', None)
    if draining:
        return ('discharging', 'battery', device['to_empty'])
    if threshold(device, fresh):
        return ('threshold', 'battery', None)
    if device['percent'] == 100:
        return ('full', 'full', None)
    return ('charging', 'bolt', device['to_full'])
