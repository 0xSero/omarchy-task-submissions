from snapshot import Device
from watcher import Watcher


def reload(name):
    print('reload', name)
    return 0


if __name__ == '__main__':
    service = Watcher(reload, print)
    devices = {
        'station': Device('phy1', 'Interface station\n\ttype managed', 'Not connected.'),
        'hotspot': Device('phy2', 'Interface hotspot\n\ttype AP', 'Not connected.'),
        'spare': Device('phy3', None, None, blocked=True),
    }
    status = 'station:wifi:connected\nhotspot:wifi:connected\nspare:wifi:unavailable'
    for now in (0, 15, 30):
        service.poll(now, 'enabled', status, devices)
    print('Expected: reload station, then phy1 reloaded, once.')
