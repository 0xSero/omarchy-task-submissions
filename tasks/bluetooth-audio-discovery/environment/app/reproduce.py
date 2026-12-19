"""Offline demonstration of the Bluetooth panel using the real QML engine."""
import json
import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QObject, Property, Signal, Slot, QUrl, QCoreApplication, QEvent
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQml import QQmlApplicationEngine, QJSValue
from PySide6.QtTest import QTest


class Adapter(QObject):
    discoveringChanged = Signal()
    enabledChanged = Signal()

    def __init__(self):
        super().__init__()
        self._discovering = False
        self._enabled = True
        self.requests = []

    @Property(bool, notify=discoveringChanged)
    def discovering(self):
        return self._discovering

    @discovering.setter
    def discovering(self, value):
        # Quickshell compares the requested state with BlueZ's confirmed state.
        # The test controls when the confirmation arrives.
        if self._enabled and bool(value) != self._discovering:
            self.requests.append("start" if value else "stop")

    def confirm(self, value):
        if bool(value) != self._discovering:
            self._discovering = bool(value)
            self.discoveringChanged.emit()

    @Property(bool, notify=enabledChanged)
    def enabled(self):
        return self._enabled

    def power(self, value):
        self._enabled = bool(value)
        self.enabledChanged.emit()
        if not value:
            self.confirm(False)


class Node(QObject):
    metadataChanged = Signal()

    def __init__(self, name, props=None, lazy=False, sink=True, stream=False):
        super().__init__()
        self._name = name
        self._props = props or {}
        self._ready = not lazy
        self._sink = sink
        self._stream = stream

    @Property(str, notify=metadataChanged)
    def name(self):
        return self._name if self._ready else ""

    @Property(bool, notify=metadataChanged)
    def ready(self):
        return self._ready

    @Property("QVariantMap", notify=metadataChanged)
    def properties(self):
        return self._props if self._ready else {}

    @Property(bool, constant=True)
    def isSink(self):
        return self._sink

    @Property(bool, constant=True)
    def isStream(self):
        return self._stream

    @Property(str, constant=True)
    def description(self):
        return ""

    @Property(str, constant=True)
    def nickname(self):
        return ""

    @Property(str, constant=True)
    def nick(self):
        return ""

    def reveal(self):
        if not self._ready:
            self._ready = True
            self.metadataChanged.emit()


class Backend(QObject):
    adapterChanged = Signal()
    devicesChanged = Signal()
    nodesChanged = Signal()
    defaultSinkChanged = Signal()
    panelsChanged = Signal()

    def __init__(self, strings):
        super().__init__()
        self.controller = Adapter()
        self._adapter = self.controller
        self._devices = []
        self._nodes = []
        self._default = None
        self._panels = []
        self._keep = []
        self.commands = []
        self.strings = strings

    @Property(QObject, notify=adapterChanged)
    def adapter(self):
        return self._adapter

    @Property("QVariantList", notify=devicesChanged)
    def devices(self):
        return self._devices

    @Property("QVariantList", notify=nodesChanged)
    def nodes(self):
        return self._nodes

    @Property(QObject, notify=defaultSinkChanged)
    def defaultSink(self):
        return self._default

    @Property("QVariantList", notify=panelsChanged)
    def panels(self):
        return self._panels

    def set_audio(self, default=None, nodes=(), devices=()):
        self._keep.extend([n for n in [default, *nodes] if n is not None])
        self._devices = list(devices)
        self.devicesChanged.emit()
        self._nodes = list(nodes)
        self.nodesChanged.emit()
        self._default = default
        self.defaultSinkChanged.emit()

    @Slot("QVariant")
    def track(self, objects):
        if isinstance(objects, QJSValue):
            objects = objects.toVariant()
        for obj in objects or []:
            if isinstance(obj, Node):
                obj.reveal()

    @Slot("QVariant")
    def command(self, args):
        if isinstance(args, QJSValue):
            args = args.toVariant()
        self.commands.append(args)

    @Slot(str, result=str)
    def translate(self, key):
        return str(self.strings.get(key, key))


class Session:
    active = []

    def __init__(self, app_dir, default=None, nodes=(), devices=(), enabled=True, present=True):
        self.engine = QQmlApplicationEngine()
        self.backend = Backend(json.loads((app_dir / "shell.json").read_text()))
        self.backend.set_audio(default, nodes, devices)
        self.backend.controller.power(enabled)
        if not present:
            self.backend._adapter = None
        self.engine.rootContext().setContextProperty("mockBackend", self.backend)
        self.engine.addImportPath(str(app_dir / "qml"))
        self.engine.load(QUrl.fromLocalFile(str(app_dir / "Panel.qml")))
        if not self.engine.rootObjects():
            raise RuntimeError("Panel.qml did not load")
        self.panel = self.engine.rootObjects()[0]
        self.window = QQuickWindow()
        self.window.resize(420, 600)
        self.panel.setParentItem(self.window.contentItem())
        self.panel.setWidth(24)
        self.panel.setHeight(24)
        self.window.show()
        self.backend._panels = [self.panel]
        self.backend.panelsChanged.emit()
        self.adapter = self.backend.controller
        QTest.qWait(30)
        Session.active.append(self)

    @classmethod
    def dispose_all(cls):
        for session in cls.active:
            session.window.hide()
            session.engine.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        cls.active.clear()

    def wait(self, ms=50):
        QTest.qWait(ms)

    def open(self):
        self.panel.setProperty("opened", True)
        self.wait()

    def close(self):
        self.panel.setProperty("opened", False)
        self.wait()

    def audio(self, default=None, nodes=(), devices=()):
        self.backend.set_audio(default, nodes, devices)
        self.wait()

    def confirm(self, value):
        self.adapter.confirm(value)
        self.wait()

    def sections(self):
        val = self.panel.property("visibleSections")
        return val.toVariant() if isinstance(val, QJSValue) else val

    def activate_scan(self):
        self.panel.selectCursor("header", 0, False)
        self.panel.moveCursor(1)
        self.panel.activateCursor()
        self.wait()


def main():
    app = QGuiApplication(sys.argv)
    directory = Path(__file__).resolve().parent
    headphone = Node("bluez_output.02_00_00_00_00_11.1", lazy=True)
    s = Session(directory, default=headphone, nodes=[headphone])
    s.open()
    print("StartDiscovery/StopDiscovery requests:", s.adapter.requests)
    print("Status:", s.panel.property("heroStatusText"))
    print("Panel sections:", s.sections())
    Session.dispose_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
