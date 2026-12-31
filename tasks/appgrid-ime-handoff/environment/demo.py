"""Run with /usr/bin/python3 /app/demo.py. No desktop session needed."""
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QGuiApplication, QInputMethodEvent
from PyQt6.QtQuick import QQuickView
from PyQt6.QtTest import QTest


app = QGuiApplication([])
view = QQuickView()
view.setSource(QUrl.fromLocalFile("/app/AppGrid.qml"))
view.show()
view.requestActivate()
app.processEvents()
grid = view.rootObject()
tickets = []
grid.lookup.connect(lambda tag, text: tickets.append((tag, text)))
grid.launch.connect(lambda name: print("launch", name, flush=True))


def show(label):
    app.processEvents()
    print(label, " | ".join(
        f"{key}={grid.property(key)!r}"
        for key in ("shown", "preview", "query", "currentId")
    ), "last request", tickets[-1:])


def ime(preedit, commit=""):
    event = QInputMethodEvent(preedit, [])
    if commit:
        event.setCommitString(commit)
    app.sendEvent(view.activeFocusItem(), event)


grid.openGrid()
app.processEvents()
initial = tickets[-1][0]
grid.reply(initial, ["Files", "Mail"])
show("Start")
ime("に")
show("Candidate")
ime("ほん", "日")
show("Commit and continue")
QTest.keyClick(view, Qt.Key.Key_Return)
show("Confirm candidate")

grid.closeGrid()
grid.openGrid()
app.processEvents()
current = tickets[-1][0]
grid.reply(current, ["Camera", "Maps"])
grid.reply(initial, ["Obsolete"])
show("Late result after reopen")
QTest.keyClick(view, Qt.Key.Key_M)
show("New query awaiting results")
