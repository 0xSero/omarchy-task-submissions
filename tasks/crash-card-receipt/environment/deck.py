"""The shell receives a read-only snapshot. Numbers are D-Bus ids, not slots."""


def query(method, number, state):
    if method == "count":
        return str(len(state["visible"]))
    return "unknown"
