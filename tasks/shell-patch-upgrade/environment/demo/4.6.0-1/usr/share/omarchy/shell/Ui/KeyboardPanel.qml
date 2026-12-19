import QtQuick
import Quickshell

PanelWindow {
  id: root

  property real margin: 8

  mask: Region {
    width: root.width
    height: root.height
  }
}
