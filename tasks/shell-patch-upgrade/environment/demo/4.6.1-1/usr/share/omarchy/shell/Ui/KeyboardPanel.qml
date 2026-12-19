import QtQuick
import Quickshell

PanelWindow {
  id: root

  property real margin: 10

  mask: Region {
    width: root.width
    height: root.height
  }
}
