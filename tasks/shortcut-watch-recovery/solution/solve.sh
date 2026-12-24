#!/bin/bash
set -eu
# Retain the original parser. Only the subscription policy changes.
sed -i '/^class ShortcutList:/,$d' /app/shortcuts.py
cat >> /app/shortcuts.py <<'PY'
class ShortcutList:
    def __init__(self, desktop):
        self.desktop = desktop
        self.pending = None
        self.retries = 0

    def update(self, event):
        shell = self.desktop
        try:
            # The path may now point at a different directory inode. Any write
            # after this subscription is either in the read or in its queue.
            shell.watch()
            text = shell.read()
        except (OSError, UnicodeError):
            self.pending = None
            if not self.retries or event == "timer":
                delay = shell.fast_ms if self.retries < shell.fast_count else shell.slow_ms
                shell.later(delay)
                self.retries += 1
            return

        self.retries = 0
        names = parse(text)
        if shell.active - names:
            if text != self.pending:
                self.pending = text
                shell.later(shell.settle_ms)
                return
            if event != "timer":
                return

        self.pending = None
        shell.later(None)
        if names != shell.active:
            shell.publish(names)
PY
