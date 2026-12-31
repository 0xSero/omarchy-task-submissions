"""Render the same live shelf before and after a settings reload."""
from pathlib import Path

from PyQt6.QtCore import QPoint, Qt, QUrl
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtQuick import QQuickView
from PyQt6.QtTest import QTest

from theme import compile_skin

NIGHT = dict(panel="#151a28", plain="#212739", text="#e5ecff",
             selected="#badcf8", onSelected="#152233")
DAY = dict(panel="#f2efe9", plain="#fcfaf5", text="#383549",
           selected="#342b55", onSelected="#ffffff")

if __name__ == "__main__":
    app = QGuiApplication([])
    view = QQuickView()
    view.setInitialProperties({"skin": compile_skin(NIGHT, None)})
    view.setSource(QUrl.fromLocalFile(str(Path(__file__).with_name("Shelf.qml"))))
    view.show()
    view.requestActivate()
    if not QTest.qWaitForWindowActive(view):
        raise RuntimeError("Qt window did not activate")
    QTest.mouseMove(view, QPoint(390, 72))

    def shot(name):
        QTest.qWait(32)
        target = f"/tmp/{name}.png"
        if not view.grabWindow().save(target):
            raise RuntimeError("Could not save " + target)
        print(name, view.activeFocusItem().objectName(), target)

    shot("start")
    QTest.keyClick(view, Qt.Key.Key_Tab)
    shot("chosen")
    view.rootObject().setProperty("skin", compile_skin(DAY, "[controls]"))
    shot("reloaded")
    QTest.keyClick(view, Qt.Key.Key_Tab)
    shot("overlap")
