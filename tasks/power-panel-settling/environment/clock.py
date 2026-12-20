from heapq import heappop, heappush
from itertools import count


class Alarm:
    def __init__(self, callback):
        self.callback = callback

    def cancel(self):
        self.callback = None


class Clock:
    """Monotonic seconds. Advancing runs due callbacks before returning."""

    def __init__(self, start=0):
        self.now = start
        self._queue = []
        self._order = count()

    def call_at(self, when, callback):
        if when <= self.now:
            raise ValueError('alarms must be in the future')
        alarm = Alarm(callback)
        heappush(self._queue, (when, next(self._order), alarm))
        return alarm

    def advance(self, when):
        assert when >= self.now
        while self._queue and self._queue[0][0] <= when:
            self.now, _, alarm = heappop(self._queue)
            if alarm.callback:
                alarm.callback()
        self.now = when
