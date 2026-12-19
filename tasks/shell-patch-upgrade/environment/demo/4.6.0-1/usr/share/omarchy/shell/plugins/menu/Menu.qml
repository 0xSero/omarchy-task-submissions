import QtQuick
import Quickshell

Item {
  id: root

  property bool opened: false
  property bool deleteConfirmOpen: false

  function back() {
    if (deleteConfirmOpen) deleteConfirmOpen = false
    else opened = false
  }

  Column {
    anchors.fill: parent

    Text {
      id: title
      text: "Menu"
    }

    TextInput {
      id: search
      focus: root.opened
      readOnly: root.deleteConfirmOpen
    }
  }
}
