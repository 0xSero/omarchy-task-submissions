"""Synthetic desktop bridge. No real pixels or clipboard data are used.

Send a JSON array [operation, *arguments] on stdout, one line at a time.
The host may delay a reply and handles window cleanup on disconnect.
"""

import json
import sys


def call(operation, *args):
    print(json.dumps([operation, *args]), flush=True)
    line = sys.stdin.readline()
    if not line:
        raise RuntimeError("desktop went away")
    reply = json.loads(line)
    if "error" in reply:
        raise RuntimeError(reply["error"])
    return reply["value"]
