from bridge import Bridge
from guard import Guard


if __name__ == '__main__':
    bridge = Bridge()
    guard = Guard(bridge)
    guard.screens(['DP-1'])
    bridge.advance(4)
    guard.screens([''])
    bridge.advance(5)
    guard.screens(['DP-2'])
    bridge.advance(16)
    if bridge.events:
        bridge.complete(124)  # compositor probe timed out
    bridge.advance(26)
    print('Expected two probes, no recovery:', bridge.events)
