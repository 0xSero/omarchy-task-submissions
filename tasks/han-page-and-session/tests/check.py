"""Black-box checks against both Fontconfig request representations."""
import os
from pathlib import Path
from subprocess import run
import tempfile
import unittest


FAMILIES = {
    "sans-serif": ("Liberation Sans", "Noto Sans CJK"),
    "monospace": ("Liberation Mono", "Noto Sans Mono CJK"),
    "serif": ("Liberation Serif", "Noto Serif CJK"),
}
TAGS = {
    "ja": "JP", "ja-JP": "JP", "ko": "KR", "ko-KR": "KR",
    "zh": "SC", "zh-CN": "SC", "zh-SG": "SC", "zh-Hans": "SC", "zh-Hans-CN": "SC",
    "zh-TW": "TC", "zh-Hant": "TC", "zh-Hant-TW": "TC",
    "zh-HK": "HK", "zh-MO": "HK", "zh-Hant-HK": "HK", "yue": "HK", "yue-HK": "HK",
}


def invoke(*args, **env):
    result = run(args, cwd="/app", env={**os.environ, "FC_LANG": "en", **env},
                 capture_output=True, text=True, timeout=3)
    if result.returncode:
        raise AssertionError((args, result.returncode, result.stderr[:300]))
    return result.stdout.rstrip("\n")


class Han(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A clean stack tells us which languages the library itself adds.
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        bare = Path(tmp.name) / "control.conf"
        config = Path("/app/fonts.conf").read_text()
        bare.write_text(config.replace("<include>/app/50-omarchy.conf</include>", ""))
        cls.control = str(bare)

    def browser(self, families, page, session, region, point="9aa8", face=None, locale="en"):
        cmd = ("/app/probe", families, page, session, point)
        trace = invoke(*cmd, FC_LANG=locale, FONTCONFIG_FILE=self.control)
        languages, substituted, selected = invoke(*cmd, FC_LANG=locale).splitlines()
        self.assertEqual(languages, trace.splitlines()[0], cmd)
        expected = []
        for family in families.split(","):
            if family in FAMILIES:
                latin, cjk = FAMILIES[family]
                expected.extend((latin, f"{cjk} {region}"))
            else:
                expected.append(family)
        self.assertEqual(substituted, ",".join("s:" + f for f in expected), cmd)
        self.assertEqual(selected, face or expected[1], cmd)

    def application(self, pattern, expected):
        # The user's local font stack is never read here.
        fmt = ("fc-pattern", "-c", "-f", "%{lang}", pattern)
        self.assertEqual(invoke(*fmt), invoke(*fmt, FONTCONFIG_FILE=self.control), pattern)
        matched = invoke("fc-match", "-f", "%{family}", pattern)
        self.assertEqual(matched, expected, pattern)

    def test_english_pages(self):
        for tag, region in TAGS.items():
            with self.subTest(tag=tag):
                self.browser("sans-serif", "en", tag, region)
                self.browser("monospace", "fr", tag.lower(), region, point="76f4")
                self.browser("serif", tag, "-", region, point="8005")

    def test_page_beats_conflicting_session_in_both_directions(self):
        for tag, region in TAGS.items():
            for other in ("zh-CN", "zh-Hant", "zh-Hant-HK", "ja", "ko"):
                with self.subTest(page=tag, session=other):
                    self.browser("serif", tag, other, region)

    def test_sets_and_lists(self):
        for tag, region in TAGS.items():
            with self.subTest(tag=tag):
                self.application(f"serif:lang=fr,en|{tag}:charset=9aa8",
                                 f"Noto Serif CJK {region}")
                self.application(f"monospace:lang=de|{tag.lower()},zh-CN:charset=76f4",
                                 f"Noto Sans Mono CJK {region}")
        self.application("serif:lang=ko|en,zh-Hant-TW:charset=8005", "Noto Serif CJK KR")
        self.application("serif:lang=en|fr,zh-Hans-CN:charset=8005", "Noto Serif CJK SC")

    def test_neutral_default_and_implicit_locale(self):
        self.browser("monospace", "-", "-", "JP")
        self.browser("serif", "en", "fr", "JP")
        self.browser("sans-serif", "kok", "zh-TW", "TC")
        self.browser("serif", "-", "ko", "KR")
        self.browser("sans-serif", "en", "-", "HK", locale="zh-hk")
        self.browser("serif", "ja", "-", "JP", locale="zh-tw")

    def test_family_chain_and_glyph_coverage(self):
        self.browser("Noto Serif CJK JP,sans-serif", "en", "zh-CN", "SC", face="Noto Serif CJK JP")
        self.browser("monospace,Noto Serif CJK JP", "en", "zh-CN", "SC")
        self.browser("Unavailable,serif,sans-serif", "ko", "ja", "KR", face="Noto Serif CJK KR")
        self.browser("Liberation Mono,sans-serif", "fr", "zh-HK", "HK", face="Noto Sans CJK HK")
        self.browser("Noto Serif CJK TC", "ko", "zh-CN", "KR", face="Noto Serif CJK TC")
        for generic, (latin, _) in FAMILIES.items():
            self.browser(generic, "en", "zh-SG", "SC", point="0041", face=latin)
        self.browser("Liberation Serif,monospace", "ja", "ko", "JP",
                     point="0042", face="Liberation Serif")


if __name__ == "__main__":
    unittest.main(verbosity=2)
