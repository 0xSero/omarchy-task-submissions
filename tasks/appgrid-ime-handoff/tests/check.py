"""Events go through Qt. Only the launcher's public interface is observed."""
import itertools
import unittest

from PyQt6.QtCore import QUrl, Qt
from PyQt6.QtGui import QGuiApplication, QInputMethodEvent
from PyQt6.QtQuick import QQuickView
from PyQt6.QtTest import QTest

APP = QGuiApplication([])
KEY = Qt.Key


class GridTests(unittest.TestCase):
    def setUp(self):
        self.view = QQuickView()
        self.addCleanup(self.view.close)
        self.view.setSource(QUrl.fromLocalFile("/app/AppGrid.qml"))
        self.assertEqual(self.view.status(), QQuickView.Status.Ready)
        self.view.show()
        self.view.requestActivate()
        APP.processEvents()
        self.grid = self.view.rootObject()
        self.lookups = []
        self.launches = []
        self.grid.lookup.connect(lambda tag, text: self.lookups.append((tag, text)))
        self.grid.launch.connect(self.launches.append)
        self.grid.openGrid()
        self.check(shown=True, preview="", query="", currentId="", matchCount=0)
        self.queries("")

    def check(self, **values):
        APP.processEvents()
        for key, want in values.items():
            self.assertEqual(self.grid.property(key), want, key)

    def queries(self, *expected):
        APP.processEvents()
        self.assertEqual([text for _, text in self.lookups], list(expected))
        self.assertEqual(len({tag for tag, _ in self.lookups}), len(self.lookups))

    def key(self, key):
        QTest.keyClick(self.view, key)
        APP.processEvents()

    def ime(self, preedit="", commit="", start=0, length=0):
        focus = self.view.activeFocusItem()
        self.assertIsNotNone(focus)
        event = QInputMethodEvent(preedit, [])
        if commit or length:
            event.setCommitString(commit, start, length)
        APP.sendEvent(focus, event)
        APP.processEvents()

    def answer(self, index, *ids):
        self.grid.reply(self.lookups[index][0], list(ids))
        APP.processEvents()

    def test_candidate_keys_and_cancellation(self):
        self.answer(0, "Mail", "Files")
        self.key(KEY.Key_Down)
        for value in ("に", "にほ", "にほん", "日本"):
            self.ime(value)
            self.check(preview=value, query="")
        for key in (KEY.Key_Return, KEY.Key_Enter, KEY.Key_Up, KEY.Key_Down, KEY.Key_Escape):
            self.key(key)
            self.check(shown=True, currentId="Files", query="", preview="日本")
            self.assertEqual(self.launches, [])
        self.ime()  # Explicit cancellation from the input method.
        self.check(preview="", query="", currentId="Files")
        self.queries("")
        self.key(KEY.Key_Return)
        self.assertEqual(self.launches, ["Files"])
        self.check(shown=False, currentId="", matchCount=0)

    def test_commit_and_continue_while_results_arrive(self):
        self.ime("ㅎ")
        self.ime("하")
        self.ime("ㄱ", "한")
        self.check(preview="한ㄱ", query="한", currentId="")
        self.answer(-1, "Hangul", "Dictionary")
        self.key(KEY.Key_Down)
        self.key(KEY.Key_Enter)
        self.check(shown=True, currentId="Hangul")
        self.assertEqual(self.launches, [])
        self.ime("글")
        self.ime(commit="글")
        self.check(query="한글", preview="한글", matchCount=0)
        self.queries("", "한", "한글")
        self.answer(-1, "Dictionary")
        self.key(KEY.Key_Enter)
        self.assertEqual(self.launches, ["Dictionary"])
        self.check(shown=False)

    def test_native_editing_and_reconversion(self):
        self.key(KEY.Key_A)
        self.key(KEY.Key_B)
        self.key(KEY.Key_Left)
        self.ime("もじ")
        self.check(query="ab", preview="aもじb")
        self.ime(commit="文字")
        self.check(query="a文字b", preview="a文字b")
        self.key(KEY.Key_End)
        self.ime(commit="🦊")
        # QInputMethodEvent replacement offsets use UTF-16 code units.
        self.ime(commit="辞書", start=-2, length=2)
        self.check(query="a文字b辞書", preview="a文字b辞書")
        self.key(KEY.Key_Backspace)
        self.queries("", "a", "ab", "a文字b", "a文字b🦊", "a文字b辞書", "a文字b辞")

    def test_no_launch_while_waiting_or_after_empty_result(self):
        self.answer(0, "Old")
        self.key(KEY.Key_A)
        self.check(currentId="", matchCount=0)
        self.key(KEY.Key_Down)
        self.key(KEY.Key_Return)
        self.answer(1)
        self.answer(1, "Replay")
        self.key(KEY.Key_Enter)
        self.check(currentId="", matchCount=0, shown=True)
        self.assertEqual(self.launches, [])
        self.key(KEY.Key_Escape)
        self.check(shown=False)

    def test_search_aba_all_delivery_orders(self):
        for order in itertools.permutations(range(3)):
            with self.subTest(order=order):
                self.grid.closeGrid()
                self.grid.openGrid()
                self.key(KEY.Key_A)
                self.key(KEY.Key_B)
                self.key(KEY.Key_Backspace)
                self.check(query="a", matchCount=0)
                self.assertEqual([q for _, q in self.lookups[-3:]], ["a", "ab", "a"])
                seen = False
                for i in order:
                    self.answer(i - 3, "Result" + str(i), "Extra")
                    seen |= i == 2
                    self.check(currentId="Result2" if seen else "", matchCount=2 if seen else 0)
                self.key(KEY.Key_Up)
                self.check(currentId="Extra")
                self.answer(-1, "Duplicate")
                self.check(currentId="Extra", matchCount=2)

    def test_close_mid_composition_and_reopen_same_search(self):
        self.key(KEY.Key_M)
        self.ime("あ")
        self.check(preview="mあ")
        self.grid.closeGrid()
        self.answer(0, "WhileClosed")
        self.check(shown=False, matchCount=0)
        self.grid.openGrid()
        self.check(shown=True, query="", preview="", matchCount=0)
        self.answer(0, "OldEmpty")
        self.check(currentId="")
        self.key(KEY.Key_M)
        self.answer(1, "OldM")
        self.check(currentId="")
        self.answer(-1, "Maps", "Music")
        self.queries("", "m", "", "m")
        self.key(KEY.Key_Up)
        self.check(currentId="Music")
        self.key(KEY.Key_Down)
        self.check(currentId="Maps")
        self.key(KEY.Key_Return)
        self.assertEqual(self.launches, ["Maps"])
        self.check(shown=False, matchCount=0)

    def test_cached_reply_and_empty_search(self):
        self.grid.lookup.connect(lambda tag, text: self.grid.reply(tag, ["Hit" if text else "Home"]))
        self.key(KEY.Key_T)
        self.check(currentId="Hit")
        self.key(KEY.Key_Backspace)
        self.check(currentId="Home", query="")
        self.queries("", "t", "")
        self.key(KEY.Key_Escape)
        self.grid.openGrid()
        self.check(currentId="Home", preview="")
        self.queries("", "t", "", "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
