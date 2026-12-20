from clock import Clock
from panel import Panel
from supply import Supply

clock = Clock(1000)
pack = dict(state='discharging', percent=73, watts=12, limit='on',
            to_empty=5400, to_full=0)
supply = Supply(clock, True, pack, print)


def render(frame):
    print(clock.now, frame)


panel = Panel(supply, render)
clock.advance(1005)
supply.update(False, pack)
clock.advance(1025)
panel.close()
panel = Panel(supply, render)
clock.advance(1040)
panel.choose('performance')
