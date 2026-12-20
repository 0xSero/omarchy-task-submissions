import sys

sys.path.insert(0, "/app")
from handoff import Desktop

CLOSED = (None, False, False)


class Lock:
    def __init__(self, initial=None, during_watch=None):
        self.initial = initial
        self.during_watch = during_watch
        self.reports = []
        self.stops = []

    def watch(self, report):
        self.reports.append(report)
        if self.initial:
            report(self.initial)
        if self.during_watch:
            self.during_watch()

        def stop():
            self.stops.append(report)
            report("unlocked")  # A final event already in transit.

        return stop


class Ticket:
    def __init__(self, title="Export", on_finish=None, immediate=None):
        self.title = title
        self.on_finish = on_finish
        self.immediate = immediate
        self.result = self.outcome = None

    def listen(self, result):
        assert self.result is None and self.outcome is None, "restarted a ticket"
        self.result = result
        if self.immediate:
            result(self.immediate)

    def finish(self, outcome):
        assert self.outcome is None, "finished a ticket twice"
        self.outcome = outcome
        if self.on_finish:
            self.on_finish()


def online():
    desk, lock = Desktop(), Lock("clear")
    desk.bind(lock)
    return desk, lock.reports[0]


def show(desk, **opts):
    item = Ticket(**opts)
    desk.request(item)
    assert item.outcome is None and callable(item.result), "fresh request not started"
    assert desk.dialog() == (item.title, False, False), "dirty or missing dialog"
    return item


def blocked(desk):
    item = Ticket()
    desk.request(item)
    assert item.outcome == "cancelled" and item.result is None, "started or retained a blocked request"
    desk.edit()
    assert desk.dialog() == CLOSED, "blocked dialog still holds state"


def lock_cycle(signal):
    desk, report = online()
    old = show(desk)
    desk.edit()
    report(signal)
    assert old.outcome == "cancelled" and desk.dialog() == CLOSED, f"prompt survived {signal}"
    blocked(desk)
    report("unknown")
    report("clear")
    blocked(desk)
    old.result("approved")
    report("unlocked")
    assert desk.dialog() == CLOSED, "old dialog returned after unlocking"
    fresh = show(desk)
    desk.edit()
    old.result("retry")
    old.result("approved")
    assert fresh.outcome is None and desk.dialog() == (fresh.title, True, False), "late result crossed attempts"
    fresh.result("approved")
    assert fresh.outcome == "approved" and desk.dialog() == CLOSED


def discovery():
    desk, service = Desktop(), Lock()
    blocked(desk)
    desk.bind(service)
    obsolete = service.reports[0]
    blocked(desk)
    obsolete("clear")
    first = show(desk)
    desk.bind(service)
    assert first.outcome == "cancelled" and service.stops == [obsolete]
    current = service.reports[1]
    obsolete("unlocked")
    blocked(desk)
    current("unlocked")
    active = show(desk)
    obsolete("intent")
    assert active.outcome is None and desk.dialog()[0] == active.title
    current("unknown")
    assert active.outcome == "cancelled"
    blocked(desk)
    current("clear")
    live = show(desk)
    desk.bind(None)
    assert live.outcome == "cancelled" and service.stops == [obsolete, current]
    current("unlocked")
    blocked(desk)

    desk.bind(Lock("intent"))
    replacement = Lock("clear")
    desk.bind(replacement)
    blocked(desk)
    replacement.reports[0]("unlocked")
    show(desk)


def ordinary():
    desk, report = online()
    item = show(desk, title="Print")
    desk.edit()
    item.result("retry")
    report("clear")
    assert desk.dialog() == ("Print", False, True)
    desk.edit()
    report("unlocked")
    assert desk.dialog() == ("Print", True, False)
    desk.dismiss()
    desk.dismiss()
    item.result("approved")
    assert item.outcome == "cancelled" and desk.dialog() == CLOSED
    instant = Ticket(immediate="declined")
    desk.request(instant)
    assert instant.outcome == "declined" and desk.dialog() == CLOSED


def overlap():
    desk, _ = online()
    first = show(desk)
    first.result("retry")
    second = Ticket(title="Share")
    desk.request(second)
    assert first.outcome == second.outcome == "cancelled" and second.result is None
    assert desk.dialog() == CLOSED
    again = show(desk, title="Share")
    first.result("approved")
    assert again.outcome is None
    again.result("approved")
    assert again.outcome == "approved" and desk.dialog() == CLOSED


def synchronous_finish():
    desk, report = online()

    def reenter():
        assert desk.dialog() == CLOSED, "cancellation called out before retiring the dialog"
        old.result("approved")
        blocked(desk)
        report("unlocked")
        show(desk, title="Send", on_finish=lambda: show(desk, title="Next"))
        desk.edit()

    old = show(desk, on_finish=reenter)
    desk.edit()
    report("intent")
    assert old.outcome == "cancelled" and desk.dialog() == ("Send", True, False)
    desk.dismiss()
    assert desk.dialog() == ("Next", False, False), "outer cleanup erased a nested request"


def nested_binding():
    desk, current = Desktop(), Lock("clear")
    interim = Lock("clear", during_watch=lambda: desk.bind(current))
    desk.bind(interim)
    assert interim.stops == interim.reports and len(interim.stops) == 1, "leaked a superseded watch"
    interim.reports[0]("locked")
    final = Lock("clear")

    def switch():
        blocked(desk)
        desk.bind(final)
        show(desk, title="Label")

    ticket = show(desk, on_finish=switch)
    desk.bind(None)
    assert ticket.outcome == "cancelled" and current.stops == current.reports
    assert desk.dialog() == ("Label", False, False)
    final.reports[0]("intent")
    blocked(desk)
    desk.bind(None)
    assert final.stops == final.reports, "lost the nested watch's stop function"


for signal in ("intent", "locked", "stranded"):
    lock_cycle(signal)
discovery()
ordinary()
overlap()
synchronous_finish()
nested_binding()
