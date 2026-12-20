"""Offline signals for one shell. Times are monotonic seconds."""
from heapq import heappop, heappush
from itertools import count


class Alarm:
    def __init__(self, callback):
        self.callback = callback

    def cancel(self):
        self.callback = None


class Bridge:
    def __init__(self):
        self.now = 0
        self.events = []
        self.wakes = []
        self._jobs = []
        self._serial = count()
        self._running = None

    def at(self, deadline, callback):
        """Schedule callback() once at an absolute time. Returns an Alarm."""
        if deadline <= self.now:
            raise ValueError('use a future deadline')
        alarm = Alarm(callback)
        heappush(self._jobs, (deadline, next(self._serial), alarm))
        return alarm

    def start(self, operation, done):
        """Start 'probe' or 'recover'; done(exit_code) will run later."""
        if operation not in ('probe', 'recover'):
            raise ValueError(operation)
        if self._running is not None:
            raise RuntimeError('a helper is already running')
        self.events.append((self.now, operation))
        self._running = done

    # External event driver, not called by the guard.
    def advance(self, now):
        assert now >= self.now
        while self._jobs and self._jobs[0][0] <= now:
            self.now, _, alarm = heappop(self._jobs)
            if alarm.callback is not None:
                self.wakes.append(self.now)
                if len(self.wakes) > 100:
                    raise AssertionError('unexpected periodic work')
                alarm.callback()
        self.now = now

    def complete(self, code):
        callback, self._running = self._running, None
        if callback is None:
            raise RuntimeError('nothing is running')
        callback(code)
