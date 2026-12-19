"""One isolated candidate invocation. Only the parent decides whether it passed."""
import json
from pathlib import Path
import sys


def main():
    nonce, operation, args = json.loads(sys.stdin.readline())

    def emit(*values):
        print(json.dumps([nonce, *values]), flush=True)

    def confirm(ident, label):
        emit("confirm", ident, label)
        return sys.stdin.readline().strip() == "y"

    def handler(route):
        def invoke(value):
            emit("handler", route, value)
            return route in claims
        return invoke

    sys.path.insert(0, "/app/lib")
    import launcher_owner as candidate

    if operation == "parse":
        result = candidate.parse_desktop_entry(Path(args[0]))
    elif operation == "owner":
        result = [candidate.plugin_owner_for_desktop(*(cast(arg) for arg in args))
                  for cast in (str, Path)]
    elif operation == "remove":
        key, name, env, claims = args
        handlers = {route: handler(route) for route in (
            "webapp", "tui", "pacman", "flatpak", "shell-plugin-remove",
            "update-desktop-database",
        )}
        result = candidate.remove_launcher_entry(key, name, env, confirm, handlers)
    else:
        raise ValueError(operation)
    emit("result", result)


if __name__ == "__main__":
    main()
