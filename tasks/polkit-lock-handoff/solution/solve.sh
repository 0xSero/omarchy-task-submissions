#!/bin/bash
set -eu
cd /app
cat > handoff.py <<'PY'
"""Desktop approval panel. The host supplies lock observations and request tickets."""


class Desktop:
    def __init__(self):
        self.ready = False
        self.must_unlock = False
        self.binding = None
        self.stop = None
        self.active = None
        self.edited = self.retry = False

    def bind(self, service):
        # Invalidate the observation before either old participant can call back.
        binding = self.binding = object()
        old_stop, self.stop = self.stop, None
        self.ready = False
        self.dismiss()
        if old_stop is not None:
            old_stop()
        if service is None or self.binding is not binding:
            return

        def report(state):
            if self.binding is not binding:
                return
            if state in ("intent", "locked", "stranded"):
                self.must_unlock = True
            elif state == "unlocked":
                self.must_unlock = False
            self.ready = state in ("clear", "unlocked") and not self.must_unlock
            if not self.ready:
                self.dismiss()

        stop = service.watch(report)
        if self.binding is binding:
            self.stop = stop
        else:
            stop()

    def dialog(self):
        title = self.active.title if self.active is not None else None
        return (title, self.edited, self.retry)

    def edit(self):
        if self.active is not None:
            self.edited = True
            self.retry = False

    def request(self, ticket):
        if not self.ready or self.active is not None:
            self.dismiss()
            ticket.finish("cancelled")
            return

        def result(outcome):
            if self.active is not ticket:
                return
            if outcome == "retry":
                self.edited = False
                self.retry = True
            else:
                self._end(outcome)

        self.active = ticket
        ticket.listen(result)

    def dismiss(self):
        self._end("cancelled")

    def _end(self, outcome):
        ticket, self.active = self.active, None
        self.edited = self.retry = False
        if ticket is not None:
            ticket.finish(outcome)
PY
