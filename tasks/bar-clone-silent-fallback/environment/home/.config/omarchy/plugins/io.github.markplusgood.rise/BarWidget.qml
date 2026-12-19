import QtQuick
import qs.Commons
import qs.Ui

// Rise bar widget (offline stand-in: icon only).
BarWidget {
  id: root
  moduleName: "io.github.markplusgood.rise"

  Text {
    anchors.centerIn: parent
    text: "R"
    color: root.bar ? root.bar.foreground : "white"
    font.family: root.bar ? root.bar.fontFamily : ""
  }
}
