import QtQuick
Item {
    property bool checked
    property bool hasCursor
    property color foreground
    property bool containsMouse
    signal hovered(bool on)
    signal toggled()
    implicitWidth: 36
    implicitHeight: 20
}
