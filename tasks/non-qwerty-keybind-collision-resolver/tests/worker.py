"""Run candidate code in a child process. Only the parent knows the expected results."""
import copy
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, "/app")
from lib.model import Binding, Keymap

with redirect_stdout(sys.stderr):
    from lib import keyboard_config, keybind_resolver


def invoke(method, args):
    if method == "selected":
        result = keyboard_config.selected(Path(args["etc"]))
        if not isinstance(result, list) or not all(
            isinstance(pair, (list, tuple)) and len(pair) == 2 for pair in result
        ):
            raise TypeError("selected must return a list of pairs")
        return {"result": result}

    if method == "detect_altgr":
        calls = []

        def runner(layout, variant):
            calls.append((layout, variant))
            if [layout, variant] == args["active"]:
                return args["positive"]
            return args["negative"]

        selected = list(map(tuple, args["selected"]))
        result = keyboard_config.detect_altgr(selected, args["profile"], runner)
        if type(result) is not bool:
            raise TypeError("detect_altgr must return a boolean")
        if selected != list(map(tuple, args["selected"])):
            raise AssertionError("detect_altgr modified selected")
        return {"result": result, "calls": calls}

    maps = {
        tuple(pair): Keymap({code: tuple(levels) for code, levels in keys}, moves)
        for pair, keys, moves in args["maps"]
    }
    defaults = tuple(Binding(**binding) for binding in args["defaults"])
    original = copy.deepcopy((maps, defaults))
    try:
        if method == "resolve":
            primary = tuple(args["primary"])
            result = keybind_resolver.resolve(primary, maps[primary], defaults, args["text"])
        elif method == "sync":
            result = keybind_resolver.sync(maps, defaults, Path(args["etc"]))
        else:
            raise RuntimeError(f"Unknown method {method}")
    except ValueError:
        return {"error": "ValueError"}
    finally:
        if (maps, defaults) != original:
            raise AssertionError(f"{method} modified its inputs")
    return {"result": result}


for line in sys.stdin:
    request = json.loads(line)
    if request["config"] is None:
        os.environ.pop("XDG_CONFIG_HOME", None)
    else:
        os.environ["XDG_CONFIG_HOME"] = request["config"]
    with redirect_stdout(sys.stderr):
        response = invoke(request["method"], request["args"])
    print(json.dumps({"nonce": request["nonce"], **response}), flush=True)
