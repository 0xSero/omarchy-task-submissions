"""Plan a hook pack upgrade for ~/.config/omarchy/hooks/post-update.d."""
import json


def build_plan(hooks, receipt, incoming):
    previous = json.loads(receipt.read_text())
    actions = []
    for ident, (name, text) in incoming.items():
        actions.append(("write", name, text.encode(), 0o755))
        if ident in previous and previous[ident][0] != name:
            actions.append(("unlink", previous[ident][0], None, None))
    for ident in sorted(previous.keys() - incoming.keys()):
        actions.append(("unlink", previous[ident][0], None, None))
    return actions
