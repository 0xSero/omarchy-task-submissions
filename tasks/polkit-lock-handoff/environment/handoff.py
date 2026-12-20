"""Desktop approval panel. The host supplies lock observations and request tickets."""


class Desktop:
    def __init__(self):
        self.locked = False
        self.stop = None
        self.active = None
        self.edited = self.retry = False

    def bind(self, service):
        if self.stop is not None:
            self.stop()
        self.stop = service.watch(self._report) if service is not None else None

    def _report(self, state):
        self.locked = state == "locked"

    def dialog(self):
        visible = self.active is not None and not self.locked
        return (self.active.title if visible else None, self.edited, self.retry)

    def edit(self):
        if self.active is not None:
            self.edited = True
            self.retry = False

    def request(self, ticket):
        if self.locked:
            ticket.finish("cancelled")
            return
        self.active = ticket
        self.edited = self.retry = False
        ticket.listen(self._result)

    def _result(self, outcome):
        if self.active is None:
            return
        if outcome == "retry":
            self.edited = False
            self.retry = True
        else:
            self._end(outcome)

    def dismiss(self):
        self._end("cancelled")

    def _end(self, outcome):
        if self.active is not None:
            self.active.finish(outcome)
            self.active = None
            self.edited = self.retry = False
