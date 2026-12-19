"""Regression cases plus generated maps with known free and occupied chords."""
import json
import os
import random
import secrets
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, "/app")
from lib.model import Binding, DEFAULTS, KEYMAPS, Keymap, modifiers, symbol, user_chords


class Desktop(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="keyboard test ")
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        self.etc = home / "etc"
        self.config = home / "xdg"
        self.layouts = self.config / "omarchy/keyboard-layouts"
        self.console = self.etc / "vconsole.conf"
        self.override = self.etc / "omarchy/input-method"
        self.user = self.config / "hypr/bindings.conf"
        self.output = self.user.with_name("omarchy-layout-binds.conf")
        for path in (self.override, self.layouts, self.user):
            path.parent.mkdir(parents=True)
        self.enterContext(patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(self.config)))

        # Reuse a worker for each test's layout changes, never across tests.
        self.worker = self.enterContext(subprocess.Popen(
            ["python3", "-I", str(Path(__file__).with_name("worker.py"))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        ))
        self.addCleanup(self.stop_worker)

    def stop_worker(self):
        self.worker.stdin.close()
        try:
            self.assertEqual(self.worker.wait(timeout=3), 0)
        except subprocess.TimeoutExpired:
            self.worker.kill()
            self.fail("Candidate worker did not stop")
        self.assertEqual(self.worker.stdout.read(), "")

    def check_call(self, method, expected, **args):
        nonce = secrets.token_hex(16)
        request = {"nonce": nonce, "method": method, "args": args,
                   "config": os.environ.get("XDG_CONFIG_HOME")}
        print(json.dumps(request), file=self.worker.stdin, flush=True)
        line = self.worker.stdout.readline()
        self.assertTrue(line, f"Candidate worker exited without a response for {method}")
        self.assertEqual(json.loads(line), {"nonce": nonce, **expected}, method)

    def check_selected(self, expected):
        self.check_call("selected", {"result": list(map(list, expected))}, etc=str(self.etc))

    def check_binding(self, method, expected, maps, defaults, **args):
        data = [(pair, list(m.keys.items()), m.moves_letters) for pair, m in maps.items()]
        response = {"error": "ValueError"} if expected is None else {"result": expected}
        self.check_call(method, response, maps=data, defaults=list(map(vars, defaults)), **args)

    def test_selection(self):
        self.check_selected([("us", "")])
        self.console.write_text("XKBLAYOUT=de\nXKBVARIANT=neo\n")
        self.layouts.write_text("# XKBLAYOUT=us\nXKBVARIANT=bepo\n")
        self.check_selected([("de", "neo")])
        cases = [
            ("us,fr", ",bepo", [("us", ""), ("fr", "bepo")]),
            ("fr,us", "bepo,", [("fr", "bepo"), ("us", "")]),
            ("us, fr, de", ", bepo", [("us", ""), ("fr", "bepo"), ("de", "")]),
            ("de,us,fr", "neo,,bepo", [("de", "neo"), ("us", ""), ("fr", "bepo")]),
            ("fr,us", "", [("fr", ""), ("us", "")]),
            ("fr", "bepo,neo", [("fr", "bepo")]),
        ]
        for layouts, variants, expected in cases:
            self.layouts.write_text(
                f"  XKBLAYOUT = '{layouts}'  # desktop\nXKBVARIANT = \"{variants}\" # slots\n")
            self.check_selected(expected)
        del os.environ["XDG_CONFIG_HOME"]
        local = Path.home() / ".config/omarchy/keyboard-layouts"
        local.parent.mkdir(parents=True)
        local.write_text("XKBLAYOUT=es,fr")
        self.check_selected([("es", ""), ("fr", "")])

    def test_overrides(self):
        for value, expected in (("kr", ("kr", "")), ("kr:kr104", ("kr", "kr104")),
                                ("la", ("la", "")), ("kr:other", ("us", "")), ("jp", ("us", ""))):
            self.override.write_text(f'XKB_LAYOUT = "{value}"  # desktop\n')
            self.console.write_text("KEYMAP=us\n")
            self.check_selected([expected])
            self.console.write_text("XKBLAYOUT='us'\nXKBVARIANT=\"\" # console")
            self.check_selected([expected])
        self.override.write_text("XKB_LAYOUT=kr:kr104")
        for text, expected in [
            ("XKBLAYOUT=fr\nXKBVARIANT=bepo", [("fr", "bepo")]),
            ("XKBLAYOUT=es", [("es", "")]),
            ("XKBLAYOUT=us\nXKBVARIANT=intl", [("us", "intl")]),
            ("XKBLAYOUT=us,fr", [("us", ""), ("fr", "")]),
        ]:
            self.console.write_text(text)
            self.check_selected(expected)
        self.console.write_text("XKBLAYOUT=us")
        self.layouts.write_text("XKBLAYOUT=us")
        self.check_selected([("us", "")])
        self.layouts.write_text("XKBLAYOUT=fr,us\nXKBVARIANT=bepo,")
        self.check_selected([("fr", "bepo"), ("us", "")])

    def test_altgr(self):
        us, fr, de = ("us", ""), ("fr", "bepo"), ("de", "")
        profile = """
[Groups/0/Items/0]
Name=keyboard-us
Name = keyboard-fr-bepo
Name=keyboard-de
Name=keyboard-us-alt-intl
Name=keyboard-us-alt-intl
Name=keyboard-X2_lab-v_1-B
Name=mozc
# Name=keyboard-ru
OtherName=keyboard-it
Name=keyboard-es;id
Name=keyboard-kr-$(id)
Name=keyboard-fr-unsafe name
Name=keyboard--neo
"""
        valid = [fr, de, ("us", "alt-intl"), ("X2_lab", "v_1-B")]
        selected = [us, fr, fr, ("bad-name", ""), ("", "bepo"), ("fr", "v'"), ("é", "x")]
        positive = 'key <RALT>  {\n type="ONE_LEVEL",\n [ ISO_Level3_Shift ]\n};'
        negative = ("key <RALT> { [ Alt_R, ISO_Level3_Shifted, MyISO_Level3_Shift ] };"
                    "key <LALT> { [ ISO_Level3_Shift ] };")
        for active in [None, *valid]:
            self.check_call("detect_altgr", {"result": active is not None, "calls": list(map(list, valid))},
                            selected=selected, profile=profile, active=active,
                            positive=positive, negative=negative)
        self.check_call("detect_altgr", {"result": False, "calls": []},
                        selected=[us], profile="Name=keyboard-us", active=None,
                        positive=positive, negative=negative)
        self.check_call("detect_altgr", {"result": True, "calls": [list(de)]},
                        selected=[us, de], profile="", active=de,
                        positive="key <RALT>{[ISO_Level3_Shift]};", negative="")

    def verify_file(self, expected, defaults):
        # Accept any ordering and whitespace with the same six directives.
        want = []
        if expected != "slash":
            for b in defaults:
                if b.action in {"scale-up", "scale-down", "passwords"}:
                    mods = sorted(b.mods.upper().split())
                    want.append(("unbind", mods, "slash"))
                    want.append(("bindd", mods, expected, b.description, "exec", b.command))

        got = []
        for line in self.output.read_text().splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            op, data = line.split("=", 1)
            mods, key, *rest = [part.strip() for part in data.split(",", 4)]
            got.append((op.strip(), sorted(mods.upper().split()), key.lower(), *rest))
        self.assertCountEqual(got, want)

    def verify_free(self, keymap, defaults, text, key):
        # Check physical safety independently of the planted winner.
        if key.startswith("code:"):
            code = int(key[5:])
            base = keymap.keys[code][0]
            self.assertFalse(len(base) == 1 and base.isalpha())
        else:
            codes = [n for n, (base, _) in keymap.keys.items() if base == key]
            self.assertEqual(len(codes), 1)
            code = codes[0]
        aliases = {f"code:{code}", *map(symbol, keymap.keys[code])}
        self.assertTrue(aliases.isdisjoint("123456789"), aliases)
        occupied = list(user_chords(text))
        occupied += [(modifiers(b.mods), symbol(b.key)) for b in defaults
                     if b.action not in {"scale-up", "scale-down", "passwords"}]
        for mods, name in occupied:
            if name in aliases:
                self.assertNotIn(mods, [{"SUPER"}, {"SUPER", "ALT"}, {"SUPER", "SHIFT"}])

    def exercise(self, primary, expected, maps=KEYMAPS, defaults=DEFAULTS):
        paths = (self.user, self.console, self.layouts, self.override)
        before = {p: p.read_bytes() if p.exists() else None for p in paths}
        text = self.user.read_text() if self.user.exists() else ""
        self.check_binding("resolve", expected, maps, defaults, primary=primary, text=text)
        self.verify_free(maps[primary], defaults, text, expected)
        for repeat in range(2):
            self.check_binding("sync", expected, maps, defaults, etc=str(self.etc))
            self.verify_file(expected, defaults)
            if repeat:
                self.assertEqual(self.output.read_bytes(), first)
            else:
                first = self.output.read_bytes()
            self.assertEqual({p: p.read_bytes() if p.exists() else None for p in paths}, before)
        return first

    def test_real_layouts(self):
        self.layouts.write_text("XKBVARIANT=ignored")
        self.user.parent.rmdir()  # First setup on a new account
        for layout, variant, expected in [
            ("us", "", "slash"), ("fr", "bepo", "period"), ("fr", "", "code:61"),
            ("de", "", "code:61"), ("es", "", "code:61"), ("us", "dvorak", "slash"),
            ("rs", "", "period"), ("rs", "latin", "code:61"), ("rs", "latinunicode", "period"),
            ("rs", "latinyz", "code:61"), ("rs", "latinunicodeyz", "period"),
        ]:
            self.console.write_text(f"XKBLAYOUT={layout}\nXKBVARIANT={variant}\n")
            pair = layout, variant
            maps = dict(KEYMAPS)
            if pair not in maps:
                maps[pair] = maps["rs", "latin"]
            self.exercise(pair, expected, maps)

    def test_switching(self):
        self.console.write_text("XKBLAYOUT=es")
        self.override.write_text("XKB_LAYOUT=la")
        self.output.write_text("unbind = SUPER, code:61\nbindd = SUPER, F, Old, exec, old\n")
        self.user.write_bytes(b"# bind = SUPER, period, exec, ignore\r\nbind = SUPER CTRL ALT, ., exec, keep")
        bepo = "XKBLAYOUT=fr,us\nXKBVARIANT=bepo,"
        self.layouts.write_text(bepo)
        initial = self.exercise(("fr", "bepo"), "period")
        self.layouts.write_text("XKBLAYOUT=us,fr\nXKBVARIANT=,bepo")
        self.exercise(("us", ""), "slash")
        self.layouts.write_text("XKBLAYOUT=de,fr\nXKBVARIANT=,bepo")
        self.exercise(("de", ""), "code:61")
        self.layouts.write_text(bepo)
        self.assertEqual(self.exercise(("fr", "bepo"), "period"), initial)

    def test_occupied(self):
        for layout, variant, user, expected in [
            ("us", "", "bind = SUPER, /, exec, own", "period"),
            ("us", "", "bindd = SHIFT SUPER, code:61, Mine, exec, own", "period"),
            ("de", "", "bind = ALT SUPER, minus, exec, own", "period"),
            ("fr", "", "bind = SUPER, code:61, exec, own", "code:59"),
            ("fr", "bepo", "bindle = Alt  Super, ., exec, own", "code:42"),
            ("fr", "bepo", "bindd=SUPER SHIFT,code:55,Custom,exec,own", "code:42"),
        ]:
            self.layouts.write_text(f"XKBLAYOUT={layout}\nXKBVARIANT={variant}")
            self.user.write_text(user)
            self.exercise((layout, variant), expected)

    def test_non_family_bindings(self):
        self.layouts.write_text("XKBLAYOUT=us")
        self.user.write_text("bind=SUPER,slash,exec,mine\nbindd=ALT SUPER,;,Other,exec,keep")
        defaults = DEFAULTS + (Binding("other", "SHIFT SUPER", "code:60", "Other", "other"),)
        self.exercise(("us", ""), "comma", defaults=defaults)
        defaults += (Binding("extra", "SUPER ALT", "less", "Extra", "extra"),)
        self.exercise(("us", ""), "backslash", defaults=defaults)

    def test_shifted_workspace_digit_without_bindings(self):
        # The digit alone reserves this key, even without any workspace chords.
        defaults = tuple(b for b in DEFAULTS if not b.action.startswith(("workspace-", "move-")))
        pair = ("lab", "shifted")
        maps = {pair: Keymap({18: ("slash", "9"), 55: ("period", "colon")})}
        self.layouts.write_text("XKBLAYOUT=lab\nXKBVARIANT=shifted")
        self.exercise(pair, "period", maps, defaults)

    def test_exhausted(self):
        self.layouts.write_text("XKBLAYOUT=fr\nXKBVARIANT=bepo")
        text = "bind=SUPER,period,exec,a\nbind=SUPER SHIFT,comma,exec,b\n"
        self.user.write_text(text)
        self.output.write_text("# previous\n")
        self.check_binding("resolve", None, KEYMAPS, DEFAULTS, primary=("fr", "bepo"), text=text)
        self.check_binding("sync", None, KEYMAPS, DEFAULTS, etc=str(self.etc))
        self.assertEqual(self.output.read_text(), "# previous\n")
        self.assertEqual(self.user.read_text(), text)

    def test_generated_round_trips(self):
        rng = random.Random(20261219)
        for i in range(96):
            pair, keymap, defaults, user, expected = scenario(rng, i)
            maps = {**KEYMAPS, pair: keymap}
            self.user.write_text(user)
            self.console.write_text("XKBLAYOUT=us")
            source = f"XKBLAYOUT='{pair[0]},us,fr'\nXKBVARIANT={pair[1]},,bepo"
            self.layouts.write_text(source)
            self.check_selected([pair, ("us", ""), ("fr", "bepo")])
            initial = self.exercise(pair, expected, maps, defaults)
            self.layouts.write_text(f"XKBLAYOUT=us,{pair[0]}\nXKBVARIANT=,{pair[1]}")
            self.exercise(("us", ""), "slash", maps, defaults)
            self.layouts.write_text(f"XKBLAYOUT=de,{pair[0]}\nXKBVARIANT=,{pair[1]}")
            self.exercise(("de", ""), "code:61", maps, defaults)
            self.layouts.write_text(source)
            self.assertEqual(self.exercise(pair, expected, maps, defaults), initial)


def scenario(rng, i):
    """Plant a known winner. Each earlier choice is unavailable for a specific reason."""
    pair = f"lab_{i}", rng.choice(["", "alt", "custom-2", "v_1"])
    pool = rng.sample([n for n in range(10, 100) if n != 61], 15)
    digits = pool[:9]
    keys = {}
    row = "exclam at numbersign dollar percent asciicircum ampersand asterisk parenleft".split()
    rng.shuffle(row)
    for n, code in enumerate(digits, 1):
        levels = (str(n), row[n - 1])
        keys[code] = rng.choice([levels, levels[::-1]])
    keys[61] = ("minus", "underscore")
    keys[pool[9]] = ("f", "F")
    mode = i % 8
    moves = rng.choice([True, False])
    expected = None
    reserved = rng.sample(digits, 3)
    if mode == 0:
        keys[pool[10]] = ("slash", "question")
        expected = "slash"
    elif mode in (1, 2, 3):
        keys[pool[10]] = ("question", "slash")
        moves = mode == 2
        if mode == 1:
            expected = "code:61"
        elif mode == 3:
            letter = rng.choice("zjqé")
            keys[61] = (letter, letter.upper())
    elif mode == 4:
        # Even a punctuation key is off limits when Shift yields a workspace.
        keys[61] = ("minus", str(digits.index(reserved[0]) + 1))
        del keys[reserved[0]]
        moves = False
    else:
        keys[reserved[0]] = ("slash", str(digits.index(reserved[0]) + 1))
        if mode == 5:
            moves = False
        elif mode == 6:
            keys[61] = ("x", "X")
        else:
            del keys[61]

    defaults = list(DEFAULTS)
    user = ["# bind = SUPER, period, exec, disabled", "bind = SUPER CTRL SHIFT, ., exec, keep"]
    winner = rng.choice([0, 1, 1, 2, 2, 3])
    for j, name in enumerate(("period", "semicolon", "comma", "backslash")):
        code = pool[11 + j]
        shifted = rng.choice([True, False])
        base = ("greater", "colon", "less", "bar")[j]
        keys[code] = (base, name) if shifted else (name, base)
        if j == winner and expected is None:
            expected = f"code:{code}" if shifted else name
        if j >= winner:
            continue
        # Always include a custom conflict when skipping two or more candidates.
        reason = "user" if j == 0 and winner >= 2 else rng.choice(
            ["user", "user", "default", "workspace", "letter", "missing"])
        mods = rng.choice(["SUPER", "shift SUPER", "Alt  super"])
        alias = rng.choice([name.upper(), f"code:{code}", base])
        if reason == "user":
            directive = rng.choice(["bind", "bindd", "binde", "bindle"])
            desc = "Mine, " if directive == "bindd" else ""
            user.append(f"  {directive} = {mods}, {alias}, {desc}exec, my-app --arg=a,b")
        elif reason == "default":
            defaults.append(Binding(f"extra-{j}", mods, alias, "Extra", "custom-command"))
        elif reason == "workspace":
            digit = reserved.pop()
            keys[digit] = (name, str(digits.index(digit) + 1))
            del keys[code]
        elif reason == "letter":
            keys[code] = ("abc"[j], name)
        else:
            del keys[code]

    rng.shuffle(defaults)
    return pair, Keymap(keys, moves), tuple(defaults), "\n".join(user), expected


if __name__ == "__main__":
    unittest.main(verbosity=2)
