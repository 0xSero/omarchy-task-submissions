"""Workspace policy for the desktop hotplug hook."""

def reconcile(state, outputs, moves):
    result = {}
    for name, row in state.items():
        port = row["now"] if row["now"] in outputs else "eDP-1"
        result[name] = {"home": outputs[port], "now": port}
    for name, port in moves:
        if name in result and port in outputs and result[name]["now"] != port:
            result[name] = {"home": outputs[port], "now": port}
    return result
