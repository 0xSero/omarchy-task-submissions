"""The socket reader supplies the cumulative history on each poll."""


def _slot(number):
    return (number - 1) % 10 + 1


class Lesson:
    def __init__(self, route, active, clients, history):
        self.targets = (_slot(route["away"]), _slot(route["home"]))
        self.closable = {
            c["address"] for c in clients if c["workspace"]["id"] == active["id"]
        }
        self.phase = "close"
        self.cursor = len(history)

    def _matches(self, line):
        event, _, payload = line.partition(">>")
        if self.phase == "close":
            return event == "closewindow" and "0x" + payload in self.closable
        if self.phase == "move" and event == "movewindowv2":
            return _slot(int(payload.split(",")[1])) == self.targets[0]
        if self.phase == "back" and event == "workspacev2":
            return _slot(int(payload.split(",")[0])) == self.targets[1]
        return False

    def poll(self, history):
        while self.cursor < len(history):
            line = history[self.cursor]
            self.cursor += 1
            if self._matches(line):
                self.phase = {"close": "move", "move": "back", "back": "done"}[self.phase]
        return self.phase
