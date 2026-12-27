"""Drive independent processes at request/reply boundaries without sleeps."""

import json
import os
from pathlib import Path
import select
from subprocess import PIPE, Popen
import sys
import tempfile
import unittest

ENTRY = Path("/app") / "capture.py"
TEXT = "   交付  №42\n\tΔ = 2  \n\n"
ERROR = {"error": "service unavailable"}


def scenario(label, lang="eng", text=TEXT):
    ticket = "overlay / " + label
    rect = "-80,20 603x447"
    frame = "frame " + label
    return [
        (["freeze"], ticket),
        (["pick", ticket], rect),
        (["grab", ticket, rect], frame),
        (["thaw", ticket], None),
        (["recognize", frame, lang], text),
        (["copy", text.rstrip("\n")], True),
        (["notify"], None),
    ]


def stop(child):
    if child.poll() is None:
        child.kill()
    child.wait(timeout=3)
    child.stdin.close()
    child.stdout.close()


class Shortcut(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="capture test ")
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        self.left, self.right = (root / name / "seat 1" for name in ("A", "B"))
        for directory in (self.left, self.right):
            directory.mkdir(parents=True)
            (directory / "unrelated").write_bytes(b"\x00keep\n")

    def tearDown(self):
        for directory in (self.left, self.right):
            self.assertEqual((directory / "unrelated").read_bytes(), b"\x00keep\n")

    def launch(self, directory, lang=None):
        env = os.environ.copy()
        env.pop("OMARCHY_OCR_LANGS", None)
        if lang is not None:
            env["OMARCHY_OCR_LANGS"] = lang
        child = Popen([sys.executable, "-B", str(ENTRY), str(directory)],
                      stdin=PIPE, stdout=PIPE, env=env, cwd=ENTRY.parent)
        self.addCleanup(stop, child)
        return child

    def read(self, child):
        # Read exactly one reply boundary, including EOF. The deadlines are
        # deadlock guards. Ordering depends only on protocol messages.
        line = bytearray()
        while True:
            ready, _, _ = select.select([child.stdout], [], [], 3)
            self.assertTrue(ready, "shortcut blocked waiting for another invocation")
            part = os.read(child.stdout.fileno(), 4096)
            if not part:
                self.assertEqual(line, b"", "incomplete desktop message")
                return None
            line.extend(part)
            self.assertLess(len(line), 16384)
            if b"\n" in line:
                self.assertEqual(line.count(b"\n"), 1, "request before acknowledgement")
                return json.loads(line)

    def reply(self, child, value):
        data = ERROR if value is ERROR else {"value": value}
        child.stdin.write((json.dumps(data) + "\n").encode())
        child.stdin.flush()

    def done(self, child, status):
        self.assertIsNone(self.read(child), "unexpected desktop request")
        self.assertEqual(child.wait(timeout=3), status)
        stop(child)

    def play(self, child, steps, status=0):
        for message, answer in steps:
            self.assertEqual(self.read(child), message)
            self.reply(child, answer)
        self.done(child, status)

    def test_overlap_at_every_acknowledgement(self):
        first = self.launch(self.left, "chi_sim+eng")
        for message, answer in scenario("left", "chi_sim+eng"):
            with self.subTest(stage=message[0]):
                self.assertEqual(self.read(first), message)
                self.done(self.launch(self.left), 0)
                if message[0] == "recognize":
                    self.play(self.launch(self.right), scenario("right", text="other"))
                    # Releasing B must not release A.
                    self.done(self.launch(self.left), 0)
                self.reply(first, answer)
        self.done(first, 0)
        self.play(self.launch(self.left), scenario("next", text="new text"))

    def test_owner_disappears(self):
        for stage in (1, 2, 5):
            with self.subTest(stage=stage):
                child = self.launch(self.left)
                for index, (message, answer) in enumerate(scenario("interrupted")):
                    self.assertEqual(self.read(child), message)
                    if index == stage:
                        break
                    self.reply(child, answer)
                stop(child)
                self.play(self.launch(self.left), scenario("retry"))

    def test_cancel_releases_only_the_owned_overlay(self):
        steps = scenario("cancel")
        self.play(self.launch(self.left),
                  [steps[0], (steps[1][0], None), steps[3]])
        self.play(self.launch(self.left), scenario("after cancel"))

    def test_service_errors_and_retry(self):
        steps = scenario("error")
        for index, (message, _) in enumerate(steps):
            with self.subTest(failed=message[0]):
                expected = steps[:index] + [(message, ERROR)]
                if message[0] in ("pick", "grab"):
                    expected.append(steps[3])
                self.play(self.launch(self.left), expected, 0 if message[0] == "notify" else 1)
                self.play(self.launch(self.left), scenario("after error"))

    def test_copy_refuses_after_consuming_the_text(self):
        steps = scenario("no owner", text="fresh")
        self.play(self.launch(self.left), steps[:5] + [(["copy", "fresh"], False)], 1)
        self.play(self.launch(self.left), scenario("next"))

    def test_no_text_is_not_a_copy(self):
        for text in ("", "\n\n", " \t\n\u3000"):
            with self.subTest(text=text):
                self.play(self.launch(self.left), scenario("nothing", text=text)[:5], 1)

    def test_content_and_language(self):
        for index, text in enumerate((TEXT, "one\n\nthree   ", "≈\t9.1\r\n", "x\n", "0")):
            with self.subTest(text=text):
                self.play(self.launch(self.left, "deu+eng"),
                          scenario(str(index), "deu+eng", text))


if __name__ == "__main__":
    unittest.main(verbosity=2, failfast=True)
