"""Behavioral checks of the real panel in separate, deterministic QML sessions."""
import os
from pathlib import Path
import subprocess
import sys

APP_DIR = Path(os.environ.get("APP_DIR", "/app")).resolve()
sys.path.insert(0, str(APP_DIR))
from reproduce import Node, Session
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest


def headphones(lazy=False):
    return Node("bluez_output.02_43_00_00_00_11.1", lazy=lazy)


def internal():
    return Node("alsa_output.pci-0000_00_1f.3.analog-stereo")


def connected_device():
    return {"address": "02:43:00:00:00:11", "name": "Demo Headset",
            "deviceName": "Demo Headset", "connected": True, "paired": True}


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def requests(session, kind):
    return session.adapter.requests.count(kind)


def protected(session):
    status = session.panel.property("heroStatusText").lower()
    check("protect" in status, "Expected the protected audio status")
    labels = [item.property("text") for item in session.panel.findChildren(QQuickItem) if item.isVisible()]
    check("Scan anyway" in labels, "Explicit scan action missing")
    check(any(isinstance(label, str) and "interrupt audio" in label.lower() for label in labels),
          "Missing warning about interrupting audio")


def click_label(session, label):
    for item in session.panel.findChildren(QQuickItem):
        if item.property("text") == label and item.isVisible():
            point = item.mapToScene(QPointF(5, 5)).toPoint()
            QTest.mouseClick(session.window, Qt.LeftButton, Qt.NoModifier, point)
            session.wait()
            return
    raise AssertionError(f"Missing visible action: {label}")


def default_lazy():
    sink = headphones(lazy=True)
    s = Session(APP_DIR, default=sink, nodes=[sink])
    s.open()
    s.wait(1300)
    check(requests(s, "start") == 0, "Opening with a lazy Bluetooth default sink started scanning")
    protected(s)
    check(sink.ready, "Default sink metadata was never tracked")
    click_label(s, "Scan anyway")
    check(requests(s, "start") > 0, "Pointer scan override did not reach BlueZ")
    s.confirm(True)
    check(requests(s, "stop") == 0, "Explicit scan was immediately stopped")
    click_label(s, "Stop scanning")
    check(requests(s, "stop") > 0, "Pointer stop did not reach BlueZ")
    s.confirm(False)
    started = requests(s, "start")
    s.wait(1300)
    check(requests(s, "start") == started, "Stopped override restarted")


def nondefault():
    speaker, hp = internal(), headphones()
    s = Session(APP_DIR, default=speaker, nodes=[speaker, hp], devices=[connected_device()])
    s.open()
    check(requests(s, "start") == 0, "A connected non-default Bluetooth sink was ignored")
    protected(s)
    s.activate_scan()
    check(requests(s, "start") > 0, "Keyboard activation did not start discovery")
    s.confirm(True)
    s.activate_scan()
    check(requests(s, "stop") > 0, "Keyboard activation did not stop discovery")
    s.confirm(False)


def ordinary():
    speaker = internal()
    # A connected keyboard is not an audio sink. A stream/source with a
    # matching device address must not be mistaken for an output device.
    stream = Node("bluez_output.02_43_00_00_00_11.test", stream=True)
    source = Node("bluez_input.02_43_00_00_00_11.test", sink=False)
    s = Session(APP_DIR, default=speaker, nodes=[speaker, stream, source],
                devices=[connected_device()])
    s.open()
    check(requests(s, "start") > 0, "Ordinary discovery no longer starts")
    started = requests(s, "start")
    s.wait(1300)
    check(requests(s, "start") > started, "Start failure/timeout no longer retries")
    s.confirm(True)
    s.close()
    s.wait(1300)
    check(requests(s, "stop") > 0, "Closing a normal scan did not request StopDiscovery")
    s.confirm(False)
    started = requests(s, "start")
    s.wait(1300)
    check(requests(s, "start") == started, "Closed panel restarted discovery")


def arriving_audio():
    s = Session(APP_DIR)
    s.open()
    check(requests(s, "start") > 0, "No automatic scan")
    s.confirm(True)
    hp = headphones()
    s.audio(default=hp, nodes=[hp])
    check(requests(s, "stop") > 0, "Scan continued after a Bluetooth sink appeared")
    s.confirm(False)
    started = requests(s, "start")
    s.wait(1300)
    check(requests(s, "start") == started, "Retry restarted protected discovery")
    protected(s)


def late_audio():
    s = Session(APP_DIR)
    s.open()
    check(requests(s, "start") > 0, "No pending automatic scan")
    hp = headphones()
    s.audio(default=hp, nodes=[hp])
    check(requests(s, "stop") == 0, "Stop issued before the start was confirmed")
    s.confirm(True)
    check(requests(s, "stop") > 0, "Late StartDiscovery confirmation leaked through protection")
    s.confirm(False)
    protected(s)


def late_manual_stop():
    hp = headphones()
    s = Session(APP_DIR, default=hp, nodes=[hp])
    s.open()
    s.activate_scan()
    check(requests(s, "start") > 0, "Override did not start")
    s.activate_scan()  # StartDiscovery has not been acknowledged.
    check(requests(s, "stop") == 0, "Stop issued before start was confirmed")
    s.confirm(True)
    check(requests(s, "stop") > 0, "Late explicit start survived manual Stop")
    s.confirm(False)
    s.audio()  # PipeWire can temporarily lose its device during transitions.
    started = requests(s, "start")
    s.wait(1300)
    check(requests(s, "start") == started, "Sink disappearance rearmed a manually stopped scan")
    s.close()
    s.open()
    check(requests(s, "start") > started, "Manual suppression leaked into a later panel session")


def close_pending():
    s = Session(APP_DIR)
    s.open()
    check(requests(s, "start") > 0, "No pending start")
    s.close()
    s.confirm(True)
    s.wait(1300)
    check(requests(s, "stop") > 0, "A start confirmed after closing survived")
    s.confirm(False)


def close_override():
    hp = headphones()
    s = Session(APP_DIR, default=hp, nodes=[hp])
    s.open()
    s.activate_scan()
    check(requests(s, "start") > 0, "Explicit scan did not start")
    s.confirm(True)
    s.close()
    s.wait(1300)
    check(requests(s, "stop") > 0, "Closing an explicit scan did not settle it")
    s.confirm(False)
    started = requests(s, "start")
    s.open()
    s.wait(1300)
    check(requests(s, "start") == started, "Explicit override leaked into a later session")
    protected(s)


def power_cycle():
    hp = headphones()
    s = Session(APP_DIR, default=hp, nodes=[hp])
    s.open()
    s.activate_scan()
    check(requests(s, "start") > 0, "Explicit scan did not start")
    s.confirm(True)
    s.adapter.power(False)
    s.wait()
    started = requests(s, "start")
    s.adapter.power(True)
    s.wait(1300)
    check(requests(s, "start") == started, "Power toggle preserved the temporary override")
    protected(s)


def no_adapter():
    s = Session(APP_DIR, present=False)
    s.open()
    s.wait(1300)
    check(not s.adapter.requests, "Discovery request with no adapter")
    check(not any(item.property("text") == "Scan anyway" and item.isVisible()
                  for item in s.panel.findChildren(QQuickItem)),
          "Scan action available without hardware")


def device_action():
    speaker = internal()
    device = {"address": "02:43:00:00:00:22", "name": "Demo Keyboard",
              "paired": True, "connected": False}
    s = Session(APP_DIR, default=speaker, nodes=[speaker], devices=[device])
    s.open()
    check("known" in s.sections(), "Known devices disappeared")
    s.panel.selectCursor("known", 0, False)
    s.panel.activateCursor()
    s.wait()
    check(["omarchy-bluetooth", "connect", "--", device["address"]] in s.backend.commands,
          "Ordinary keyboard device activation broke")


CASES = [default_lazy, nondefault, ordinary, arriving_audio, late_audio,
         late_manual_stop, close_pending, close_override, power_cycle, no_adapter,
         device_action]

if __name__ == "__main__":
    if len(sys.argv) > 1:
        app = QGuiApplication([])
        try:
            next(case for case in CASES if case.__name__ == sys.argv[1])()
        finally:
            Session.dispose_all()
    else:
        failed = []
        for case in CASES:
            result = subprocess.run([sys.executable, "-I", "-B", __file__, case.__name__],
                                    capture_output=True, text=True, timeout=12)
            if result.returncode:
                failed.append(case.__name__)
                print(f"FAIL {case.__name__}: {result.stderr.strip()}", flush=True)
            else:
                print(f"PASS {case.__name__}", flush=True)
        print(f"{len(CASES) - len(failed)}/{len(CASES)} behavioral scenarios passed", flush=True)
        sys.exit(bool(failed))
