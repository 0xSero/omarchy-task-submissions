import json
import sys
from uplink import select


def reconcile(state, event):
    dev, clients = select(event)
    if event["enabled"] and dev:
        state["saved"] = state["forwarding"]
        state["forwarding"] = True
        for address in clients:
            state["rules"].append(dict(owner="lens", source=address,
                                       ingress=dev, egress=dev, masquerade=True))
    else:
        state.update(forwarding=False, saved=None, rules=[])
    return state


if __name__ == "__main__":
    state, *events = json.load(sys.stdin)
    results = []
    for event in events:
        state = reconcile(state, event)
        results.append(state)
    print(json.dumps(results))
