import QtQuick
import qs.Commons
import qs.Ui

// Pomoflow bar widget (offline stand-in: icon only).
BarWidget {
  id: root
  moduleName: "io.github.markplusgood.pomoflow"

  Text {
    anchors.centerIn: parent
    text: "P"
    color: root.bar ? root.bar.foreground : "white"
    font.family: root.bar ? root.bar.fontFamily : ""
  }
}
