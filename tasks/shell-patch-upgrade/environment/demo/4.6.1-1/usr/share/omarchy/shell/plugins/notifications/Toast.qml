import QtQuick

Rectangle {
  id: root

  signal dismissed()

  Text {
    id: hint
    text: "Click to dismiss"
  }

  MouseArea {
    anchors.fill: parent
    acceptedButtons: Qt.LeftButton
    onClicked: root.dismissed()
  }
}
